# -*- coding: utf-8 -*-
"""把问题记录数据渲染为静态 HTML 展示页。

输入 data 结构（由 issue_tracker 解析 MD 后传入）：
{
  "project": str,
  "rounds": [ {round, status, time, title, issues:[
        {seq, id, status, title, desc, solution, image, source}]} ],
  "keep": int,
  "archived": int,
  "generated_at": str
}
状态（五态）：proposed 方案已出未执行 / fixed 方案已执行待部署 /
  deployed 已部署待验证 / verified 已解决 / flowed 流转下一轮。
  兼容旧文档的 pending（视为 fixed）、rework（视为 flowed）。
统计口径：按问题血缘 lineage 去重——同一问题流转多次只算一次；「问题总数」为
独立问题数，「已销项/待验证」取最新状态，「已流转」为历史上发生过流转的独立问题数。
"""
from html import escape

CSS = """
  :root{
    --bg:#f4f6fb; --card:#ffffff; --text:#1f2937; --muted:#6b7280;
    --line:#e5e7eb; --brand:#4f46e5; --brand-soft:#eef2ff;
    --proposed:#0891b2; --proposed-bg:#cffafe;
    --fixed:#d97706; --fixed-bg:#fef3c7;
    --pending:#d97706; --pending-bg:#fef3c7;
    --deployed:#2563eb; --deployed-bg:#dbeafe;
    --verified:#059669; --verified-bg:#d1fae5;
    --flowed:#7c3aed; --flowed-bg:#ede9fe;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--text);
    font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;
    line-height:1.65;padding-bottom:60px}
  .wrap{max-width:940px;margin:0 auto;padding:0 24px}
  .hero{background:linear-gradient(135deg,#eef2ff 0%,#faf5ff 55%,#ecfeff 100%);
    border-bottom:1px solid #e0e7ff;padding:38px 0 30px}
  .hero .tag{display:inline-block;font-size:12px;letter-spacing:.08em;color:var(--brand);
    background:#fff;border:1px solid #c7d2fe;border-radius:999px;padding:3px 12px;font-weight:600}
  .hero h1{margin:14px 0 6px;font-size:28px;letter-spacing:-.02em}
  .hero .meta{color:var(--muted);font-size:13px}
  .hero .meta b{color:var(--text);font-weight:600}
  .stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(110px,1fr));gap:12px;margin-top:22px}
  .stat{background:#fff;border:1px solid var(--line);border-radius:12px;padding:14px 16px;
    box-shadow:0 1px 2px rgba(16,24,40,.04)}
  .stat .n{font-size:24px;font-weight:700;line-height:1.1}
  .stat .l{font-size:12px;color:var(--muted);margin-top:4px}
  .legend{display:flex;flex-wrap:wrap;gap:8px;margin:24px 0 10px;font-size:12px;color:var(--muted)}
  .legend span{display:inline-flex;align-items:center;gap:6px;background:#fff;
    border:1px solid var(--line);border-radius:999px;padding:4px 10px}
  .dot{width:8px;height:8px;border-radius:50%;display:inline-block}
  .round{background:var(--card);border:1px solid var(--line);border-radius:16px;
    margin:16px 0;overflow:hidden;box-shadow:0 4px 16px rgba(16,24,40,.05)}
  .round.latest{border-color:#c7d2fe;box-shadow:0 6px 24px rgba(79,70,229,.12)}
  .round-head{display:flex;align-items:center;gap:12px;padding:16px 20px;
    border-bottom:1px solid var(--line);background:#fafbff;flex-wrap:wrap}
  .round.latest .round-head{background:linear-gradient(90deg,#eef2ff,#fafbff)}
  .round-head h2{margin:0;font-size:17px}
  .round-time{font-size:12px;color:var(--muted);font-variant-numeric:tabular-nums}
  .badge{font-size:11px;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap}
  .b-proposed{color:var(--proposed);background:var(--proposed-bg)}
  .b-fixed{color:var(--fixed);background:var(--fixed-bg)}
  .b-pending{color:var(--pending);background:var(--pending-bg)}
  .b-deployed{color:var(--deployed);background:var(--deployed-bg)}
  .b-verified{color:var(--verified);background:var(--verified-bg)}
  .b-flowed{color:var(--flowed);background:var(--flowed-bg)}
  .b-mixed{color:#7c3aed;background:#f3e8ff}
  .round-head .spacer{flex:1}
  .round-head .count{font-size:12px;color:var(--muted)}
  /* 轮次总览：各状态分布小标签 */
  .dist{display:inline-flex;gap:8px;flex-wrap:wrap;margin-left:4px}
  .dist span{display:inline-flex;align-items:center;gap:3px;font-size:11px;color:var(--muted)}
  .dist i{width:7px;height:7px;border-radius:50%;display:inline-block}
  .dist b{color:#374151;font-weight:700}
  .progress{height:4px;background:#eef2f7}
  .progress i{display:block;height:100%;background:linear-gradient(90deg,#34d399,#059669)}
  .issues{padding:6px 20px 16px}
  .issue{display:flex;gap:14px;padding:16px 0;border-bottom:1px dashed var(--line)}
  .issue:last-child{border-bottom:0}
  .num{flex:0 0 30px;height:30px;border-radius:9px;background:var(--brand-soft);
    color:var(--brand);font-weight:700;font-size:13px;display:flex;align-items:center;justify-content:center}
  .issue-body{flex:1;min-width:0}
  .issue-title{font-weight:700;font-size:15px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
  .issue-title .state{width:9px;height:9px;border-radius:50%;display:inline-block;flex:0 0 auto}
  .s-proposed{background:var(--proposed)} .s-fixed{background:var(--fixed)}
  .s-pending{background:var(--pending)} .s-deployed{background:var(--deployed)}
  .s-verified{background:var(--verified)} .s-flowed{background:var(--flowed)}
  .issue-time{margin:5px 0 8px;font-size:11px;color:var(--muted);
    font-variant-numeric:tabular-nums;display:flex;flex-wrap:wrap;gap:12px}
  .issue-time span{display:inline-flex;align-items:center;gap:4px}
  .issue-time .done{color:var(--verified)}
  .desc{margin:6px 0 10px;font-size:14px;color:#374151}
  /* 分点排版：思考过程（有序步骤）+ 方案（做了哪些事） */
  .think,.plan{margin-top:10px;font-size:13px}
  .think-hd,.plan-hd{display:flex;align-items:center;gap:6px;font-weight:700;
    font-size:12px;letter-spacing:.3px;margin-bottom:6px}
  .think-hd{color:#6366f1}
  .plan-hd{color:var(--brand)}
  .think-hd::before,.plan-hd::before{content:"";width:3px;height:13px;border-radius:2px;background:currentColor}
  .steps{margin:0;padding:0;list-style:none;counter-reset:step}
  .steps li{position:relative;padding:4px 0 4px 30px;line-height:1.6;
    color:#374151;border-bottom:1px dashed var(--line)}
  .steps li:last-child{border-bottom:none}
  .steps li::before{counter-increment:step;content:counter(step);
    position:absolute;left:0;top:5px;width:20px;height:20px;border-radius:50%;
    display:flex;align-items:center;justify-content:center;font-size:11px;
    font-weight:700;color:#fff;background:#a5b4fc}
  .steps.done li::before{background:var(--brand)}
  .steps li .t{color:#334155}
  .source{margin:0 0 10px;font-size:12px;color:var(--flowed);
    background:var(--flowed-bg);border-radius:6px;padding:5px 10px;display:inline-block}
  .sol{background:#f8fafc;border-left:3px solid #a5b4fc;border-radius:0 8px 8px 0;
    margin-top:10px;padding:8px 12px;font-size:13px;color:#334155}
  .sol b{color:var(--brand)}
  .sol-missing{background:#fff7ed;border-left-color:#f59e0b;color:#b45309;
    font-weight:600}
  .shots{margin-top:12px;border:1px solid var(--line);border-radius:10px;
    overflow:hidden;background:#fff;max-width:420px}
  .shots .track{display:flex;overflow-x:auto;scroll-snap-type:x mandatory;
    scrollbar-width:none;-webkit-overflow-scrolling:touch}
  .shots .track::-webkit-scrollbar{display:none}
  .shots .slide{flex:0 0 100%;scroll-snap-align:start;position:relative;background:#fafafa}
  .shots .slide img{display:block;width:100%;height:auto;cursor:zoom-in;transition:opacity .2s}
  .shots .slide img:hover{opacity:.9}
  .shots .nav{position:absolute;top:50%;transform:translateY(-50%);width:30px;height:30px;
    border-radius:50%;border:1px solid var(--line);background:rgba(255,255,255,.9);
    color:var(--text);font-size:18px;line-height:1;cursor:pointer;display:flex;
    align-items:center;justify-content:center;box-shadow:0 1px 4px rgba(16,24,40,.12)}
  .shots .nav:hover{background:var(--brand-soft);color:var(--brand)}
  .shots .nav.prev{left:8px} .shots .nav.next{right:8px}
  .shots .dots{display:flex;justify-content:center;gap:6px;padding:8px 0}
  .shots .dots i{width:7px;height:7px;border-radius:50%;background:#cbd5e1;
    display:inline-block;transition:background .2s,transform .2s}
  .shots .dots i.on{background:var(--brand);transform:scale(1.25)}
  .shots .cap{font-size:11px;color:var(--muted);padding:6px 10px;background:#fafafa;
    border-top:1px solid var(--line);text-align:center}
  .lb{display:none;position:fixed;inset:0;z-index:9999;background:rgba(241,245,249,.97);
    align-items:center;justify-content:center;padding:40px}
  .lb.show{display:flex}
  .lb img{max-width:100%;max-height:100%;object-fit:contain;border-radius:10px;
    box-shadow:0 20px 60px rgba(16,24,40,.25);background:#fff;
    cursor:grab;transform-origin:center center;will-change:transform}
  .lb img.drag{cursor:grabbing}
  .lb img.zoomed{max-width:none;max-height:none}
  .lb .hint{position:absolute;top:24px;left:28px;font-size:12px;color:var(--muted);
    background:rgba(255,255,255,.85);border:1px solid var(--line);border-radius:8px;
    padding:6px 10px;line-height:1.6}
  .lb .close{position:absolute;top:22px;right:28px;width:40px;height:40px;border-radius:50%;
    border:1px solid var(--line);background:#fff;color:var(--text);font-size:24px;
    line-height:1;cursor:pointer;box-shadow:0 2px 8px rgba(16,24,40,.08)}
  .lb .close:hover{background:var(--brand-soft);color:var(--brand)}
  .lb .cap{position:absolute;bottom:22px;left:0;right:0;text-align:center;
    font-size:13px;color:var(--muted)}
  .lb .nav{position:absolute;top:50%;transform:translateY(-50%);width:48px;height:48px;
    border-radius:50%;border:1px solid var(--line);background:rgba(255,255,255,.92);
    color:var(--text);font-size:28px;line-height:1;cursor:pointer;
    box-shadow:0 2px 12px rgba(16,24,40,.14);display:flex;align-items:center;justify-content:center}
  .lb .nav:hover{background:var(--brand-soft);color:var(--brand)}
  .lb .nav.prev{left:28px} .lb .nav.next{right:28px}
  .shot .cap{font-size:11px;color:var(--muted);padding:6px 10px;background:#fafafa;border-top:1px solid var(--line)}
  .note{margin-top:24px;background:#fff;border:1px dashed #cbd5e1;border-radius:12px;
    padding:16px 20px;font-size:13px;color:var(--muted)}
  .note b{color:var(--text)}
  .note ol{margin:8px 0 0;padding-left:20px}
  footer{text-align:center;color:#9ca3af;font-size:12px;margin-top:30px;line-height:1.8}
"""

LIGHTBOX = """
<div class="lb" id="lb" title="点击背景或按 ESC 关闭">
  <button class="close" type="button" aria-label="关闭">&times;</button>
  <button class="nav prev" id="lb-prev" type="button" aria-label="上一张">&#8249;</button>
  <button class="nav next" id="lb-next" type="button" aria-label="下一张">&#8250;</button>
  <div class="hint">滚轮缩放 · 拖动平移 · 双击复位 · ←/→ 切图 · ESC 关闭</div>
  <img id="lb-img" src="" alt="放大图">
  <div class="cap" id="lb-cap"></div>
</div>
<script>
(function(){
  var lb=document.getElementById('lb'),
      img=document.getElementById('lb-img'),
      cap=document.getElementById('lb-cap'),
      close=lb.querySelector('.close'),
      prev=document.getElementById('lb-prev'),
      next=document.getElementById('lb-next');
  var gallery=[], index=0;
  var scale=1, tx=0, ty=0, dragging=false, sx=0, sy=0, ox=0, oy=0;
  var MIN=0.5, MAX=6;
  function apply(){ img.style.transform='translate('+tx+'px,'+ty+'px) scale('+scale+')'; }
  function reset(){ scale=1; tx=0; ty=0; apply(); }
  function showAt(i){
    if(!gallery.length) return;
    index=(i+gallery.length)%gallery.length;
    var el=gallery[index];
    img.src=el.src; cap.textContent=(index+1)+' / '+gallery.length+'　'+(el.dataset.cap||el.alt||'');
    reset();
  }
  function open(el){
    var group=el.closest('.shots');
    gallery = group ? Array.prototype.slice.call(group.querySelectorAll('img.zoomable')) : [el];
    showAt(gallery.indexOf(el));
    lb.classList.add('show'); document.body.style.overflow='hidden';
  }
  function hide(){
    lb.classList.remove('show'); img.src=''; img.classList.remove('zoomed');
    document.body.style.overflow=''; reset(); gallery=[];
  }
  function zoomAt(clientX, clientY, factor){
    var next=Math.min(MAX, Math.max(MIN, scale*factor));
    var k=next/scale;
    var r=img.getBoundingClientRect();
    var cx=r.left+r.width/2, cy=r.top+r.height/2;
    var dx=clientX-cx, dy=clientY-cy;
    tx = clientX-(cx+dx*k) + tx*k;
    ty = clientY-(cy+dy*k) + ty*k;
    scale=next;
    if(scale>1.0001) img.classList.add('zoomed'); else img.classList.remove('zoomed');
    apply();
  }
  lb.addEventListener('wheel',function(e){
    if(!lb.classList.contains('show')) return;
    e.preventDefault();
    zoomAt(e.clientX, e.clientY, e.deltaY<0 ? 1.15 : 1/1.15);
  },{passive:false});
  img.addEventListener('mousedown',function(e){
    dragging=true; sx=e.clientX; sy=e.clientY; ox=tx; oy=ty;
    img.classList.add('drag'); e.preventDefault();
  });
  document.addEventListener('mousemove',function(e){
    if(!dragging) return;
    tx=ox+(e.clientX-sx); ty=oy+(e.clientY-sy); apply();
  });
  document.addEventListener('mouseup',function(){ dragging=false; img.classList.remove('drag'); });
  img.addEventListener('dblclick',function(e){ e.stopPropagation(); reset(); });
  prev.addEventListener('click',function(e){ e.stopPropagation(); showAt(index-1); });
  next.addEventListener('click',function(e){ e.stopPropagation(); showAt(index+1); });
  document.addEventListener('click',function(e){
    var t=e.target;
    if(t.classList && t.classList.contains('zoomable')){ open(t); return; }
    if(t===lb || t===close || t===cap){ hide(); }
  });
  document.addEventListener('keydown',function(e){
    if(!lb.classList.contains('show')) return;
    if(e.key==='Escape'){ hide(); }
    else if(e.key==='ArrowLeft'){ showAt(index-1); }
    else if(e.key==='ArrowRight'){ showAt(index+1); }
  });
  // 卡片滚动时同步圆点
  document.querySelectorAll('.shots').forEach(function(g){
    var track=g.querySelector('.track'), dots=g.querySelectorAll('.dots i');
    if(!track) return;
    track.addEventListener('scroll',function(){
      var i=Math.round(track.scrollLeft/track.clientWidth);
      dots.forEach(function(d,j){ d.classList.toggle('on', j===i); });
    },{passive:true});
    // nav 按钮滚动对应卡片
    g.querySelectorAll('.nav').forEach(function(b){
      b.addEventListener('click',function(e){
        e.stopPropagation();
        var dir=b.classList.contains('next')?1:-1;
        var i=Math.round(track.scrollLeft/track.clientWidth)+dir;
        track.scrollTo({left:i*track.clientWidth, behavior:'smooth'});
      });
    });
  });
})();
</script>"""

LABEL = {
    "proposed": "📝 方案已出未执行", "fixed": "⏳ 方案已执行待部署",
    "deployed": "🚀 已部署待验证", "verified": "✅ 已解决", "flowed": "↪️ 流转下一轮",
    "pending": "⏳ 方案已执行待部署", "rework": "↪️ 流转下一轮",
}
SHORT = {
    "proposed": "方案未执行", "fixed": "待部署", "deployed": "待验证",
    "verified": "已解决", "flowed": "已流转", "pending": "待部署", "rework": "已流转",
}
FLOWED_STATES = ("flowed", "rework")


def norm(st):
    return {"pending": "fixed", "rework": "flowed"}.get(st, st)


# 轮次总览状态优先级（越靠前越"终态"）
_OVERVIEW_ORDER = ("verified", "flowed", "deployed", "fixed", "proposed")
_OVERVIEW_LABEL = {
    "verified": "✅ 全部已解决", "flowed": "↪️ 全部已流转",
    "deployed": "🚀 全部待验证", "fixed": "⏳ 全部待部署",
    "proposed": "📝 全部未执行", "mixed": "🔄 进行中",
}


def round_overview(states):
    """由一轮内各问题的状态，算出整轮的总览徽章。

    全部问题同一状态 -> 该状态的"全部X"文案；
    多种状态并存 -> mixed「进行中」，避免用某个问题的状态以偏概全。
    """
    norms = [norm(s) for s in states]
    if not norms:
        return "proposed", "📝 暂无问题"
    uniq = set(norms)
    if len(uniq) == 1:
        k = norms[0]
        return k, _OVERVIEW_LABEL.get(k, k)
    return "mixed", "🔄 进行中"


def state_distribution(states):
    """返回 [(状态key, 数量)]，按流程顺序排列，用于轮次头部的总览分布标签。"""
    counts = {}
    for s in states:
        k = norm(s)
        counts[k] = counts.get(k, 0) + 1
    return [(k, counts[k]) for k in _OVERVIEW_ORDER if k in counts]


def _stat(n, label, color=""):
    style = f' style="color:{color}"' if color else ""
    return f'<div class="stat"><div class="n"{style}>{n}</div><div class="l">{escape(label)}</div></div>'


def dedup_issues(rounds):
    """按 lineage 归并同一逻辑问题的多次流转记录，返回 [(lineage, 当前状态, 是否曾流转)]。

    轮次列表按「由近及远」排列（最新在前），因此第一次出现的 lineage 即为当前状态；
    历史任一记录为 flowed/rework 则「曾流转」为真。状态统一经 norm() 归一到五态，
    兼容旧文档的 pending/rework。
    """
    seen = {}
    for r in rounds:
        for it in r["issues"]:
            lin = it.get("lineage") or it["id"]
            cur = norm(it["status"])
            if lin in seen:
                if cur == "flowed":
                    seen[lin] = (seen[lin][0], True)
                continue
            seen[lin] = (cur, cur == "flowed")
    return [(lin, cur, flowed) for lin, (cur, flowed) in seen.items()]


def render(data):
    rounds = data["rounds"]
    unique = dedup_issues(rounds)              # 按独立问题去重，流转不重复计数
    total = len(unique)
    counts = {k: 0 for k in ("proposed", "fixed", "deployed", "verified", "flowed")}
    for _, cur, _ in unique:
        counts[cur] += 1
    flowed = sum(1 for _, _, ever in unique if ever)   # 历史上发生过流转的独立问题数

    stats = "".join([
        _stat(len(rounds), "当前轮次"),
        _stat(total, "问题总数"),
        _stat(counts["proposed"], "方案未执行", "var(--proposed)"),
        _stat(counts["fixed"], "待部署", "var(--fixed)"),
        _stat(counts["deployed"], "待验证", "var(--deployed)"),
        _stat(counts["verified"], "已解决", "var(--verified)"),
        _stat(flowed, "曾流转", "var(--flowed)"),
    ])

    legend = "".join(
        f'<span><i class="dot s-{k}"></i>{v}</span>'
        for k, v in LABEL.items() if k in ("proposed", "fixed", "deployed", "verified", "flowed")
    )

    blocks = []
    for idx, r in enumerate(rounds):
        issues = r["issues"]
        done = sum(1 for i in issues if i["status"] == "verified")
        pct = round(done / len(issues) * 100) if issues else 0
        latest = " latest" if idx == 0 else ""
        st = r["status"]
        nst = norm(st)
        states = [norm(i["status"]) for i in issues]
        # 轮次状态是整轮总览，按问题状态分布计算，不再照搬某个问题的状态/round 锚点
        ov_key, ov_txt = round_overview(states)
        badge_cls = f"b-{ov_key}"
        badge_txt = ov_txt
        dist = state_distribution(states)
        # 状态分布明细放在 title 与内联标签，便于用户核对"总览"含义
        dist_detail = "、".join(f"{SHORT.get(k, k)} {n}" for k, n in dist)
        dist_html = '<span class="dist">' + "".join(
            f'<span><i class="s-{k}" style="background:var(--{k})"></i>'
            f'{SHORT.get(k, k)} <b>{n}</b></span>' for k, n in dist
        ) + '</span>'
        head = (
            f'<div class="round-head">'
            f'<h2>第 {r["round"]} 轮</h2>'
            f'<span class="round-time">🕐 {escape(r["time"])}</span>'
            f'<span class="badge {badge_cls}" title="本轮状态总览：{escape(dist_detail)}">{badge_txt}</span>'
            f'{dist_html}'
            f'<span class="spacer"></span>'
            f'<span class="count">{len(issues)} 个问题 · {done} 已销项</span>'
            f'</div>'
            f'<div class="progress"><i style="width:{pct}%"></i></div>'
        )
        items = []
        for it in issues:
            ist = norm(it["status"])
            state = f'<i class="state s-{ist}"></i>'
            # 每个问题都显示状态徽章（含 proposed）；轮次徽章是总览，二者并存不冲突。
            badge = f'<span class="badge b-{ist}">{LABEL.get(ist, SHORT.get(ist, ist))}</span>'
            # 方案：分点数组渲染为有序列表；单段文本保持原样
            sol_val = it.get("solution")
            # 方案标题只写「方案」——待办/已办的状态语义由问题徽章表达，不再重复。
            if isinstance(sol_val, list) and sol_val:
                lis = "".join(f'<li><span class="t">{escape(str(x))}</span></li>' for x in sol_val)
                sol = (f'<div class="plan"><div class="plan-hd">方案</div>'
                       f'<ol class="steps{" done" if ist != "proposed" else ""}">{lis}</ol></div>')
            elif sol_val and str(sol_val).strip():
                sol = f'<div class="sol"><b>方案：</b>{escape(str(sol_val))}</div>'
            else:
                # 方案是记录问题的必填项；缺失时醒目提示，避免"配图下方空白"。
                sol = ('<div class="sol sol-missing"><b>方案：</b>'
                       '⚠️ 未记录修复方案，请补齐（记录问题时必须同步给出方案）</div>')
            shot = ""
            imgs = it.get("images") or ([it["image"]] if it.get("image") else [])
            imgs = [x for x in imgs if x]
            if imgs:
                slides = []
                for im in imgs:
                    slides.append(
                        f'<div class="slide"><img src="{escape(im, quote=True)}" '
                        f'alt="{escape(it["title"], quote=True)}" class="zoomable" '
                        f'data-cap="{escape(it["title"], quote=True)}"></div>')
                nav = ""
                dots = ""
                if len(imgs) > 1:
                    nav = ('<button class="nav prev" type="button" aria-label="上一张">&#8249;</button>'
                           '<button class="nav next" type="button" aria-label="下一张">&#8250;</button>')
                    dots = '<div class="dots">' + "".join(
                        f'<i class="{"on" if j == 0 else ""}"></i>' for j in range(len(imgs))
                    ) + '</div>'
                cap_txt = (f'配图 {len(imgs)} 张 · 左右滑动 / 点击放大' if len(imgs) > 1
                           else f'配图：{escape(it["title"])} · 点击放大')
                shot = (f'<div class="shots"><div class="track">{"".join(slides)}</div>'
                        f'{nav}{dots}<div class="cap">{cap_txt}</div></div>')
            source = ""
            if it.get("source"):
                source = f'<div class="source">↪️ {escape(it["source"])}</div>'
            tline = ""
            if it.get("time") or it.get("done"):
                parts = []
                if it.get("time"):
                    parts.append(f'<span>🕐 创建 {escape(it["time"])}</span>')
                if it.get("done"):
                    parts.append(f'<span class="done">✅ 处理 {escape(it["done"])}</span>')
                tline = f'<div class="issue-time">{"".join(parts)}</div>'
            # 思考过程：分点数组渲染为有序步骤；单段文本保持 <p> 原样
            desc_val = it.get("desc")
            if isinstance(desc_val, list) and desc_val:
                lis = "".join(f'<li><span class="t">{escape(str(x))}</span></li>' for x in desc_val)
                desc_html = (f'<div class="think"><div class="think-hd">思考过程</div>'
                             f'<ol class="steps">{lis}</ol></div>')
            else:
                desc_html = f'<p class="desc">{escape(str(desc_val or ""))}</p>'
            items.append(
                f'<div class="issue"><div class="num">{it["seq"]}</div>'
                f'<div class="issue-body">'
                f'<div class="issue-title">{state}{escape(it["title"])}{badge}</div>'
                f'{tline}{source}{desc_html}{shot}{sol}'
                f'</div></div>'
            )
        blocks.append(
            f'<section class="round{latest}">{head}<div class="issues">{"".join(items)}</div></section>'
        )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>开发问题记录 · {escape(data['project'])}</title>
<style>{CSS}</style>
</head>
<body>
<div class="hero"><div class="wrap">
  <span class="tag">DEV ISSUE TRACKER · 开发问题记录</span>
  <h1>开发问题记录</h1>
  <div class="meta">项目：<b>{escape(data['project'])}</b> &nbsp;·&nbsp;
    生成时间：<b>{escape(data['generated_at'])}</b> &nbsp;·&nbsp;
    存档策略：<b>仅保留最近 {data['keep']} 轮</b></div>
  <div class="stats">{stats}</div>
</div></div>
<div class="wrap">
  <div class="legend">{legend}</div>
  {''.join(blocks) if blocks else '<div class="note">暂无问题记录。</div>'}
  <div class="note">
    <b>使用说明</b>
    <ol>
      <li>每轮可包含多个问题。状态流转：<b>📝 方案已出未执行</b> →（execute）<b>⏳ 方案已执行待部署</b>
        →（deploy）<b>🚀 已部署待验证</b> → 验证后 <b>✅ 已解决</b> 或 <b>↪️ 流转下一轮</b>。</li>
      <li>部署后输出本页，由你逐项确认 Bug 是否真的修好了；未部署的问题不会被推进到下一轮。</li>
      <li>轮次按时间<b>由近及远</b>排列；超过 {data['keep']} 轮的历史自动归档至
        <code>archive/DEV_ISSUES_ARCHIVE.md</code>（当前已归档 <b>{data['archived']}</b> 轮）。</li>
      <li>顶部统计<b>按问题去重</b>：同一问题流转多轮只算 1 个；「问题总数」为独立问题数，
        各状态取该问题最新状态，「曾流转」为历史上流转过的独立问题数。</li>
    </ol>
  </div>
  <footer>由 dev-issue-tracker 技能生成 · 时间戳精确到秒 · 静态页面无卡顿</footer>
</div>
{LIGHTBOX}
</body>
</html>"""
