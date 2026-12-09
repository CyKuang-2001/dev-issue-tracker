#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开发问题记录文档（DEV_ISSUES.md）管理工具。

状态流转：pending(待部署) -> deployed(待验证) -> verified(已销项)
            或 deployed -> flowed(已流转到下一轮)
测试反馈后：已修复的 resolve 销项；未修复的用 flow 一次性完成
  「原问题标记 flowed」+「在新轮次记录该问题（带来源与新方案）」。

子命令：
  init      在项目根目录初始化文档（已存在则不动）
  add       追加一轮问题记录（新轮次置顶）；--round 存在时追加到该轮
  list      以 JSON 输出所有轮次与问题状态（供 Agent 解析）
  deploy    将指定轮次标记为已部署、待验证
  resolve   将指定问题标记为已验证修复（销项）
  flow      流转：原问题标记 flowed，并在新轮次记录（原子操作）
  rework    rework 兼容别名（仅标记 flowed，不生成新轮次）
  image     将配图复制到项目 assets/dev-issues/ 并返回相对路径
  html      由 MD 生成 DEV_ISSUES.html 展示页（配图、状态、秒级时间）

存档：当主文档轮次数超过 keep（默认 20，可在 .dev-issues.json 配置）时，
最旧的轮次自动移入 archive/DEV_ISSUES_ARCHIVE.md，主文档只保留最近 keep 轮。

文档结构约定：header + 若干"轮次块"。每个轮次块以
  ## <时间/标题> · 第 N 轮
  <!-- round:N status:X time:YYYY-MM-DD HH:MM:SS -->
  开头，以单独一行 --- 结尾。新轮次块置顶。块内问题编号 N-1, N-2 ... 唯一。
"""

import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import render_html

DOC_NAME = "DEV_ISSUES.md"
HTML_NAME = "DEV_ISSUES.html"
ARCHIVE_NAME = os.path.join("archive", "DEV_ISSUES_ARCHIVE.md")
CONFIG_NAME = ".dev-issues.json"
IMAGE_DIR = os.path.join("assets", "dev-issues")
DEFAULT_KEEP = 20
STATE_DIR = ".dev-issues"          # 所有状态文件所在的隔离根目录
DEFAULT_SCOPE = "default"          # 无会话 ID 时的兜底作用域


def current_session_id():
    """读取当前 harness 的会话 ID（若提供）。同一会话内稳定，不同会话不同。

    不同 harness 注入的会话 ID 环境变量名不统一，这里按常见约定依次探测；
    取不到时返回空串，由 safe_scope 回退到 default（调用方也可显式传 --scope）。
    """
    for key in (
        "CODEBUDDY_SESSION_ID", "WORKBUDDY_SESSION_ID", "CLAUDE_SESSION_ID",
        "CURSOR_SESSION_ID", "GEMINI_SESSION_ID", "CODEX_SESSION_ID",
        "AGENT_SESSION_ID", "SESSION_ID",
    ):
        val = os.environ.get(key, "").strip()
        if val:
            return val
    return ""


def safe_scope(scope):
    """清洗作用域名，避免路径穿越；空则用 default。"""
    s = re.sub(r"[^A-Za-z0-9_-]", "_", (scope or "").strip())[:64]
    return s or DEFAULT_SCOPE


def resolve_state_root(project_dir, scope=None):
    """把项目根映射为物理隔离的状态目录：项目根/.dev-issues/<scope>/。

    项目间靠 project_dir 隔离，会话间靠 scope（默认当前会话 ID）隔离。
    所有文档、HTML、归档、配图、配置都落在该目录下，互不干扰。
    """
    scope = safe_scope(scope if scope is not None else current_session_id())
    return os.path.join(os.path.abspath(project_dir), STATE_DIR, scope)

# 轮次标题行（块起点）
TITLE_RE = re.compile(r"^## (.+?) · 第 (\d+) 轮\s*$", re.MULTILINE)
# 状态锚点（time 可选，兼容旧格式）
ROUND_RE = re.compile(
    r"<!--\s*round:(\d+)\s+status:(\w+)(?:\s+time:([\d\- :]+?))?\s*-->"
)
ISSUE_RE = re.compile(
    r"<!--\s*issue:(\d+-\d+)\s+status:(\w+)"
    r"(?:\s+time:([\d\- :]+?))?(?:\s+done:([\d\- :]+?))?\s*-->"
)

HEADER = """# 开发问题记录

> 记录开发过程中的问题与修复方案，避免在每次修改后重复部署环境。
> 流程：记录问题（只改代码，不部署） → 累积 → 部署 → 手动验证 → 销项 / 流转下一轮。
> 图例：⏳ 待部署 · 🚀 待验证（已部署） · ✅ 已销项 · ↪️ 已流转到下一轮
> 主文档仅保留最近 {keep} 轮，更早记录见 archive/DEV_ISSUES_ARCHIVE.md。

---

"""


def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def doc_path(state_root):
    return os.path.join(state_root, DOC_NAME)


def load_keep(state_root):
    cfg = os.path.join(state_root, CONFIG_NAME)
    if os.path.exists(cfg):
        try:
            with open(cfg, "r", encoding="utf-8") as f:
                return int(json.load(f).get("keep", DEFAULT_KEEP))
        except Exception:
            pass
    return DEFAULT_KEEP


def read_doc(state_root):
    path = doc_path(state_root)
    if not os.path.exists(path):
        raise FileNotFoundError(f"文档不存在：{path}，请先执行 init")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def write_doc(state_root, content):
    path = doc_path(state_root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def split_blocks(content):
    """返回 (header, [(round_id, block_text), ...])，block_text 含标题行与结尾 ---。"""
    matches = list(TITLE_RE.finditer(content))
    if not matches:
        return content, []
    header = content[: matches[0].start()]
    blocks = []
    for i, m in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(content)
        blocks.append((int(m.group(2)), content[m.start():end]))
    return header, blocks


def block_status(block):
    m = ROUND_RE.search(block)
    return m.group(2) if m else "pending"


def block_time(block):
    m = ROUND_RE.search(block)
    if m and m.group(3):
        return m.group(3).strip()
    m2 = TITLE_RE.match(block)
    if m2:
        t = m2.group(1).strip()
        if re.match(r"^\d{4}-\d{2}-\d{2}", t):
            return t
    return ""


def block_issues(block):
    """返回 [(id, status, created_time, done_time), ...]。"""
    return [(m.group(1), m.group(2), m.group(3) or "", m.group(4) or "")
            for m in ISSUE_RE.finditer(block)]


def next_round_id(blocks):
    return max((rid for rid, _ in blocks), default=0) + 1


def render_issue(rid, seq, item, ts=None):
    iid = f"{rid}-{seq}"
    ts = ts or now_str()
    t = str(item.get("title", "")).strip()
    desc = str(item.get("desc", "")).strip()
    sol = str(item.get("solution", "")).strip()
    img = str(item.get("image", "")).strip()
    source = str(item.get("source", "")).strip()
    lines = [f"{seq}. <!-- issue:{iid} status:pending time:{ts} --> **{t}** — {desc}"]
    if source:
        lines.append(f"   - 来源：{source}")
    if img:
        lines.append(f"   - 配图：![{t}]({img})")
    if sol:
        lines.append(f"   - 方案：{sol}")
    return "\n".join(lines)


def render_new_block(rid, title, ts):
    heading = title or ts
    lines = [f"## {heading} · 第 {rid} 轮",
             f"<!-- round:{rid} status:pending time:{ts} -->", ""]
    return "\n".join(lines)


def append_to_block(block, rid, issues, ts=None):
    existing = block_issues(block)
    seqs = [int(iid.split("-")[1]) for iid, *_ in existing if iid.startswith(f"{rid}-")]
    next_seq = max(seqs, default=0) + 1
    ts = ts or now_str()
    addition = []
    for item in issues:
        addition.append(render_issue(rid, next_seq, item, ts))
        addition.append("")
        next_seq += 1
    insert = "\n".join(addition) + "\n"
    idx = block.rfind("\n---")
    if idx == -1:
        return block.rstrip("\n") + "\n" + insert + "---\n"
    return block[:idx] + "\n" + insert + block[idx + 1:]


def assemble(header, blocks):
    return header + "\n".join(b for _, b in blocks)


def archive_old_rounds(state_root, blocks, keep):
    """把超出 keep 的最旧轮次写入 archive，返回 (保留块, 归档数量)。"""
    if len(blocks) <= keep:
        return blocks, 0
    keep_blocks, old_blocks = blocks[:keep], blocks[keep:]
    archive_path = os.path.join(state_root, ARCHIVE_NAME)
    os.makedirs(os.path.dirname(archive_path), exist_ok=True)
    existing = ""
    if os.path.exists(archive_path):
        with open(archive_path, "r", encoding="utf-8") as f:
            existing = f.read()
    if not existing:
        head = ("# 开发问题归档\n\n"
                "> 由 dev-issue-tracker 自动归档。主文档 DEV_ISSUES.md "
                f"仅保留最近 {keep} 轮，以下为更早的历史记录。\n\n")
        existing = head
    prev = archived_count(state_root)
    total = prev + len(old_blocks)
    content = re.sub(r"<!--\s*archived-rounds:\d+\s*-->", "", existing)
    content = (f"<!-- archived-rounds:{total} -->\n" + content +
               "\n".join(b for _, b in old_blocks))
    with open(archive_path, "w", encoding="utf-8") as f:
        f.write(content)
    return keep_blocks, len(old_blocks)


def archived_count(state_root):
    """读取归档计数锚点，避免解析归档文件标题造成误计。"""
    path = os.path.join(state_root, ARCHIVE_NAME)
    if not os.path.exists(path):
        return 0
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()
    m = re.search(r"<!--\s*archived-rounds:(\d+)\s*-->", content)
    return int(m.group(1)) if m else 0


def parse_rounds(state_root):
    """解析 MD 为 HTML 渲染所需的数据结构。"""
    _, blocks = split_blocks(read_doc(state_root))
    rounds = []
    for rid, b in blocks:
        m = TITLE_RE.match(b)
        title = m.group(1).strip() if m else ""
        issues = []
        for i, m2 in enumerate(ISSUE_RE.finditer(b), start=1):
            iid, st = m2.group(1), m2.group(2)
            itime = (m2.group(3) or "").strip()
            idone = (m2.group(4) or "").strip()
            seq = int(iid.split("-")[1]) if "-" in iid else i
            block_text = b[m2.end():]
            stop = ISSUE_RE.search(block_text)
            if stop:
                block_text = block_text[:stop.start()]
            seg = ISSUE_RE.sub("", block_text).strip()
            lines = [ln.strip() for ln in seg.splitlines() if ln.strip() and ln.strip() != "---"]
            title_txt = ""
            desc = ""
            sol = ""
            img = ""
            source = ""
            for ln in lines:
                if ln.startswith("- 方案：") or ln.startswith("- 方案（已失效）："):
                    sol = ln.split("：", 1)[1].strip()
                elif ln.startswith("- 来源："):
                    source = ln.split("：", 1)[1].strip()
                elif ln.startswith("- 配图："):
                    mm = re.search(r"\(([^)]+)\)", ln)
                    img = mm.group(1).strip() if mm else ""
                elif not title_txt and ("**" in ln):
                    mm = re.search(r"\*\*(.+?)\*\*", ln)
                    title_txt = mm.group(1).strip() if mm else ln.lstrip("0123456789. ")
                    rest = ln.split("**", 2)[-1].lstrip(" —-").strip()
                    desc = rest
                elif not desc and ln.strip("0123456789. ").strip() != title_txt:
                    desc = ln.strip("0123456789. ").strip()
            issues.append({
                "seq": seq, "id": iid, "status": st,
                "time": itime, "done": idone,
                "title": title_txt or iid, "desc": desc,
                "solution": sol, "image": img, "source": source,
            })
        rounds.append({
            "round": rid, "status": block_status(b), "time": block_time(b),
            "title": title, "issues": issues,
        })
    return rounds


# ----------------------------- 子命令实现 -----------------------------

def cmd_init(args):
    project_dir = os.path.abspath(args.project_dir)
    state_root = resolve_state_root(project_dir, args.scope)
    os.makedirs(state_root, exist_ok=True)
    path = doc_path(state_root)
    created = not os.path.exists(path)
    if created:
        keep = load_keep(state_root)
        write_doc(state_root, HEADER.format(keep=keep))
    scope = safe_scope(args.scope if args.scope is not None else current_session_id())
    print(json.dumps({"ok": True, "path": path, "created": created,
                      "project": project_dir, "scope": scope,
                      "state_root": state_root}, ensure_ascii=False))


def cmd_add(args):
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    content = read_doc(state_root)
    header, blocks = split_blocks(content)
    issues = json.loads(args.issues)
    if not isinstance(issues, list) or not issues:
        raise ValueError("issues 必须是非空 JSON 数组")

    ts = now_str()
    target = None
    if args.round is not None:
        target = next((b for rid, b in blocks if rid == args.round), None)
        if target is None:
            raise ValueError(f"找不到第 {args.round} 轮，无法追加")

    if target is not None:
        updated = append_to_block(target, args.round, issues, ts)
        blocks = [(rid, updated if rid == args.round else b) for rid, b in blocks]
        rid, mode = args.round, "append"
    else:
        rid = next_round_id(blocks)
        new_text = render_new_block(rid, args.title, ts)
        new_text = append_to_block(new_text, rid, issues, ts)
        blocks = [(rid, new_text)] + blocks
        mode = "new"

    keep = load_keep(state_root)
    header = re.sub(r"仅保留最近 \d+ 轮", f"仅保留最近 {keep} 轮", header)

    blocks, archived = archive_old_rounds(state_root, blocks, keep)
    write_doc(state_root, assemble(header, blocks))
    print(json.dumps(
        {"ok": True, "round": rid, "title": args.title, "added": len(issues),
         "mode": mode, "time": ts, "archived": archived, "keep": keep},
        ensure_ascii=False,
    ))


def cmd_list(args):
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    _, blocks = split_blocks(read_doc(state_root))
    result = [
        {"round": rid, "status": block_status(b), "time": block_time(b),
         "issues": [{"id": iid, "status": st, "time": t, "done": d}
                    for iid, st, t, d in block_issues(b)]}
        for rid, b in blocks
    ]
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _set_issue_status(content, issue_ids, new_status, done_ts=None):
    """更新问题状态，保留创建时间，并写入处理时间 done:。"""
    count = 0
    done_ts = done_ts or now_str()

    def repl(m):
        nonlocal count
        iid, old, created, _done = m.group(1), m.group(2), m.group(3), m.group(4)
        if iid in issue_ids and old != new_status:
            count += 1
            parts = [f"issue:{iid}", f"status:{new_status}"]
            if created:
                parts.append(f"time:{created.strip()}")
            parts.append(f"done:{done_ts}")
            return "<!-- " + " ".join(parts) + " -->"
        return m.group(0)

    return ISSUE_RE.sub(repl, content), count


def _refresh_block_statuses(content):
    """按 issue 状态重算各轮次状态，保留 round 锚点里的 time。"""
    header, blocks = split_blocks(content)

    def fix_block(block):
        issues = block_issues(block)
        statuses = [s for _, s, _, _ in issues]
        if statuses and all(s == "verified" for s in statuses):
            st = "verified"
        elif "flowed" in statuses or "rework" in statuses:
            st = "flowed"
        elif statuses and all(s in ("deployed", "verified") for s in statuses):
            st = "deployed"
        else:
            st = "pending"

        def rep(m):
            t = m.group(3)
            return (f"<!-- round:{m.group(1)} status:{st}" +
                    (f" time:{t.strip()}" if t else "") + " -->")
        return ROUND_RE.sub(rep, block, count=1)

    return assemble(header, [(rid, fix_block(b)) for rid, b in blocks])


def cmd_deploy(args):
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    content = read_doc(state_root)
    _, blocks = split_blocks(content)
    match = next((b for rid, b in blocks if rid == args.round), None)
    if match is None:
        raise ValueError(f"找不到第 {args.round} 轮")
    ids = [iid for iid, st, _, _ in block_issues(match) if st == "pending"]
    ts = now_str()
    content, count = _set_issue_status(content, ids, "deployed", done_ts=ts)
    content = re.sub(
        rf"<!--\s*round:{args.round}\s+status:\w+(?:\s+time:([\d\- :]+?))?\s*-->",
        lambda m: f"<!-- round:{args.round} status:deployed" +
                  (f" time:{m.group(1).strip()}" if m.group(1) else "") + " -->",
        content, count=1,
    )
    write_doc(state_root, content)
    print(json.dumps({"ok": True, "round": args.round, "issues_marked": count,
                      "time": ts}, ensure_ascii=False))


def cmd_resolve(args):
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    content = read_doc(state_root)
    ids = [f"{args.round}-{n.strip()}" for n in args.issues.split(",") if n.strip()]
    ts = now_str()
    content, count = _set_issue_status(content, ids, "verified", done_ts=ts)
    if count == 0:
        raise ValueError(f"没有可销项的问题（检查轮次与编号）：{ids}")
    content = _refresh_block_statuses(content)
    write_doc(state_root, content)
    print(json.dumps({"ok": True, "round": args.round, "resolved": count,
                      "ids": ids, "time": ts}, ensure_ascii=False))


def cmd_flow(args):
    """流转：把原轮次的未修复问题标记 flowed，并在新轮次记录该问题（带来源与新方案）。

    --issues 接受逗号分隔的问题序号，如 '1,3'。
    --new-issues 接受 JSON 数组（与 --issues 一一对应），每项含 title/desc/solution/image；
      省略时自动从上一个轮次复制问题的 title/desc/image，只留占位方案由 Agent 补充。
    """
    project_dir = os.path.abspath(args.project_dir)
    state_root = resolve_state_root(project_dir, args.scope)
    content = read_doc(state_root)
    header, blocks = split_blocks(content)
    seqs_arg = [n.strip() for n in args.issues.split(",") if n.strip()]
    ids = [f"{args.round}-{n}" for n in seqs_arg]
    if not ids:
        raise ValueError("issues 不能为空")

    # 1) 读取原问题详情（用于生成来源标注与新轮次默认内容）
    src = next((b for rid, b in blocks if rid == args.round), None)
    if src is None:
        raise ValueError(f"找不到第 {args.round} 轮")
    # 用 parse_rounds 的逻辑抽取单轮问题
    tmp = {"rounds": [{"round": args.round, "status": "deployed", "time": "",
                       "title": "", "issues": []}]}
    # 直接复用内部解析：构造一个临时文档
    old_issues = {}
    for iid, st, _, _ in block_issues(src):
        old_issues[iid] = st
    for iid in ids:
        if iid not in old_issues:
            raise ValueError(f"第 {args.round} 轮中找不到问题 {iid}（现有：{list(old_issues)}）")

    # 抽取每个原问题的 title/desc/image
    def extract_issue(block, iid):
        m = ISSUE_RE.search(block, 0)
        target = None
        for mm in ISSUE_RE.finditer(block):
            if mm.group(1) == iid:
                target = mm
                break
        if target is None:
            return {"title": iid, "desc": "", "image": "", "source": ""}
        after = block[target.end():]
        stop = ISSUE_RE.search(after)
        if stop:
            after = after[:stop.start()]
        lines = [ln.strip() for ln in after.splitlines()
                 if ln.strip() and ln.strip() != "---"]
        title_txt, desc, img, old_sol = "", "", "", ""
        for ln in lines:
            if ln.startswith("- 方案：") or ln.startswith("- 方案（已失效）："):
                old_sol = ln.split("：", 1)[1].strip()
            elif ln.startswith("- 来源："):
                pass
            elif ln.startswith("- 配图："):
                mm = re.search(r"\(([^)]+)\)", ln)
                img = mm.group(1).strip() if mm else ""
            elif not title_txt and "**" in ln:
                mm = re.search(r"\*\*(.+?)\*\*", ln)
                title_txt = mm.group(1).strip() if mm else iid
                desc = ln.split("**", 2)[-1].lstrip(" —-").strip()
        return {"title": title_txt or iid, "desc": desc, "image": img,
                "old_solution": old_sol}

    originals = {iid: extract_issue(src, iid) for iid in ids}

    # 2) 新轮次内容
    new_items = []
    if args.new_issues:
        new_items = json.loads(args.new_issues)
        if not isinstance(new_items, list) or len(new_items) != len(ids):
            raise ValueError("new-issues 必须是与 issues 等长的 JSON 数组")
    for iid in ids:
        o = originals[iid]
        source = f"由第 {args.round} 轮 {iid} 流转（原方案：{o['old_solution'] or '无'}）"
        if new_items:
            item = new_items[ids.index(iid)]
            item.setdefault("source", source)
        else:
            item = {"title": o["title"], "desc": o["desc"],
                    "solution": "（待补充新方案）", "source": source}
            if o["image"]:
                item["image"] = o["image"]
        new_items[ids.index(iid)] = item

    # 3) 原问题标记 flowed（写入处理时间）
    ts = now_str()
    content, count = _set_issue_status(content, ids, "flowed", done_ts=ts)
    if count == 0:
        raise ValueError(f"没有可流转的问题：{ids}")
    header, blocks = split_blocks(content)

    # 4) 创建新轮次置顶（新问题时间同为 ts）
    rid = next_round_id(blocks)
    new_text = render_new_block(rid, args.title or "流转问题", ts)
    new_text = append_to_block(new_text, rid, new_items, ts)
    blocks = [(rid, new_text)] + blocks

    # 5) 重算状态 + 存档 + 写回
    content = assemble(header, blocks)
    content = _refresh_block_statuses(content)
    header, blocks = split_blocks(content)
    keep = load_keep(state_root)
    blocks, archived = archive_old_rounds(state_root, blocks, keep)
    write_doc(state_root, assemble(header, blocks))
    print(json.dumps(
        {"ok": True, "from_round": args.round, "new_round": rid,
         "flowed": count, "ids": ids, "time": ts,
         "archived": archived, "keep": keep},
        ensure_ascii=False,
    ))


def cmd_rework(args):
    """兼容别名：仅把原问题标记为 flowed，不生成新轮次。"""
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    content = read_doc(state_root)
    ids = [f"{args.round}-{n.strip()}" for n in args.issues.split(",") if n.strip()]
    ts = now_str()
    content, count = _set_issue_status(content, ids, "flowed", done_ts=ts)
    if count == 0:
        raise ValueError(f"没有可标记流转的问题：{ids}")
    content = _refresh_block_statuses(content)
    write_doc(state_root, content)
    print(json.dumps({"ok": True, "round": args.round, "flowed": count,
                      "ids": ids, "time": ts}, ensure_ascii=False))


def cmd_image(args):
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    src = os.path.abspath(args.source)
    if not os.path.exists(src):
        raise FileNotFoundError(f"图片不存在：{src}")
    dest_dir = os.path.join(state_root, IMAGE_DIR)
    os.makedirs(dest_dir, exist_ok=True)
    name = args.name or datetime.now().strftime("%Y%m%d-%H%M%S") + os.path.splitext(src)[1]
    dest = os.path.join(dest_dir, name)
    shutil.copy2(src, dest)
    rel = os.path.join(IMAGE_DIR, name).replace(os.sep, "/")
    print(json.dumps({"ok": True, "path": rel, "absolute": dest}, ensure_ascii=False))


def cmd_html(args):
    project_dir = os.path.abspath(args.project_dir)
    state_root = resolve_state_root(project_dir, args.scope)
    keep = load_keep(state_root)
    rounds = parse_rounds(state_root)
    scope = safe_scope(args.scope if args.scope is not None else current_session_id())
    data = {
        "project": args.project or os.path.basename(project_dir) + f" [{scope}]",
        "rounds": rounds, "keep": keep,
        "archived": archived_count(state_root), "generated_at": now_str(),
    }
    html = render_html.render(data)
    path = os.path.join(state_root, HTML_NAME)
    with open(path, "w", encoding="utf-8") as f:
        f.write(html)
    print(json.dumps({"ok": True, "path": path, "bytes": len(html.encode("utf-8")),
                      "rounds": len(rounds), "keep": keep, "scope": scope,
                      "archived": data["archived"]}, ensure_ascii=False))


def main():
    parser = argparse.ArgumentParser(description="开发问题记录文档管理工具（按项目+会话物理隔离）")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_scope(p):
        p.add_argument("--scope", default=None,
                       help="隔离作用域，默认当前会话 ID；不同会话/项目互不干扰")

    p = sub.add_parser("init"); p.add_argument("project_dir"); add_scope(p); p.set_defaults(func=cmd_init)
    p = sub.add_parser("add")
    p.add_argument("project_dir")
    p.add_argument("--round", type=int, default=None)
    p.add_argument("--title", default=None)
    p.add_argument("--issues", required=True, help="JSON 数组字符串")
    add_scope(p); p.set_defaults(func=cmd_add)
    p = sub.add_parser("list"); p.add_argument("project_dir"); add_scope(p); p.set_defaults(func=cmd_list)
    p = sub.add_parser("deploy")
    p.add_argument("project_dir"); p.add_argument("--round", type=int, required=True)
    add_scope(p); p.set_defaults(func=cmd_deploy)
    p = sub.add_parser("resolve")
    p.add_argument("project_dir"); p.add_argument("--round", type=int, required=True)
    p.add_argument("--issues", required=True, help="逗号分隔的问题序号，如 1,3")
    add_scope(p); p.set_defaults(func=cmd_resolve)
    p = sub.add_parser("flow")
    p.add_argument("project_dir")
    p.add_argument("--round", type=int, required=True, help="原轮次")
    p.add_argument("--issues", required=True, help="逗号分隔的问题序号，如 1,3")
    p.add_argument("--new-issues", default=None,
                   help="JSON 数组，与 issues 一一对应，含 title/desc/solution/image")
    p.add_argument("--title", default=None, help="新轮次标题")
    add_scope(p); p.set_defaults(func=cmd_flow)
    p = sub.add_parser("rework")
    p.add_argument("project_dir"); p.add_argument("--round", type=int, required=True)
    p.add_argument("--issues", required=True, help="逗号分隔的问题序号")
    add_scope(p); p.set_defaults(func=cmd_rework)
    p = sub.add_parser("image")
    p.add_argument("project_dir"); p.add_argument("--source", required=True)
    p.add_argument("--name", default=None)
    add_scope(p); p.set_defaults(func=cmd_image)
    p = sub.add_parser("html")
    p.add_argument("project_dir"); p.add_argument("--project", default=None)
    add_scope(p); p.set_defaults(func=cmd_html)

    args = parser.parse_args()
    try:
        args.func(args)
    except Exception as e:
        print(json.dumps({"ok": False, "error": str(e)}, ensure_ascii=False), file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
