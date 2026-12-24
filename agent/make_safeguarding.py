#!/usr/bin/env python3
"""Build docs/safeguarding.html from the CSV files in data/archive/.

Every fact on the page comes from those files, and every item names its
published sources. The script stops if a source is missing, if a vote does not
have all three Houses, or if a tag points at an unknown item or issue.
Votes are House totals only: no member is linked to a vote.
"""
import csv, html, sys
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "archive"
OUT = ROOT / "docs" / "safeguarding.html"
HOUSES = ["Bishops", "Clergy", "Laity"]


def h(s):
    return html.escape(str(s or ""), quote=True)


def rows(name):
    with open(DATA / name, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def nice(d):
    parts = d.split("-")
    if len(parts) == 2:
        return date(int(parts[0]), int(parts[1]), 1).strftime("%B %Y")
    x = date(*map(int, parts))
    return f"{x.day} {x.strftime('%B %Y')}"


def span(s):
    a, b = date.fromisoformat(s["start"]), date.fromisoformat(s["end"])
    return nice(s["end"]) if a == b else f"{a.day} to {nice(s['end'])}"


sessions = rows("sessions.csv")
docs = {d["doc"]: d for d in rows("documents.csv")}
items = rows("items.csv")
issues = {i["issue"]: i for i in rows("issues.csv")}
questions = rows("questions.csv")
summary = rows("summary.csv")
votes = defaultdict(dict)
for v in rows("votes.csv"):
    votes[v["item"]][v["house"]] = v
tags = defaultdict(list)
for t in rows("item-issues.csv"):
    tags[t["item"]].append(t["issue"])

# --- checks -----------------------------------------------------------------
errors = []
by_id = {i["item"]: i for i in items}
session_ids = {s["session"] for s in sessions}
if len(by_id) != len(items):
    errors.append("duplicate item id")
for i in items:
    if i["session"] not in session_ids:
        errors.append(f"{i['item']}: unknown session")
    if not i["sources"]:
        errors.append(f"{i['item']}: no source")
    for ref in filter(None, (i["papers"] + ";" + i["sources"]).split(";")):
        if ref.split("#")[0] not in docs:
            errors.append(f"{i['item']}: unknown document {ref}")
    if i["parent"] and i["parent"] not in by_id:
        errors.append(f"{i['item']}: unknown parent")
    if i["decided_by"].startswith("counted") and i["item"] not in votes:
        errors.append(f"{i['item']}: counted vote but no figures")
for k, v in votes.items():
    if k not in by_id or set(v) != set(HOUSES):
        errors.append(f"votes for {k}: unknown item or missing House")
    if any(r["source"] not in docs for r in v.values()):
        errors.append(f"votes for {k}: unknown source")
for k, ts in tags.items():
    if k not in by_id or any(t not in issues for t in ts):
        errors.append(f"tag on {k}: unknown item or issue")
for q in questions:
    if q["source"] not in docs or (q["issue"] != "other" and q["issue"] not in issues):
        errors.append(f"question {q['session']} {q['number']}: bad source or issue")
for m in summary:
    if m["item"] not in by_id or m["issue"] not in tags[m["item"]]:
        errors.append(f"summary {m['item']}: unknown item, or not labelled {m['issue']}")
    elif not (m["date"] or by_id[m["item"]]["date"]):
        errors.append(f"summary {m['item']}: no date")
if errors:
    sys.exit("\n".join(errors))

# --- pieces -----------------------------------------------------------------
KIND = {"business done": "Business Done", "voting report": "Voting report",
        "proceedings": "Report of Proceedings", "order paper": "Order Paper",
        "notice paper": "Notice paper", "agenda": "Agenda", "questions": "Questions Notice Paper"}


def link(ref):
    doc, _, page = ref.partition("#")
    d = docs[doc]
    text = d["title"] if d["kind"] == "paper" else KIND[d["kind"]]
    url = d["url"] + (f"#page={page}" if page else "")
    return f'<a href="{h(url)}" title="{h(d["title"])}">{h(text)}{f", PDF p. {h(page)}" if page else ""}</a>'


def moment(url, m):
    """'1:59:46 vote' becomes a link that starts the video there."""
    t, _, label = m.partition(" ")
    hh, mm, ss = map(int, t.split(":"))
    return f'<a href="{h(url)}&amp;t={hh * 3600 + mm * 60 + ss}s">{h(label)} ({h(t)})</a>'


def refs(i):
    seen, out = set(), []
    for ref in filter(None, (i["papers"] + ";" + i["sources"]).split(";")):
        if ref not in seen and docs[ref.split("#")[0]]["kind"] != "video":
            seen.add(ref)
            out.append(link(ref))
    if i["video_time"]:
        out.append("Video: " + ", ".join(moment(i["video_url"], m) for m in i["video_time"].split(";")))
    elif i["video_url"]:
        out.append(f'<a href="{h(i["video_url"])}">Video of the sitting</a>')
    return '<p class="src">' + " · ".join(out) + "</p>"


def vote_table(k):
    v = votes[k]
    n = lambda r, c: int(r[c])
    body = "".join(f'<tr><th scope="row">{x}</th>' + "".join(f"<td>{v[x][c]}</td>" for c in ("for", "against", "abstain")) + "</tr>" for x in HOUSES)
    tot = [sum(n(v[x], c) for x in HOUSES) for c in ("for", "against", "abstain")]
    return ('<table class="vote"><thead><tr><th scope="col">House</th><th scope="col">For</th><th scope="col">Against</th>'
            f'<th scope="col">Abstained</th></tr></thead><tbody>{body}<tr class="tot"><th scope="row">Total</th>'
            + "".join(f"<td>{t}</td>" for t in tot) + "</tr></tbody></table>")


def chips(k):
    return "".join(f'<span class="chip">{h(issues[t]["name"])}</span>' for t in tags[k])


def outcome(i):
    if not i["result"]:
        return ""
    how = f' <span class="how">{h(i["decided_by"])}</span>' if i["decided_by"] != "no vote" else ""
    return f'<p class="res"><b>{h(i["result"][0].upper() + i["result"][1:])}</b>{how}</p>'


def attrs(i):
    ts = set(tags[i["item"]])
    if i["kind"] == "questions":
        ts |= {q["issue"] for q in questions if q["session"] == i["session"]} - {"other"}
    return f'data-i="{h(" ".join(sorted(ts)))}" data-scope="{h(i["scope"])}"'


def anchor(k):
    return "i-" + k.replace("/", "-")


def card(i):
    if i["kind"] == "milestone":
        return (f'<article class="mile" id="{anchor(i["item"])}" {attrs(i)}><p><b>{nice(i["date"])}</b> {h(i["title"])}.</p>{refs(i)}</article>')
    where = [nice(i["date"])] if i["date"] else ["Circulated with the papers"]
    if i["item_no"]:
        where.append(("Items " if " and " in i["item_no"] else "Item ") + i["item_no"])
    if i["scope"] == "related":
        where.append("Related business")
    kids = [a for a in items if a["parent"] == i["item"]]
    procedural = bool(kids) and all(a["kind"] == "procedural" for a in kids)
    out = [f'<article class="item" id="{anchor(i["item"])}" {attrs(i)}>',
           f'<p class="when">{h(" · ".join(where))}</p><h3>{h(i["title"])}</h3>']
    if i["moved_by"]:
        out.append(f'<p class="mover">Moved by: {h(i["moved_by"])}</p>')
    if i["summary"]:
        out.append(f'<p>{h(i["summary"])}</p>')
    if i["kind"] == "questions":
        qs = [q for q in questions if q["session"] == i["session"]]
        lis = "".join(
            f'<li data-q="{h(q["issue"])}"><a href="{h(docs[q["source"]]["url"])}#page={h(q["pdf_page"])}">Q{h(q["number"])}</a> {h(q["title"])} <span class="how">{h(q["answered_by"])}</span></li>'
            for q in qs)
        out.append(f'<details><summary>Questions on safeguarding<span class="ql"></span> (<span class="qn">{len(qs)}</span>)</summary><ul class="qs">{lis}</ul></details>')
    elif i["kind"] in ("motion", "deemed"):
        out.append(outcome(i))
        if i["item"] in votes:
            out.append(vote_table(i["item"]))
    if kids:
        sub = "".join(
            f'<li id="{anchor(a["item"])}"><p>{f'<b>{h(a["item_no"])}</b> ' if a["item_no"] else ""}{h(a["title"])}. <span class="how">{h(a["moved_by"])}</span></p>{outcome(a)}'
            + (vote_table(a["item"]) if a["item"] in votes else "") + (f'<p class="note"><b>Check the source:</b> {h(a["note"])}</p>' if a["note"] else "") + refs(a) + "</li>" for a in kids)
        word = "procedural motion" if procedural else "amendment"
        out.append(f'<details><summary>{len(kids)} {word}{"s" if len(kids) > 1 else ""}</summary><ul class="am">{sub}</ul></details>')
    if i["note"]:
        out.append(f'<p class="note"><b>Check the source:</b> {h(i["note"])}</p>')
    out.append(refs(i))
    if tags[i["item"]]:
        out.append(f'<p class="chips">{chips(i["item"])}</p>')
    out.append("</article>")
    return "".join(out)


# --- visual timeline ---------------------------------------------------------
# One lane per issue on a true time scale. On a narrow screen the same list is
# laid out down the page instead (see the CSS), so nothing scrolls sideways.
T0, T1 = date(2025, 1, 20), date(2027, 1, 20)
MARK = {"motion": "decided", "deemed": "decided", "presentation": "shown", "paper": "shown", "milestone": "outside"}


def when(d):
    p = [int(x) for x in d.split("-")]
    return date(p[0], p[1], p[2] if len(p) > 2 else 12)


def x(d):
    return round(100 * (when(d) - T0).days / (T1 - T0).days, 2)


def tip(m, i):
    """The box shown when someone points at, or tabs to, an entry."""
    head = nice(i["date"]) if i["date"] else "Circulated with the papers, " + nice(m["date"])
    if i["item_no"]:
        head += f' · Item {i["item_no"]}'
    out = [f'<p class="when">{h(head)}</p><p><b>{h(i["title"])}</b></p>']
    if m["more"]:
        out.append(f'<p>{h(m["more"])}</p>')
    if i["summary"]:
        out.append(f'<p>{h(i["summary"])}</p>')
    if i["kind"] in ("motion", "deemed"):
        out.append(outcome(i))
    if i["item"] in votes:
        out.append(vote_table(i["item"]))
    return "".join(out)


def moment_li(m):
    i = by_id[m["item"]]
    d = m["date"] or i["date"]
    late = " late" if x(d) > 85 else ""
    return (f'<li class="{m["place"]}{late}" style="--x:{x(d)}%"><a href="#{anchor(i["item"])}" aria-describedby="t-{anchor(i["item"])}">'
            f'<i class="dot {MARK[i["kind"]]}" aria-hidden="true"></i><span class="lab"><time>{when(d).strftime("%b %Y")}</time> {h(m["label"])}</span></a>'
            f'<div class="tip" id="t-{anchor(i["item"])}" hidden>{tip(m, i)}</div></li>')


lanes = ""
for k in dict.fromkeys(m["issue"] for m in summary):
    ms = sorted((m for m in summary if m["issue"] == k), key=lambda m: when(m["date"] or by_id[m["item"]]["date"]))
    rel = ' <span class="how">related</span>' if all(by_id[m["item"]]["scope"] == "related" for m in ms) else ""
    lanes += f'<div class="lane"><h3>{h(issues[k]["name"])}{rel}</h3><ol>{"".join(map(moment_li, ms))}</ol></div>'
grid = "".join(f'<span style="--x:{x(s["start"])}%">{when(s["start"]).strftime("%b" if s["session"] in ("2026-11", "2026-12") else "%b %Y")}</span>' for s in sessions)
glance = f"""<section id="glance"><h2>At a glance</h2>
<p class="key"><span><i class="dot decided"></i> Decided by Synod</span><span><i class="dot shown"></i> Presentation or paper</span><span><i class="dot outside"></i> Outside Synod</span></p>
<div class="chart"><div class="axis" aria-hidden="true">{grid}</div>{lanes}</div>
<p class="when">Main steps only. <span class="mouse">Point at one for a summary. </span>Select one for full details and sources.</p></section>"""

blocks, nav = [], []
for s in sessions:
    mine = [i for i in items if i["session"] == s["session"] and not i["parent"]]
    dated = sorted((i for i in mine if i["date"] and i["kind"] != "milestone"), key=lambda i: i["date"])
    loose = [i for i in mine if not i["date"]]
    miles = sorted((i for i in mine if i["kind"] == "milestone"), key=lambda i: i["date"])
    nav.append(f'<a href="#s-{s["session"]}">{h(s["name"].split(" (")[0])}</a>')
    blocks.append(f'<section id="s-{s["session"]}"><h2>{h(s["name"])}</h2><p class="when">{span(s)} · Synod of {h(s["term"].replace("-", " to "))} · <a href="{h(s["url"])}">Church of England papers</a></p>'
                  + "".join(card(i) for i in dated + loose)
                  + (f'<h3 class="after">After the session</h3>' + "".join(card(i) for i in miles) if miles else "") + "</section>")

counted = "".join(
    f'<tr><td>{nice(by_id[k]["date"])}</td><td><a href="#{anchor(k)}">{h(by_id[k]["item_no"])}</a> {h(by_id[k]["title"])}</td>'
    + "".join(f'<td class="n">{v[x]["for"]}–{v[x]["against"]}–{v[x]["abstain"]}</td>' for x in HOUSES)
    + f'<td>{h(by_id[k]["result"])}</td></tr>'
    for k, v in sorted(votes.items(), key=lambda kv: (by_id[kv[0]]["date"], list(votes).index(kv[0]))))
opts = "".join(f'<option value="{h(k)}">{h(v["name"])}</option>' for k, v in issues.items())

page = f"""<!doctype html>
<html lang="en-GB">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Safeguarding at General Synod, February 2025 to December 2026</title>
<style>
:root {{ --bg:#faf8f4; --fg:#1f1d1a; --muted:#6b655c; --line:#e2dcd2; --accent:#5b2a86; --accent2:#8a1538; --row:#ffffff; --row2:#f4f0e8; --chip:#ece6da; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#17161a; --fg:#ece8e1; --muted:#a39c92; --line:#34313a; --accent:#c9a6ec; --accent2:#f0a3b6; --row:#1f1e23; --row2:#25232a; --chip:#2e2b34; }} }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:var(--bg); color:var(--fg); font:16px/1.5 Georgia, 'Times New Roman', serif; }}
.wrap {{ max-width:860px; margin:0 auto; padding:24px 16px 60px; }}
h1 {{ font-size:1.8rem; font-weight:normal; line-height:1.2; margin:0 0 12px; }}
h1 small {{ display:block; font-size:1rem; color:var(--muted); margin-top:6px; }}
h2 {{ font-weight:normal; font-size:1.45rem; margin:44px 0 0; padding-top:14px; border-top:2px solid var(--accent); }}
h3 {{ font-size:1.1rem; line-height:1.3; margin:2px 0 6px; }}
h3.after {{ font-size:1rem; font-weight:normal; color:var(--muted); margin:22px 0 6px; }}
p {{ margin:0 0 8px; }}
a {{ color:var(--accent); }}
.when, .mover, .src, .how, .chips, nav, .bar, table, summary, .res, .note {{ font-family:system-ui, sans-serif; }}
.when, .mover, .src, .how {{ color:var(--muted); font-size:.85rem; }}
.how {{ font-weight:normal; }}
.key, .lane h3, .lab, .axis {{ font-family:system-ui, sans-serif; }}
.key {{ display:flex; flex-wrap:wrap; gap:4px 18px; font-size:.85rem; color:var(--muted); margin:6px 0 14px; }}
.dot {{ display:inline-block; width:12px; height:12px; border-radius:50%; border:2px solid var(--accent); background:var(--bg); }}
.dot.decided {{ background:var(--accent); }}
.dot.outside {{ border-radius:1px; border-color:var(--muted); background:var(--muted); width:10px; height:10px; transform:rotate(45deg); }}
.key .dot {{ margin-right:4px; vertical-align:-1px; }}
.lane h3 {{ font-size:.9rem; margin:0; }}
.lane ol {{ list-style:none; margin:0; padding:0; }}
.lane a {{ color:var(--fg); text-decoration:none; }}
.lane a:hover .lab, .lane a:focus-visible .lab {{ text-decoration:underline; }}
.lab {{ font-size:.8rem; line-height:1.3; }}
.lab time {{ color:var(--muted); }}
@media (min-width:861px) {{
  .chart {{ position:relative; padding-top:26px; }}
  .axis span {{ position:absolute; top:0; bottom:0; left:var(--x); border-left:1px solid var(--line); }}
  .axis span {{ font-size:.78rem; color:var(--muted); padding-left:4px; line-height:1.2; white-space:nowrap; }}
  .lane {{ position:relative; height:106px; border-top:1px solid var(--line); padding-top:6px; }}
  .lane h3 {{ position:relative; display:inline-block; background:var(--bg); padding-right:8px; }}
  .lane ol::before {{ content:""; position:absolute; left:0; right:0; top:39px; border-top:2px solid var(--line); }}
  .lane .dot {{ position:absolute; left:var(--x); top:34px; margin-left:-6px; }}
  .lane .dot.outside {{ top:35px; margin-left:-5px; }}
  .lab {{ position:absolute; left:calc(var(--x) - 6px); top:50px; width:138px; background:var(--bg); }}
  .late .lab {{ left:auto; right:calc(100% - var(--x) - 6px); text-align:right; }}
  .above .lab {{ top:auto; bottom:75px; width:auto; white-space:nowrap; }}
  .lab time {{ position:absolute; width:1px; height:1px; overflow:hidden; clip-path:inset(50%); }}
}}
@media (max-width:860px) {{
  .axis {{ display:none; }}
  .lane {{ margin:0 0 18px; }}
  .lane ol {{ border-left:2px solid var(--line); margin:8px 0 0 6px; }}
  .lane li {{ position:relative; padding:0 0 10px 18px; }}
  .lane li:last-child {{ padding-bottom:0; }}
  .lane li .dot {{ position:absolute; left:-7px; top:4px; }}
  .lane li .dot.outside {{ left:-6px; }}
  .lab {{ font-size:.92rem; }}
  .lab time {{ display:inline-block; min-width:4.8em; }}
}}
#tip {{ position:absolute; z-index:5; width:360px; max-width:calc(100vw - 24px); background:var(--row); border:1px solid var(--accent); border-radius:10px; padding:12px 14px; box-shadow:0 6px 24px rgba(0,0,0,.22); font-size:.92rem; line-height:1.45; }}
@media (hover:none) {{ .mouse {{ display:none; }} }}
#tip[hidden] {{ display:none; }}
#tip > :last-child {{ margin-bottom:0; }}
.lane a:focus-visible .lab {{ outline:2px solid var(--accent); outline-offset:2px; }}
nav {{ display:flex; flex-wrap:wrap; gap:6px 16px; font-size:.9rem; margin:16px 0; }}
.bar {{ display:flex; flex-wrap:wrap; gap:10px 18px; align-items:center; font-size:.9rem; padding:10px 0; border-block:1px solid var(--line); }}
.bar[hidden] {{ display:none; }}
select {{ font:inherit; padding:6px 8px; max-width:100%; color:var(--fg); background:var(--row); border:1px solid var(--line); border-radius:6px; }}
.item {{ background:var(--row); border:1px solid var(--line); border-radius:12px; padding:14px 16px; margin:14px 0; }}
.mile {{ padding:2px 0 2px 14px; border-left:2px solid var(--line); margin:8px 0; }}
.item:target, li:target {{ outline:2px solid var(--accent); }}
[data-i][hidden], [data-q][hidden] {{ display:none; }}
.res {{ margin:8px 0; }}
.note {{ font-size:.88rem; background:var(--row2); border-radius:8px; padding:8px 10px; margin:10px 0; }}
.src {{ margin:8px 0 0; }}
.chips {{ margin:8px 0 0; }}
.chip {{ display:inline-block; background:var(--chip); border-radius:999px; padding:1px 10px; font-size:.78rem; margin-right:6px; }}
details {{ margin:10px 0; }}
summary {{ cursor:pointer; color:var(--accent); font-size:.92rem; }}
.qs, .am {{ padding-left:18px; margin:8px 0; }}
.qs li {{ margin:4px 0; font-size:.95rem; }}
.am li {{ margin:14px 0; }}
.scroll {{ overflow-x:auto; }}
table {{ border-collapse:collapse; font-size:.88rem; font-variant-numeric:tabular-nums; }}
th, td {{ padding:4px 12px 4px 0; text-align:left; vertical-align:top; border-bottom:1px solid var(--line); }}
.vote td, .vote thead th:not(:first-child) {{ text-align:right; padding:4px 0 4px 22px; }}
.vote th {{ font-weight:normal; }}
.vote thead th {{ color:var(--muted); }}
.vote .tot > * {{ font-weight:600; border-bottom:0; }}
.n {{ white-space:nowrap; }}
.all {{ width:100%; min-width:680px; }}
</style>
</head>
<body><div class="wrap">
<h1>Safeguarding at General Synod<small>What Synod debated and decided, February 2025 to December 2026</small></h1>
<p>In February 2025 Synod chose a more independent safeguarding structure, but not the fullest version put to it, and approved a new Code of Practice on allegations. It approved a redress scheme for survivors that July. In December 2026 a newly elected Synod met online to amend the allegations Code, and the House of Laity approved the change by one vote, 69 to 68.</p>
<p>This page lists the business in order, with links to the Church of England’s own documents.</p>
{glance}
<nav aria-label="Sessions">{"".join(nav)}<a href="#votes">All counted votes</a><a href="#about">About this page</a></nav>
<div class="bar" id="bar" hidden><label>Issue <select id="f"><option value="">All issues</option>{opts}</select></label>
<label><input type="checkbox" id="rel" checked> Include related business</label><span id="c" role="status"></span></div>
{"".join(blocks)}
<section id="votes"><h2>All counted votes</h2>
<p class="when">For, against, abstained, in each House</p>
<div class="scroll"><table class="all"><thead><tr><th scope="col">Date</th><th scope="col">Item</th><th scope="col">Bishops</th><th scope="col">Clergy</th><th scope="col">Laity</th><th scope="col">Result</th></tr></thead><tbody>{counted}</tbody></table></div></section>
<section id="about"><h2>About this page</h2>
<p><b>Votes.</b> Only House totals are shown. A vote records what was decided, not why anyone voted as they did. A show of hands leaves no figures.</p>
<p><b>Related business.</b> The Clergy Conduct Measure and its Rules cover all complaints about clergy conduct, not only safeguarding, so they are marked as related.</p>
<p><b>Questions.</b> The lists were chosen by reading question titles, and the text where a title was unclear, so some may be missing. Titles are those in the Questions Notice Papers. Titles in square brackets are ours, used where the original names a person whose case is being asked about.</p>
<p><b>Gaps.</b> No Report of Proceedings was available for November or December 2026 when this was made. Videos are linked only for those two sessions. Their start times come from YouTube’s automatic captions and may be a few seconds out.</p>
<p><b>Page numbers</b> are those of the PDF file, not the printed page.</p>
</section>
</div>
<script>
(function () {{
  var f = document.getElementById('f'), rel = document.getElementById('rel'), c = document.getElementById('c');
  var all = [].slice.call(document.querySelectorAll('[data-i]'));
  document.getElementById('bar').hidden = false;
  function run() {{
    var n = 0;
    all.forEach(function (e) {{
      var ok = (!f.value || e.dataset.i.split(' ').indexOf(f.value) > -1) && (rel.checked || e.dataset.scope !== 'related');
      e.hidden = !ok; if (ok) n++;
    }});
    document.querySelectorAll('.qs').forEach(function (u) {{
      var k = 0;
      [].forEach.call(u.children, function (l) {{ l.hidden = !!f.value && l.dataset.q !== f.value; if (!l.hidden) k++; }});
      var d = u.closest('details'); d.querySelector('.qn').textContent = k;
      d.querySelector('.ql').textContent = f.value ? ': ' + f.options[f.selectedIndex].text : '';
    }});
    document.querySelectorAll('section[id^="s-"]').forEach(function (s) {{
      s.hidden = !s.querySelector('[data-i]:not([hidden])');
      var a = s.querySelector('.after'); if (a) a.hidden = !s.querySelector('.mile:not([hidden])');
    }});
    c.textContent = n + ' of ' + all.length + ' entries';
  }}
  f.onchange = rel.onchange = run; run();
  // Summary box on the visual timeline. Touch screens skip it: a tap goes to the details.
  var box = document.createElement('div'), timer, now;
  box.id = 'tip'; box.hidden = true; document.body.appendChild(box);
  function close() {{ clearTimeout(timer); box.hidden = true; now = null; }}
  function later() {{ clearTimeout(timer); timer = setTimeout(close, 200); }}
  function open(a) {{
    clearTimeout(timer); if (now === a) return;
    now = a; box.innerHTML = a.nextElementSibling.innerHTML; box.hidden = false;
    var l = a.querySelector('.lab').getBoundingClientRect(), d = a.querySelector('.dot').getBoundingClientRect();
    var top = Math.min(l.top, d.top), bottom = Math.max(l.bottom, d.bottom), w = box.offsetWidth, t = box.offsetHeight;
    var y = bottom + 6 + t > innerHeight && top - 6 - t > 0 ? top - 6 - t : bottom + 6;
    box.style.left = scrollX + Math.max(12, Math.min(l.left, document.documentElement.clientWidth - w - 12)) + 'px';
    box.style.top = scrollY + y + 'px';
  }}
  document.querySelectorAll('.lane a').forEach(function (a) {{
    a.addEventListener('pointerover', function (e) {{ if (e.pointerType !== 'touch') open(a); }});
    a.addEventListener('pointerout', later);
    a.addEventListener('focus', function () {{ if (a.matches(':focus-visible')) open(a); }});
    a.addEventListener('blur', later);
    a.addEventListener('click', close);
  }});
  box.addEventListener('pointerover', function () {{ clearTimeout(timer); }});
  box.addEventListener('pointerout', later);
  document.addEventListener('keydown', function (e) {{ if (e.key === 'Escape') close(); }});
  function show() {{ var t = location.hash && document.getElementById(location.hash.slice(1)); if (!t) return; if (t.closest('[hidden]')) {{ f.value = ''; rel.checked = true; run(); }} var d = t.closest('details'); if (d) d.open = true; t.scrollIntoView(); }}
  window.addEventListener('hashchange', show); show();
}})();
</script>
</body></html>
"""
OUT.write_text(page, encoding="utf-8")
print(f"{OUT.relative_to(ROOT)}: {len(items)} items, {len(votes)} counted votes, {len(questions)} questions, {len(docs)} documents")
