"""Draw an argument map page from an Argdown file.

    python3 agent/make_argument_map.py data/arguments/2026-12-item-500.argdown

Reads a subset of Argdown: a YAML front matter between === lines; statements "[Title]: text {data}";
and, indented beneath them, "+ <Title>: text {data}" (a point for the claim above) and
"- <Title>: text {data}" (a point against it). "<Title>" alone refers to a claim defined elsewhere.
Writes docs/argument-map-<session>.html. Add --public for the published version; without it the page
is marked as a private draft. Needs PyYAML.
"""
import re, sys, os, html, datetime, yaml
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LINE = re.compile(r"^(?P<ind>\s*)(?:(?P<rel>[+-])\s+)?(?P<br>[\[<])(?P<title>[^\]>]+)[\]>](?::\s*(?P<text>.*?))?\s*(?P<data>\{.*\})?\s*$")
def load(path):
    raw = open(path, encoding="utf-8").read()
    fm = re.match(r"===\n(.*?)\n===\n", raw, re.S)
    meta = yaml.safe_load(fm[1]); body = raw[fm.end():]
    nodes, roots, stack = {}, [], []
    for ln in body.split("\n"):
        if not ln.strip() or ln.strip().startswith("//"): continue
        m = LINE.match(ln)
        if not m: raise SystemExit(f"cannot read line: {ln[:80]}")
        t = m["title"].strip(); depth = len(m["ind"]) // 2
        if m["text"]:
            if t in nodes: raise SystemExit(f"defined twice: {t}")
            d = yaml.safe_load(m["data"]) if m["data"] else {}
            nodes[t] = dict(title=t, text=m["text"].strip(), moments=d.get("moments", []), ack=d.get("acknowledged", []), outcome=d.get("outcome"), kids=[])
        entry = dict(title=t, rel=m["rel"], ref=not m["text"])
        if depth == 0: roots.append(t)
        else: nodes[stack[depth - 1]]["kids"].append(entry)
        stack[depth:] = [t]
    for n in nodes.values():
        for k in n["kids"]:
            if k["title"] not in nodes: raise SystemExit(f"reference to undefined claim: {k['title']}")
    return meta, nodes, roots
def clock(s): return f"{s // 3600}:{s % 3600 // 60:02}:{s % 60:02}"
def slug(t): return "c-" + re.sub(r"[^a-z0-9]+", "-", t.lower()).strip("-")
PRIVATE = {"__ROBOTS__": '<meta name="robots" content="noindex">\n', "__SUFFIX__": " (private draft)",
           "__BANNER__": '<p class="draft"><strong>Private draft.</strong> This map is one reading of the debate, made from automatic captions. It has not been checked against the official report and is not for publication.</p>'}
PUBLIC = {"__ROBOTS__": "", "__SUFFIX__": "",
          "__BANNER__": '<p class="back"><a href="index.html">General Synod members</a></p>\n<p class="draft"><strong>Draft.</strong> This map is one reading of the debate, made from automatic captions. It has not yet been checked against the official report, which is not published.</p>'}
def render(meta, nodes, roots, public=False):
    V = meta["video"]; house = meta["speeches"]; sp = sorted(house); mover = set(meta.get("mover", [])); chair = sorted(meta.get("chair", []))
    e = html.escape
    def speech_of(m):
        """The start of the speech a moment falls in; None for the chair's rulings."""
        if any(c <= m < next((s for s in sp if s > c), 10**9) and not any(c < s <= m for s in sp) for c in chair): return None
        prev = [s for s in sp if s <= m]
        return prev[-1] if prev else None
    def who(moments):
        ss = {speech_of(m) for m in moments}; real = {s for s in ss if s is not None}
        if not real: return "From the chair"
        n = len(real); txt = f"{n} speech" + ("es" if n != 1 else "")
        if real <= mover: return "The mover" if n == 1 else f"The mover, {n} times"
        if real & mover: txt += ", including the mover"
        return "Made in " + txt
    def count(moments): return len({speech_of(m) for m in moments} - {None})
    def houses(moments):
        ss = {speech_of(m) for m in moments} - {None}
        c = {h: sum(1 for x in ss if house[x] == h) for h in "BCL"}
        return f'Bishops {c["B"]}, clergy {c["C"]}, laity {c["L"]}' if ss else ""
    def status(n):
        r = sum(1 for k in n["kids"] if k["rel"] == "-")
        reply = "No reply in the debate" if not r else ("1 reply" if r == 1 else f"{r} replies")
        ack = f'<span class="ack">✓ Accepted by speakers on the other side</span>{times(n["ack"])}' if n["ack"] else ""
        return f'<p class="src st"><span class="{"rep" if r else "norep"}">{reply}</span>{ack}</p>'
    checks = meta.get("checks", {}); paper = meta.get("paper", "")
    for t in checks:
        if t not in nodes: raise SystemExit(f"check for undefined claim: {t}")
    MARK = {"matches": ("✓", "Matches the paper"), "partly": ("≈", "Partly matches the paper"), "differs": ("✗", "Differs from the paper")}
    def checked(title):
        cs = checks.get(title, [])
        if not cs: return ""
        items = "".join(f'<li class="{c["result"]}"><span class="m" aria-hidden="true">{MARK[c["result"]][0]}</span><span><strong>{MARK[c["result"]][1]}.</strong> {e(c["text"])} '
                        f'<a class="t" href="{e(paper)}#page={c["page"]}" target="_blank" rel="noopener">PDF page {c["page"]}</a></span></li>' for c in cs)
        return f'<div class="chk"><p>Checked against GS 2473</p><ul>{items}</ul></div>'
    def times(moments):
        return "".join(f'<a class="t" href="{e(V)}&amp;t={m}s" target="_blank" rel="noopener">{clock(m)}</a>' for m in moments)
    def card(entry, parent_side, depth):
        n = nodes[entry["title"]]; rel = entry["rel"]; cls = "for" if rel == "+" else "against"
        tag = ("For this" if rel == "+" else "Against this") if depth > 1 else ("For" if rel == "+" else "Against")
        sign = "+" if rel == "+" else "−"
        if entry["ref"]:
            return f'<li class="node {cls} ref"><span class="tag"><span aria-hidden="true">{sign}</span> {tag}</span> <a href="#{slug(n["title"])}">{e(n["title"])}</a> <span class="see">(set out elsewhere on this page)</span></li>'
        kids = "".join(card(k, cls, depth + 1) for k in n["kids"])
        return (f'<li class="node {cls}" id="{slug(n["title"])}"><div class="box"><span class="tag"><span aria-hidden="true">{sign}</span> {tag}</span>'
                f'<h4>{e(n["title"])}</h4><p>{e(n["text"])}</p><p class="src"><span class="n">{who(n["moments"])}</span>{times(n["moments"])}</p>'
                f'<p class="src hs">{houses(n["moments"])}</p>{status(n)}{checked(n["title"])}</div>'
                + (f'<ul class="kids">{kids}</ul>' if kids else "") + "</li>")
    def diagram(r):
        """Boxes and lines: the contention on the left, points in the next column, replies to the right."""
        W, H, GAP, PITCH, W0, H0 = 236, 46, 56, 56, 210, 112
        row = [0.0]; boxes = []; lines = []; maxd = [1]
        def place(entry, depth):
            n = nodes[entry["title"]]; maxd[0] = max(maxd[0], depth)
            x = W0 + GAP + (depth - 1) * (W + GAP)
            ys = [] if entry["ref"] else [(place(k, depth + 1), k) for k in n["kids"]]
            if ys: y = (ys[0][0] + ys[-1][0]) / 2
            else: y = row[0] * PITCH; row[0] += 1
            for ky, k in ys:
                lines.append((x + W, y + H / 2, x + W + GAP, ky + H / 2, k["rel"], count(nodes[k["title"]]["moments"])))
            cls = ("for" if entry["rel"] == "+" else "against") + (" ref" if entry["ref"] else "")
            sign = "+" if entry["rel"] == "+" else "−"
            word = "For" if entry["rel"] == "+" else "Against"; c = count(n["moments"])
            boxes.append(f'<a class="d {cls}" href="#{slug(n["title"])}" style="left:{x}px;top:{y:.0f}px;width:{W}px;height:{H}px">'
                         f'<span class="s" aria-hidden="true">{sign}</span><span class="vh">{word}: </span><span class="tt">{e(n["title"])}</span><span class="c">{c}<span class="vh"> speech{"es" if c != 1 else ""}{", accepted by the other side" if n["ack"] else ""}</span>{'<span aria-hidden="true"> ✓</span>' if n["ack"] else ""}</span></a>')
            return y
        n = nodes[r]; tops = []
        for rel in "+-":
            for k in n["kids"]:
                if k["rel"] == rel: tops.append((place(k, 1), k))
            row[0] += 0.5
        height = (row[0] - 0.5 - 1) * PITCH + H
        y0 = max(0, min(height - H0, (tops[0][0] + tops[-1][0]) / 2 + H / 2 - H0 / 2))
        for ky, k in tops: lines.append((W0, y0 + H0 / 2, W0 + GAP, ky + H / 2, k["rel"], count(nodes[k["title"]]["moments"])))
        width = W0 + maxd[0] * (W + GAP)
        paths = "".join(f'<path class="{"for" if rel == "+" else "against"}" stroke-width="{1 + 0.75 * c:.2f}" d="M{x1:.0f} {y1:.0f} C{x1 + 30:.0f} {y1:.0f} {x2 - 30:.0f} {y2:.0f} {x2:.0f} {y2:.0f}"/>' for x1, y1, x2, y2, rel, c in lines)
        root = f'<div class="d root" style="left:0;top:{y0:.0f}px;width:{W0}px;height:{H0}px"><span>{e(n["text"])}</span></div>'
        return (f'<div class="dscroll" tabindex="0" role="group" aria-label="Diagram of the argument. The same content is set out in full below.">'
                f'<div class="diagram" style="width:{width}px;height:{height:.0f}px"><svg width="{width}" height="{height:.0f}" aria-hidden="true">{paths}</svg>{root}{"".join(boxes)}</div></div>'
                f'<p class="dnote">Each line joins a point to the claim it supports (green, +) or opposes (red, −). The number is how many speeches made the point, and a thicker line means more speeches. A tick means speakers on the other side accepted the point. A box with nothing to its right got no reply. A dashed box repeats a point shown elsewhere. Checks against the paper are in the full text below. Choose a box to read the point in full.</p>')
    out = []
    for r in roots:
        n = nodes[r]
        pro = "".join(card(k, None, 1) for k in n["kids"] if k["rel"] == "+"); con = "".join(card(k, None, 1) for k in n["kids"] if k["rel"] == "-")
        out.append(f'<section class="map" id="{slug(r)}"><div class="claim"><span class="lab">Contention</span><h2>{e(n["text"])}</h2>'
                   f'<p class="outcome"><strong>Outcome:</strong> {e(n["outcome"] or "")} {times(n["moments"])}</p></div>'
                   f'{diagram(r)}<h3 class="detail">The points in full</h3>'
                   f'<div class="cols"><div class="col"><h3 class="for"><span aria-hidden="true">+</span> Points made for</h3><ul class="top">{pro}</ul></div>'
                   f'<div class="col"><h3 class="against"><span aria-hidden="true">−</span> Points made against</h3><ul class="top">{con}</ul></div></div></section>')
    qs = "".join(f'<li>{e(q["text"])} {times(q["moments"])}</li>' for q in meta.get("questions", []))
    defined = len(nodes) - len(roots)
    page = PAGE
    for k, v in (PUBLIC if public else PRIVATE).items(): page = page.replace(k, v)
    return page.replace("__TITLE__", e(meta["title"])).replace("__MAPS__", "\n".join(out)).replace("__QUESTIONS__", qs).replace("__VIDEO__", e(V)) \
               .replace("__NCLAIMS__", str(defined)).replace("__NSPEECH__", str(len(sp))).replace("__DATE__", datetime.date.today().strftime("%-d %B %Y"))
PAGE = r"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
__ROBOTS__<title>Argument map: __TITLE____SUFFIX__</title>
<style>
:root { --bg:#faf8f4; --fg:#1f1d1a; --muted:#6b655c; --line:#e2dcd2; --accent:#5b2a86; --row:#ffffff; --chip:#ece6da; --for:#2f6f4f; --forbg:#eaf3ed; --against:#a23b2a; --againstbg:#f8ebe7; }
@media (prefers-color-scheme: dark) { :root { --bg:#17161a; --fg:#ece8e1; --muted:#a39c92; --line:#34313a; --accent:#c9a6ec; --row:#1f1e23; --chip:#2e2b34; --for:#7fc49d; --forbg:#1d2a23; --against:#ee9a88; --againstbg:#2e201d; } }
* { box-sizing:border-box; }
body { margin:0; background:var(--bg); color:var(--fg); font:16px/1.5 Georgia, 'Times New Roman', serif; }
.wrap { max-width:1180px; margin:0 auto; padding:24px 16px 60px; }
h1 { font-size:1.8rem; font-weight:normal; line-height:1.2; margin:0 0 8px; }
p { margin:0 0 8px; }
a { color:var(--accent); }
.draft, .key, .lab, .tag, .src, h3, .outcome, footer, .qs, .see { font-family:system-ui, sans-serif; }
.draft { background:var(--chip); border-left:4px solid var(--accent); padding:8px 12px; font-size:.9rem; margin:0 0 14px; border-radius:0 6px 6px 0; }
.back { font:.9rem system-ui, sans-serif; margin:0 0 10px; }
.lede { color:var(--muted); max-width:760px; }
.key { font-size:.86rem; color:var(--muted); display:flex; flex-wrap:wrap; gap:6px 18px; margin:12px 0 0; }
.key b { font-weight:600; }
.map { margin-top:34px; padding-top:18px; border-top:2px solid var(--accent); }
.claim { background:var(--row); border:2px solid var(--accent); border-radius:12px; padding:14px 18px; max-width:760px; margin:0 auto 18px; text-align:center; }
.lab { font-size:.75rem; text-transform:uppercase; letter-spacing:.08em; color:var(--muted); }
.claim h2 { font-size:1.35rem; font-weight:normal; line-height:1.3; margin:2px 0 8px; }
.outcome { font-size:.88rem; margin:0; }
.cols { display:grid; grid-template-columns:1fr 1fr; gap:22px; align-items:start; }
h3 { font-size:.95rem; margin:0 0 8px; padding-bottom:6px; border-bottom:2px solid; }
h3.for, .for > .box .tag, .for.ref .tag { color:var(--for); }
h3.against, .against > .box .tag, .against.ref .tag { color:var(--against); }
ul { list-style:none; margin:0; padding:0; }
.node { margin:0 0 10px; }
.box { background:var(--row); border:1px solid var(--line); border-left:5px solid; border-radius:8px; padding:9px 12px 8px; }
.for > .box { border-left-color:var(--for); }
.against > .box { border-left-color:var(--against); }
.top > .node > .box .tag { display:none; }
.tag { font-size:.74rem; font-weight:600; text-transform:uppercase; letter-spacing:.05em; }
.box h4 { font-size:1.02rem; line-height:1.3; margin:1px 0 4px; }
.box p { font-size:.95rem; margin:0 0 6px; }
.src { font-size:.78rem !important; color:var(--muted); display:flex; flex-wrap:wrap; gap:3px 6px; align-items:center; margin:0 !important; }
.src .n { margin-right:4px; }
a.t { white-space:nowrap; font:.76rem system-ui, sans-serif; background:var(--chip); color:var(--fg); text-decoration:none; border-radius:999px; padding:0 7px; font-variant-numeric:tabular-nums; }
a.t:hover, a.t:focus-visible { outline:2px solid var(--accent); }
.dscroll { overflow-x:auto; margin:0 0 6px; padding:4px 2px 10px; }
.diagram { position:relative; margin:0 auto; font:13px/1.25 system-ui, sans-serif; }
.diagram svg { position:absolute; left:0; top:0; }
.diagram path { fill:none; stroke-linecap:round; }
.diagram path.for { stroke:var(--for); }
.diagram path.against { stroke:var(--against); }
.d { position:absolute; display:flex; align-items:center; gap:7px; padding:4px 9px; border-radius:8px; border:1.5px solid; color:var(--fg); text-decoration:none; }
.d.for { background:var(--forbg); border-color:var(--for); }
.d.against { background:var(--againstbg); border-color:var(--against); }
.d.ref { border-style:dashed; background:var(--row); }
.d .s { font-weight:700; font-size:15px; }
.d .tt { flex:1; }
.d .c { font-weight:700; font-variant-numeric:tabular-nums; white-space:nowrap; }
.src.hs { margin-top:3px !important; }
.src.st { margin-top:3px !important; }
.norep { font-weight:600; }
.chk { margin-top:8px; padding-top:6px; border-top:1px dashed var(--line); font:.82rem/1.4 system-ui, sans-serif; }
.chk p { font-size:.74rem; text-transform:uppercase; letter-spacing:.05em; color:var(--muted); margin:0 0 3px; }
.chk li { display:flex; gap:6px; margin:0 0 4px; }
.chk .m { font-weight:700; width:1em; flex:none; }
.chk .matches .m { color:var(--for); } .chk .differs .m { color:var(--against); } .chk .partly .m { color:var(--muted); }
.ack { color:var(--for); font-weight:600; margin-left:8px; }
.d.for .s { color:var(--for); } .d.against .s { color:var(--against); }
.d.root { background:var(--row); border:2px solid var(--accent); font:15px/1.3 Georgia, serif; text-align:center; justify-content:center; }
a.d:hover, a.d:focus-visible { outline:2px solid var(--accent); outline-offset:1px; }
.vh { position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }
.dnote { font:.82rem system-ui, sans-serif; color:var(--muted); margin:0 0 22px; }
h3.detail { border:0; color:var(--muted); text-transform:uppercase; letter-spacing:.06em; font-size:.8rem; margin-bottom:10px; }
.kids { margin:8px 0 0 14px; padding-left:14px; border-left:2px solid var(--line); }
.kids > .for > .box { background:var(--forbg); }
.kids > .against > .box { background:var(--againstbg); }
.node.ref { font:.86rem system-ui, sans-serif; padding:5px 12px; border:1px dashed var(--line); border-radius:8px; }
.see { color:var(--muted); font-size:.8rem; }
.node:target > .box { outline:3px solid var(--accent); }
.qs { margin-top:34px; padding-top:14px; border-top:2px solid var(--accent); font-size:.92rem; max-width:860px; }
.qs h2 { font:normal 1.3rem Georgia, serif; margin:0 0 8px; }
.qs li { margin:0 0 8px; padding-left:14px; border-left:2px solid var(--line); }
footer { margin-top:36px; padding-top:12px; border-top:1px solid var(--line); font-size:.85rem; color:var(--muted); max-width:860px; }
footer li { margin:0 0 4px 18px; list-style:disc; }
@media (max-width:800px) { .cols { grid-template-columns:1fr; } .kids { margin-left:6px; padding-left:10px; } }
</style>
</head>
<body>
<div class="wrap">
__BANNER__
<h1>Argument map: __TITLE__</h1>
<p class="lede">General Synod met online for one item: whether to approve changes to the Code of Practice on managing safeguarding concerns and allegations (Item 500, GS 2473). This map sets out the points made for and against, and the replies to them. A motion to adjourn the debate was moved and lost before the vote.</p>
<p class="key"><span><b style="color:var(--for)">+ For</b>: a point made in support of the claim above it</span><span><b style="color:var(--against)">− Against</b>: a point made against the claim above it</span><span>Indented boxes reply to the box above them</span><span>Each time opens the video at that moment</span></p>
__MAPS__
<section class="qs">
<h2>Questions put in the debate</h2>
<p>These were asked of the mover or the chair and are not points for or against.</p>
<ul>__QUESTIONS__</ul>
</section>
<footer>
<p><strong>How to read this draft</strong></p>
<ul>
<li>It maps what was argued, not who was right. The order of boxes carries no weight.</li>
<li>Four measures are shown for each point, and none of them is a judgement of how strong it is. <strong>Speeches</strong>: how many speeches made the point. The chair chooses who is called, so this also reflects who got to speak. <strong>Houses</strong>: how those speeches divide between bishops, clergy and laity. <strong>Replies</strong>: whether anyone answered the point in the debate. A reply is not a refutation, and "no reply" does not mean the point was accepted. <strong>Accepted by the other side</strong>: a speaker arguing the other way granted the point, in whole or in part.</li>
<li>Each box is a summary in the archive's words of points made by one or more speakers. The grouping is a judgement. Nothing has been added that was not said.</li>
<li><strong>Checked against GS 2473</strong>: where a point rests on what the paper says, the page shows whether the paper bears it out, with a link to the page of the PDF. The check covers what the paper says, not whether the point is a good one. Points that do not rest on the paper have no check.</li>
<li>Speakers are not named. Follow a time link to hear the speech.</li>
<li>Source: the Church of England's <a href="__VIDEO__">video of the session</a>, through YouTube's automatic captions, which mishear some words. The official Report of Proceedings is not yet published.</li>
<li>__NCLAIMS__ claims drawn from __NSPEECH__ speeches. The map is kept as an Argdown text file, <code>data/arguments/2026-12-item-500.argdown</code>.</li>
</ul>
<p>Built __DATE__.</p>
</footer>
</div>
</body>
</html>
"""
if __name__ == "__main__":
    public = "--public" in sys.argv; args = [a for a in sys.argv[1:] if a != "--public"]
    src = args[0] if args else os.path.join(ROOT, "data", "arguments", "2026-12-item-500.argdown")
    meta, nodes, roots = load(src)
    dest = os.path.join(ROOT, "docs", f"argument-map-{meta['session']}.html")
    open(dest, "w", encoding="utf-8").write(render(meta, nodes, roots, public))
    print(dest, len(nodes), "claims")
