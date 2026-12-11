#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""开发问题记录文档（DEV_ISSUES.md）管理工具。

状态流转（五态）：
  proposed(方案已出未执行) -> fixed(方案已执行待部署) -> deployed(已部署待验证)
      -> verified(已解决)
      -> flowed(流转下一轮)  [验证未通过时]

  add      记录问题 -> proposed；execute 标记代码已改 -> fixed；
  deploy   部署 -> deployed；验证后 next/resolve 销项 -> verified，
            未修复则 next/flow 流转 -> flowed（并在新轮次置顶记录）。
  兼容：旧文档的 pending 视为 fixed（方案已执行待部署）。

子命令：
  init      在项目根目录初始化文档（已存在则不动）
  add       追加一轮问题记录（新轮次置顶）；--round 存在时追加到该轮，状态 proposed
  execute   将指定问题从 proposed 标记为 fixed（方案已执行待部署）
  list      以 JSON 输出所有轮次与问题状态（供 Agent 解析）
  deploy    将指定轮次标记为已部署、待验证
  next      进入下一轮（主命令）：本轮所有问题都有反馈后，一步完成销项/流转 + 开启新轮次
  resolve   next 的兼容旧命令：仅将指定问题标记为已验证（销项）
  flow      next 的兼容旧命令：流转单个问题并生成新轮次
  rework    next 的兼容旧命令：仅标记 flowed，不生成新轮次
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

# 五态定义（顺序即流程顺序）
STATUS_ORDER = ("proposed", "fixed", "deployed", "verified", "flowed")
STATUS_LABEL = {
    "proposed": "方案已出未执行",
    "fixed": "方案已执行待部署",
    "deployed": "已部署待验证",
    "verified": "已解决",
    "flowed": "流转下一轮",
}
# 旧状态 pending 归一化：视为 fixed（方案已执行待部署）
LEGACY_STATUS = {"pending": "fixed", "rework": "flowed"}


def norm_status(st):
    """把历史状态归一到五态（pending->fixed, rework->flowed）。"""
    return LEGACY_STATUS.get(st, st)


def require_solutions(items, label="问题"):
    """校验记录的问题都带方案——记录问题时必须同步给出修复方案。

    solution 可以是非空字符串，或至少一项非空字符串的分点数组。
    缺少 solution 时直接拒绝，避免出现「配图下方方案空白」的记录。
    """
    bad = []
    for i, x in enumerate(items, 1):
        sol = x.get("solution", "")
        if isinstance(sol, list):
            ok = any(str(s).strip() for s in sol)
        else:
            ok = bool(str(sol).strip())
        if not ok:
            bad.append(i)
    if bad:
        raise ValueError(
            f"{label}中第 {bad} 项缺少 solution（方案）。"
            "记录问题时必须同步给出修复方案，请在每一项填写 solution 字段。"
        )


def as_points(value):
    """把字符串或字符串数组统一成非空字符串列表（分点）；空值返回 []。"""
    if isinstance(value, list):
        return [str(s).strip() for s in value if str(s).strip()]
    s = str(value).strip() if value is not None else ""
    return [s] if s else []


def current_session_id():
    """读取当前 harness 的会话 ID（若提供）。同一会话内稳定，不同会话不同。

    不同 harness 注入的会话 ID 环境变量名不统一，这里按常见约定依次探测；
    取不到时返回空串，由 safe_scope 回退到 default（调用方也可显式传 --scope）。
    """
    for key in (
        "CODEBUDDY_SESSION_ID", "WORKBUDDY_SESSION_ID", "CLAUDE_SESSION_ID",
        "CURSOR_SESSION_ID", "GEMINI_SESSION_ID", "CODEX_SESSION_ID",
        "DSH_SESSION_ID", "DEEPSEEK_SESSION_ID",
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
    r"(?:\s+time:([\d\- :]+?))?(?:\s+done:([\d\- :]+?))?(?:\s+lineage:([\w-]+?))?\s*-->"
)

HEADER = """# 开发问题记录

> 记录开发过程中的问题与修复方案，避免在每次修改后重复部署环境。
> 流程：记录问题（只改代码，不部署） → 累积 → 部署 → 手动验证 → 销项 / 流转下一轮。
> 图例：📝 方案已出未执行 · ⏳ 方案已执行待部署 · 🚀 已部署待验证 · ✅ 已解决 · ↪️ 流转下一轮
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
    """返回 [(id, status, created_time, done_time, lineage), ...]。"""
    return [(m.group(1), m.group(2), m.group(3) or "", m.group(4) or "", m.group(5) or "")
            for m in ISSUE_RE.finditer(block)]


def assert_round_deployed(blocks, rid, action="进入下一轮"):
    """校验轮次已部署，才允许销项/流转/进入下一轮。

    核心规则：只有部署后、用户验证反馈，才能推进流程。部署前发现
    问题、需要再修改时，应继续在本轮修改并记录（add 到本轮），
    绝不允许建新轮次或销项/流转。
    未部署 = 仍存在 proposed/fixed（含旧 pending）状态的问题。
    """
    src = next((b for r, b in blocks if r == rid), None)
    if src is None:
        raise ValueError(f"找不到第 {rid} 轮")
    undeployed = [iid for iid, s, _, _, _ in block_issues(src)
                  if norm_status(s) in ("proposed", "fixed")]
    if undeployed:
        raise ValueError(
            f"第 {rid} 轮尚未经过部署验证，不能{action}（仍有未部署问题：{', '.join(undeployed)}）。"
            "部署前发现问题应在当前轮继续修改并记录（add 到本轮），不要新建轮次；"
            "待用户下达部署指令、完成部署并给出验证反馈后，才能进入下一轮。"
        )
    return src


def next_round_id(blocks):
    return max((rid for rid, _ in blocks), default=0) + 1


def render_issue(rid, seq, item, ts=None):
    iid = f"{rid}-{seq}"
    ts = ts or now_str()
    t = str(item.get("title", "")).strip()
    desc_pts = as_points(item.get("desc", ""))
    sol_pts = as_points(item.get("solution", ""))
    img = str(item.get("image", "")).strip()
    raw_images = item.get("images")
    imgs = [str(x).strip() for x in raw_images if str(x).strip()] if isinstance(raw_images, list) else []
    if img and img not in imgs:
        imgs.insert(0, img)
    source = str(item.get("source", "")).strip()
    lineage = str(item.get("lineage", "")).strip() or iid
    lin_part = f" lineage:{lineage}" if lineage else ""
    # 单行描述保持旧格式（标题行内），多行拆成独立 - 思考： 行便于分点渲染
    first_desc = desc_pts[0] if desc_pts else ""
    lines = [f"{seq}. <!-- issue:{iid} status:proposed time:{ts}{lin_part} --> **{t}** — {first_desc}"]
    if source:
        lines.append(f"   - 来源：{source}")
    for im in imgs:
        lines.append(f"   - 配图：![{t}]({im})")
    # 思考过程分点：第 1 点已在标题行，其余各占一行；>=2 点时全部改用 - 思考： 行
    if len(desc_pts) >= 2:
        # 把标题行的描述去掉，统一用 - 思考： 行
        lines[0] = f"{seq}. <!-- issue:{iid} status:proposed time:{ts}{lin_part} --> **{t}**"
        for dp in desc_pts:
            lines.append(f"   - 思考：{dp}")
    for sp in sol_pts:
        lines.append(f"   - 方案：{sp}")
    return "\n".join(lines)


def render_new_block(rid, title, ts):
    heading = title or ts
    lines = [f"## {heading} · 第 {rid} 轮",
             f"<!-- round:{rid} status:proposed time:{ts} -->", ""]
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
            anchor_lin = (m2.group(5) or "").strip()
            seq = int(iid.split("-")[1]) if "-" in iid else i
            block_text = b[m2.end():]
            stop = ISSUE_RE.search(block_text)
            if stop:
                block_text = block_text[:stop.start()]
            seg = ISSUE_RE.sub("", block_text).strip()
            lines = [ln.strip() for ln in seg.splitlines() if ln.strip() and ln.strip() != "---"]
            title_txt = ""
            inline_desc = ""
            sol_pts = []
            thought_pts = []
            img = ""
            imgs = []
            source = ""
            for ln in lines:
                if ln.startswith("- 方案：") or ln.startswith("- 方案（已失效）："):
                    sol_pts.append(ln.split("：", 1)[1].strip())
                elif ln.startswith("- 思考："):
                    thought_pts.append(ln.split("：", 1)[1].strip())
                elif ln.startswith("- 来源："):
                    source = ln.split("：", 1)[1].strip()
                elif ln.startswith("- 配图："):
                    mm = re.search(r"\(([^)]+)\)", ln)
                    if mm:
                        im = mm.group(1).strip()
                        imgs.append(im)
                        if not img:
                            img = im
                elif not title_txt and ("**" in ln):
                    mm = re.search(r"\*\*(.+?)\*\*", ln)
                    title_txt = mm.group(1).strip() if mm else ln.lstrip("0123456789. ")
                    rest = ln.split("**", 2)[-1].lstrip(" —-").strip()
                    inline_desc = rest
                elif not inline_desc and ln.strip("0123456789. ").strip() != title_txt:
                    inline_desc = ln.strip("0123456789. ").strip()
            # 描述：优先用 - 思考： 分点行；没有则回退到标题行内描述
            desc = thought_pts if thought_pts else inline_desc
            # 方案：多点返回数组，单点保持字符串（兼容旧渲染）
            solution = sol_pts if len(sol_pts) >= 2 else (sol_pts[0] if sol_pts else "")
            issues.append({
                "seq": seq, "id": iid, "status": st,
                "time": itime, "done": idone, "lineage": anchor_lin,
                "title": title_txt or iid, "desc": desc,
                "solution": solution, "image": img, "images": imgs, "source": source,
            })
        rounds.append({
            "round": rid, "status": block_status(b), "time": block_time(b),
            "title": title, "issues": issues,
        })
    return resolve_lineages(rounds)


def resolve_lineages(rounds):
    """为每条记录解析出根 lineage（同一逻辑问题的所有流转记录共用）。

    新文档 issue 锚点里已写入 lineage，直接用；旧文档没有锚点时，
    依据「由第 N 轮 X-Y 流转」来源文本多跳追溯到最初的问题编号。
    这样顶部统计可按 lineage 去重，避免流转问题被重复计数。
    """
    index = {}
    for r in rounds:
        for it in r["issues"]:
            index[it["id"]] = it
    flow_re = re.compile(r"由第\s*\d+\s*轮\s*(\d+-\d+)\s*流转")

    def parent_of(it):
        if it.get("lineage"):
            return it["lineage"]
        m = flow_re.search(it.get("source", "") or "")
        return m.group(1) if m else None

    memo = {}

    def root_of(iid, stack):
        if iid in memo:
            return memo[iid]
        if iid in stack:
            return iid
        it = index.get(iid)
        if not it:
            return iid
        parent = parent_of(it)
        if not parent or parent == iid:
            memo[iid] = iid
            return iid
        root = root_of(parent, stack | {iid})
        memo[iid] = root
        return root

    for r in rounds:
        for it in r["issues"]:
            it["lineage"] = root_of(it["id"], set())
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
    # 方案是记录问题的必填项：记录问题时必须同步给出修复方案。
    require_solutions(issues, "待记录问题")

    ts = now_str()
    target = None
    if args.round is not None:
        target = next((b for rid, b in blocks if rid == args.round), None)
        if target is None:
            raise ValueError(f"找不到第 {args.round} 轮，无法追加")
    else:
        # 未指定 --round 时，自动追加到最新的未部署轮次（阶段 B 的开发记录）：
        # 轮次状态为 proposed/fixed（含旧 pending）都算未部署；没有才新建。
        # 这样 next 开启的新轮次能直接承接开发中新问题。
        open_rounds = [rid for rid, b in blocks
                       if norm_status(block_status(b)) in ("proposed", "fixed")]
        if open_rounds:
            args.round = open_rounds[0]
            target = next((b for rid, b in blocks if rid == args.round), None)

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

    # 写入后按问题状态重算各轮总览状态，避免 round 锚点停留在旧值
    # （如新建轮写死 pending，而问题都是 proposed）
    content = assemble(header, blocks)
    content = _refresh_block_statuses(content)
    header, blocks = split_blocks(content)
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
         "issues": [{"id": iid, "status": st, "time": t, "done": d, "lineage": lin}
                    for iid, st, t, d, lin in block_issues(b)]}
        for rid, b in blocks
    ]
    print(json.dumps(result, ensure_ascii=False, indent=2))


def _set_issue_status(content, issue_ids, new_status, done_ts=None):
    """更新问题状态，保留创建时间，并写入处理时间 done:。"""
    count = 0
    done_ts = done_ts or now_str()

    def repl(m):
        nonlocal count
        iid, old, created, _done, lineage = (
            m.group(1), m.group(2), m.group(3), m.group(4), m.group(5))
        if iid in issue_ids and old != new_status:
            count += 1
            parts = [f"issue:{iid}", f"status:{new_status}"]
            if created:
                parts.append(f"time:{created.strip()}")
            parts.append(f"done:{done_ts}")
            if lineage:
                parts.append(f"lineage:{lineage.strip()}")
            return "<!-- " + " ".join(parts) + " -->"
        return m.group(0)

    return ISSUE_RE.sub(repl, content), count


def _refresh_block_statuses(content):
    """按 issue 状态重算各轮次状态，保留 round 锚点里的 time。"""
    header, blocks = split_blocks(content)

    def fix_block(block):
        issues = block_issues(block)
        statuses = [norm_status(s) for _, s, _, _, _ in issues]
        uniq = set(statuses)
        if not statuses:
            st = "proposed"
        elif len(uniq) == 1:
            st = statuses[0]  # 全部同一状态，照抄
        elif uniq <= {"fixed", "deployed", "verified"}:
            # 都在执行/部署/解决阶段，取最靠后的聚合态
            st = "fixed" if "fixed" in uniq else "deployed"
        elif uniq <= {"deployed", "verified", "flowed"}:
            st = "flowed" if "flowed" in uniq else "deployed"
        else:
            # 真正混合（含 proposed 与已处理态，或正反并存）-> mixed 总览
            st = "mixed"

        def rep(m):
            t = m.group(3)
            return (f"<!-- round:{m.group(1)} status:{st}" +
                    (f" time:{t.strip()}" if t else "") + " -->")
        return ROUND_RE.sub(rep, block, count=1)

    return assemble(header, [(rid, fix_block(b)) for rid, b in blocks])


def cmd_execute(args):
    """把指定问题从 proposed（方案已出未执行）标记为 fixed（方案已执行待部署）。"""
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    content = read_doc(state_root)
    _, blocks = split_blocks(content)
    match = next((b for rid, b in blocks if rid == args.round), None)
    if match is None:
        raise ValueError(f"找不到第 {args.round} 轮")
    seqs = [n.strip() for n in args.issues.split(",") if n.strip()]
    ids = [f"{args.round}-{n}" for n in seqs]
    status_by_id = {iid: norm_status(st) for iid, st, _, _, _ in block_issues(match)}
    for iid in ids:
        if iid not in status_by_id:
            raise ValueError(f"第 {args.round} 轮中找不到问题 {iid}")
    not_ready = [iid for iid in ids if status_by_id[iid] != "proposed"]
    if not_ready:
        raise ValueError(
            f"以下问题不是「方案已出未执行」状态，不能 execute：{not_ready}。"
            "只有 proposed 才能标记为「方案已执行待部署」。"
        )
    ts = now_str()
    content, count = _set_issue_status(content, ids, "fixed", done_ts=ts)
    content = _refresh_block_statuses(content)
    write_doc(state_root, content)
    print(json.dumps({"ok": True, "round": args.round, "executed": count,
                      "ids": ids, "time": ts}, ensure_ascii=False))


def cmd_deploy(args):
    state_root = resolve_state_root(os.path.abspath(args.project_dir), args.scope)
    content = read_doc(state_root)
    _, blocks = split_blocks(content)
    match = next((b for rid, b in blocks if rid == args.round), None)
    if match is None:
        raise ValueError(f"找不到第 {args.round} 轮")
    all_issues = block_issues(match)
    # 只部署已执行（fixed，含旧 pending）的问题；proposed 需先 execute
    ids = [iid for iid, st, _, _, _ in all_issues if norm_status(st) == "fixed"]
    still_proposed = [iid for iid, st, _, _, _ in all_issues
                      if norm_status(st) == "proposed"]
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
                      "still_proposed": still_proposed,
                      "hint": ("仍有方案未执行的问题，请先 execute：" + ",".join(still_proposed))
                              if still_proposed else "",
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


def extract_issue_from_block(block, iid):
    """从轮次块中抽取指定问题的 title/desc/image/旧方案，供 flow/next 复用。"""
    target = None
    for mm in ISSUE_RE.finditer(block):
        if mm.group(1) == iid:
            target = mm
            break
    if target is None:
        return {"title": iid, "desc": "", "image": "", "images": [], "source": "",
                "old_solution": "", "lineage": iid}
    lineage = (target.group(5) or "").strip() or iid
    after = block[target.end():]
    stop = ISSUE_RE.search(after)
    if stop:
        after = after[:stop.start()]
    lines = [ln.strip() for ln in after.splitlines()
             if ln.strip() and ln.strip() != "---"]
    title_txt, img, old_sol = "", "", ""
    inline_desc = ""
    thought_pts, old_sol_pts = [], []
    imgs = []
    for ln in lines:
        if ln.startswith("- 方案：") or ln.startswith("- 方案（已失效）："):
            old_sol_pts.append(ln.split("：", 1)[1].strip())
        elif ln.startswith("- 思考："):
            thought_pts.append(ln.split("：", 1)[1].strip())
        elif ln.startswith("- 来源："):
            pass
        elif ln.startswith("- 配图："):
            mm = re.search(r"\(([^)]+)\)", ln)
            if mm:
                im = mm.group(1).strip()
                imgs.append(im)
                if not img:
                    img = im
        elif not title_txt and "**" in ln:
            mm = re.search(r"\*\*(.+?)\*\*", ln)
            title_txt = mm.group(1).strip() if mm else iid
            inline_desc = ln.split("**", 2)[-1].lstrip(" —-").strip()
    desc = thought_pts if thought_pts else inline_desc
    old_sol = old_sol_pts if len(old_sol_pts) >= 2 else (old_sol_pts[0] if old_sol_pts else "")
    return {"title": title_txt or iid, "desc": desc, "image": img, "images": imgs,
            "old_solution": old_sol, "lineage": lineage}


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
    # 硬校验：必须已部署验证，才能流转/建新轮（部署前修改应留在本轮）
    assert_round_deployed(blocks, args.round, "流转问题")
    # 用 parse_rounds 的逻辑抽取单轮问题
    tmp = {"rounds": [{"round": args.round, "status": "deployed", "time": "",
                       "title": "", "issues": []}]}
    # 直接复用内部解析：构造一个临时文档
    old_issues = {}
    for iid, st, _, _, _ in block_issues(src):
        old_issues[iid] = st
    for iid in ids:
        if iid not in old_issues:
            raise ValueError(f"第 {args.round} 轮中找不到问题 {iid}（现有：{list(old_issues)}）")

    originals = {iid: extract_issue_from_block(src, iid) for iid in ids}

    # 2) 新轮次内容
    new_items = []
    if args.new_issues:
        new_items = json.loads(args.new_issues)
        if not isinstance(new_items, list) or len(new_items) != len(ids):
            raise ValueError("new-issues 必须是与 issues 等长的 JSON 数组")
    if not new_items:
        new_items = [{} for _ in ids]
    for iid in ids:
        o = originals[iid]
        old_sol_txt = ("；".join(str(x) for x in o['old_solution'])
                       if isinstance(o['old_solution'], list)
                       else str(o['old_solution']))
        source = f"由第 {args.round} 轮 {iid} 流转（原方案：{old_sol_txt or '无'}）"
        idx = ids.index(iid)
        item = new_items[idx]
        item.setdefault("title", o["title"])
        item.setdefault("desc", o["desc"])
        item.setdefault("solution", "（待补充新方案）")
        item.setdefault("source", source)
        item.setdefault("lineage", o["lineage"])
        if o["image"]:
            item.setdefault("image", o["image"])
        if o.get("images"):
            cur = item.get("images") or []
            item["images"] = list(dict.fromkeys(list(cur) + list(o["images"])))
        new_items[idx] = item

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


def cmd_next(args):
    """进入下一轮（原子）：当前轮所有问题都有反馈后开启新一轮。

    反馈通过 --resolved（已修复序号）与 --issues（未修复、需流转的序号）给出，
    二者合起来必须覆盖当前轮全部问题，才算"都有反馈"，否则拒绝。
    之前已用 resolve/flow 单独处理的问题（verified/flowed）视为已有反馈，
    直接沿用其状态归类；其余 pending/deployed 问题必须由本次 --resolved/--issues 覆盖。

    --issues：未修复问题序号（逗号分隔），这些问题会流转进新轮次。
    --new-issues：与流转问题一一对应的 JSON 数组（含新方案 title/desc/solution/image）。
    --resolved：本次判定为已修复的序号（逗号分隔），执行销项，不进新轮次。
    --append-issues：新轮次中同时登记的新发现问题 JSON 数组，与流转问题一起循环。
    --round：当前轮次；省略则自动选最新的 deployed/flowed 轮次。

    即使没有未修复问题，也会创建空的新轮次承接后续新问题。
    """
    project_dir = os.path.abspath(args.project_dir)
    state_root = resolve_state_root(project_dir, args.scope)
    content = read_doc(state_root)
    header, blocks = split_blocks(content)

    # 1) 选定当前轮
    rid = args.round
    if rid is None:
        # mixed 轮次也可能已部署（问题混合只是总览），纳入候选后由
        # assert_round_deployed 按问题状态做硬校验，避免漏选。
        candidates = [rid for rid, b in blocks
                      if norm_status(block_status(b)) in ("deployed", "flowed", "mixed")]
        if not candidates:
            raise ValueError("没有可进入下一轮的轮次（需先部署，且当前轮为待验证状态）")
        rid = candidates[0]
    src = next((b for r, b in blocks if r == rid), None)
    if src is None:
        raise ValueError(f"找不到第 {rid} 轮")
    # 硬校验：必须已部署验证，才能进入下一轮（部署前修改应留在本轮）
    src = assert_round_deployed(blocks, rid, "进入下一轮")

    issues = block_issues(src)
    if not issues:
        raise ValueError(f"第 {rid} 轮没有任何问题，无法进入下一轮")
    status_by_id = {iid: st for iid, st, t, d, lin in issues}
    all_ids = list(status_by_id.keys())

    def parse_seqs(raw):
        if raw is None:
            return None
        return [f"{rid}-{n.strip()}" for n in raw.split(",") if n.strip()]

    flow_ids = parse_seqs(args.issues)        # 未修复，要流转
    resolved_ids = parse_seqs(args.resolved)  # 已修复，销项

    # 2) 归类：只要用户给了任一侧反馈列表，就严格按列表校验覆盖；
    #    两侧都省略时，沿用已处理状态，其余（含 proposed/fixed）视为已修复。
    explicit = args.issues is not None or args.resolved is not None
    if not explicit:
        flow_ids = [iid for iid in all_ids
                    if norm_status(status_by_id[iid]) == "flowed"]
        resolved_ids = [iid for iid in all_ids
                        if norm_status(status_by_id[iid]) != "flowed"]
    else:
        flow_ids = flow_ids or []
        resolved_ids = resolved_ids or []

    # 去重并校验归属
    flow_ids = list(dict.fromkeys(i for i in flow_ids if i in all_ids))
    resolved_ids = list(dict.fromkeys(i for i in resolved_ids if i in all_ids))
    overlap = set(flow_ids) & set(resolved_ids)
    if overlap:
        raise ValueError(f"问题不可同时标记已修复与未修复：{sorted(overlap)}")
    covered = set(flow_ids) | set(resolved_ids)
    missing = [i for i in all_ids if i not in covered]
    if missing:
        raise ValueError(
            f"第 {rid} 轮还有问题未反馈：{missing}。"
            "请用 --resolved 给出已修复序号、--issues 给出未修复序号，二者需覆盖全部问题。"
        )

    # 3) 新轮次条目：流转问题（带来源与新方案）+ 新发现的问题
    originals = {iid: extract_issue_from_block(src, iid) for iid in flow_ids}
    new_items = []
    if args.new_issues:
        parsed = json.loads(args.new_issues)
        if not isinstance(parsed, list) or len(parsed) != len(flow_ids):
            raise ValueError("new-issues 必须是与流转问题等长的 JSON 数组")
        new_items = list(parsed)
    if not new_items:
        new_items = [{} for _ in flow_ids]
    elif len(new_items) < len(flow_ids):
        new_items += [{} for _ in range(len(flow_ids) - len(new_items))]
    for iid in flow_ids:
        o = originals[iid]
        old_sol_txt = ("；".join(str(x) for x in o['old_solution'])
                       if isinstance(o['old_solution'], list)
                       else str(o['old_solution']))
        source = f"由第 {rid} 轮 {iid} 流转（原方案：{old_sol_txt or '无'}）"
        idx = flow_ids.index(iid)
        item = new_items[idx]
        item.setdefault("title", o["title"])
        item.setdefault("desc", o["desc"])
        item.setdefault("solution", "（待补充新方案）")
        item.setdefault("source", source)
        item.setdefault("lineage", o["lineage"])
        if o["image"]:
            item.setdefault("image", o["image"])
        if o.get("images"):
            cur = item.get("images") or []
            item["images"] = list(dict.fromkeys(list(cur) + list(o["images"])))
        new_items[idx] = item

    if args.append_issues:
        extra = json.loads(args.append_issues)
        if not isinstance(extra, list):
            raise ValueError("append-issues 必须是 JSON 数组")
        # 新发现的问题同样必须同步带方案
        require_solutions(extra, "新发现问题（append-issues）")
        for item in extra:
            item.setdefault("source", f"第 {rid} 轮后新发现")
        new_items.extend(extra)

    ts = now_str()
    # 4) 销项已修复问题；流转问题标记 flowed（写入处理时间）
    if resolved_ids:
        content, _ = _set_issue_status(content, resolved_ids, "verified", done_ts=ts)
    if flow_ids:
        content, _ = _set_issue_status(content, flow_ids, "flowed", done_ts=ts)
    header, blocks = split_blocks(content)

    # 5) 创建新轮次置顶；没有流转/新问题也建空轮次承接后续
    new_rid = next_round_id(blocks)
    title = args.title or f"第 {rid} 轮反馈后新一轮"
    new_text = render_new_block(new_rid, title, ts)
    if new_items:
        new_text = append_to_block(new_text, new_rid, new_items, ts)
    blocks = [(new_rid, new_text)] + blocks

    # 6) 重算状态 + 存档 + 写回
    content = assemble(header, blocks)
    content = _refresh_block_statuses(content)
    header, blocks = split_blocks(content)
    keep = load_keep(state_root)
    blocks, archived = archive_old_rounds(state_root, blocks, keep)
    write_doc(state_root, assemble(header, blocks))
    print(json.dumps(
        {"ok": True, "from_round": rid, "new_round": new_rid,
         "resolved": len(resolved_ids), "flowed": len(flow_ids),
         "new_issues": len(new_items), "time": ts,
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
    p = sub.add_parser("execute")
    p.add_argument("project_dir"); p.add_argument("--round", type=int, required=True)
    p.add_argument("--issues", required=True, help="逗号分隔的问题序号，标记方案已执行待部署")
    add_scope(p); p.set_defaults(func=cmd_execute)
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
    p = sub.add_parser("next")
    p.add_argument("project_dir")
    p.add_argument("--round", type=int, default=None,
                   help="当前轮次；省略则自动选最新的已部署/含流转轮次")
    p.add_argument("--resolved", default=None,
                   help="本次判定为已修复的问题序号（逗号分隔）；省略则把当前轮 pending/deployed 问题视为已修复")
    p.add_argument("--issues", default=None,
                   help="要流转进下一轮的未修复问题序号（逗号分隔）；省略则自动取所有 flowed/rework 问题")
    p.add_argument("--new-issues", default=None,
                   help="与流转问题一一对应的 JSON 数组（含新方案）")
    p.add_argument("--append-issues", default=None,
                   help="新轮次中同时登记的新发现问题的 JSON 数组")
    p.add_argument("--title", default=None, help="新轮次标题")
    add_scope(p); p.set_defaults(func=cmd_next)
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
