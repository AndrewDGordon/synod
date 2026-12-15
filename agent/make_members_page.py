#!/usr/bin/env python3
"""Write members.md: every member of the General Synod 2026-2031 in the order of the Church of
England's own list, with a link to each elected member's election statement where one exists.
Usage: python3 agent/make_members_page.py"""
import csv, datetime, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
SOURCE_PDF = "https://www.churchofengland.org/sites/default/files/2026-10/List-of-members-for-website-v2.pdf"
HOUSE_NAMES = {"Bishops": "House of Bishops", "Clergy": "House of Clergy", "Laity": "House of Laity", "Non-voting": "Non-voting members"}


def read(name):
    p = DATA / name
    return list(csv.DictReader(open(p, newline="", encoding="utf-8"))) if p.exists() else []


def esc(s):
    return s.replace("|", "\\|").strip()


def statement_cell(r):
    if not r: return ""
    url, src = r["statement_url"], r["source_page"]
    note = r["note"]
    if r["status"] == "downloaded":
        cell = f"[statement]({url})"
    elif r["status"] == "compiled":
        m = re.search(r"pages (\d+)-(\d+)", note)
        pages = f"pages {m.group(1)}-{m.group(2)} of " if m else ""
        cell = f"[{pages}compiled PDF]({url})"
    elif r["status"] == "answers":
        cell = f"[answers to electors' questions]({url})"
    elif r["status"] in ("url-only", "html-page"):
        cell = f"[statement]({url})"
    else:
        cell = ""
    if src and src != url:
        cell += f" · [source page]({src})" if cell else f"[source page]({src})"
    return cell


def note_cell(r):
    if not r: return ""
    note = r["note"]
    if r["status"] in ("downloaded", "compiled", "answers"):
        # keep only remarks a reader needs; drop verification chatter and page ranges
        if note.startswith("listed on contents page"): return "statement on an image-only page of the compiled file"
        return ""
    return esc(note) if note else "no statement found"


def main():
    members = read("members.csv")
    statements = {r["gs_number"]: r for r in read("statements.csv")}
    wiki = {r["gs_number"]: r for r in read("wikipedia.csv") if r["status"] in ("confirmed", "likely")}
    online = {}
    for r in read("online-presence.csv"):
        if r["kind"] in ("blog", "writing", "website", "newsletter", "podcast", "video"): online.setdefault(r["gs_number"], []).append(r)
    for r in read("x-accounts.csv"):
        if r["confidence"] == "confirmed" and r["status"] == "live": online.setdefault(r["gs_number"], []).append(dict(kind="X", url=r["url"], title="@" + r["handle"]))
    roles, groups, contact_for = {}, read("groups.csv"), {}
    for r in read("roles.csv"): roles.setdefault(r["gs_number"], []).append(r)
    for g in groups:
        if g["contact_gs"]: contact_for.setdefault(g["contact_gs"], []).append(g)
    by_gs = {m["gs_number"]: m for m in members}
    held = sum(1 for r in statements.values() if r["status"] in ("downloaded", "compiled", "answers"))
    today = datetime.date.today().isoformat()
    out = [
        "# Members of the General Synod 2026-2031: election statements and Wikipedia articles", "",
        f"The names, GS numbers, constituencies and houses follow the Church of England's [list of members]({SOURCE_PDF}) "
        f"(October 2026), in its order. The statement links point to the candidates' election addresses where a diocese or "
        f"the Church of England has published one. The documents themselves are not reproduced here; the links lead to the "
        f"publishers' own copies. Run `python3 download_statements.py` to fetch them all.", "",
        f"Of the {len(statements)} elected members, {held} have a statement linked below. The members without one "
        f"(uncontested seats, or seats held ex officio) carry a note saying why. Members who sit by office, appointment or "
        f"co-option were not elected and have no statements.", "",
        f"A member's name is a link to their English Wikipedia article where one exists ({len(wiki)} members), "
        f"found by `agent/find_wikipedia.py` and checked against the member's role.", "",
        f"The Online column links the blog, website, podcast or video that members point to in their own statements, and "
        f"the sites they write for or that Wikipedia records, and their X account where a source names it ({len(online)} members), "
        f"found by `agent/find_online.py`, `agent/find_online_elsewhere.py` and `agent/find_x.py` (`data/online-presence.csv`, "
        f"`data/x-accounts.csv`); a label without a link means the statement mentions one but gives no address.", "",
        f"The Note column also records offices a member holds (`data/roles.csv`) and the Synod groups they are the contact for; the groups are listed at the end.", "",
        f"Generated {today} by `agent/make_members_page.py` from `data/members.csv`, `data/statements.csv` and `data/wikipedia.csv`.", "",
    ]
    section = None
    for m in members:
        house = m["house"] if int(m["gs_number"]) >= 54 or m["house"] != "Non-voting" else "Bishops"
        if house != section:
            section = house
            out += ["", f"## {HOUSE_NAMES.get(house, house)}", "",
                    "| GS | Name | Constituency | House | Statement | Online | Note |", "|---:|---|---|---|---|---|---|"]
        r = statements.get(m["gs_number"])
        name = esc(" ".join(x for x in (m["title"], m["first_name"], m["last_name"]) if x))
        w = wiki.get(m["gs_number"])
        if w: name = f"[{name}]({w['url']})"
        web = ", ".join(f"[{'writes at ' + o['title'].split(' (')[0] if o['kind'] == 'writing' else o['kind']}]({o['url']})" if o["url"] else o["kind"] for o in online.get(m["gs_number"], []))
        extra = [f"{x['role']} ({x['how']}, {x['since']})" if x["kind"] == "office" else f"{x['role']} (elected by the {x['elected_by']}, {x['since']})" for x in roles.get(m["gs_number"], [])] + [f"contact for {g['short']}" for g in contact_for.get(m["gs_number"], [])]
        note = "; ".join(x for x in [note_cell(r)] + extra if x)
        out.append(f"| {m['gs_number']} | {name} | {esc(m['constituency'])} | {m['house']} | {statement_cell(r)} | {web} | {esc(note)} |")
    committees = {}
    for xs in roles.values():
        for x in xs:
            if x["kind"] == "committee": committees.setdefault(x["body"], []).append(x)
    out += ["", "## Officers and committees", "",
            "The officers, and the committee seats the Synod and its Houses filled by election in November and December 2026 "
            "(`data/roles.csv`). Each committee also has appointed and ex officio members, not listed here.", "",
            "| Position | Member | Elected by |", "|---|---|---|"]
    nm = lambda g: f"{by_gs[g]['title']} {by_gs[g]['first_name']} {by_gs[g]['last_name']} (GS {g})".strip()
    for xs in roles.values():
        for x in xs:
            if x["kind"] == "office": out.append(f"| {esc(x['role'])} | {esc(nm(x['gs_number']))} | {esc(x['how'])} |")
    for c in sorted(committees):
        for x in sorted(committees[c], key=lambda x: (x["elected_by"], int(x["gs_number"]))):
            out.append(f"| {esc(c)} | {esc(nm(x['gs_number']))} | {esc(x['elected_by'])} |")
    out += ["", "## Synod groups", "",
            "The groups that members form across the Synod, as the Synod Office described them to members in December 2026 ahead of a "
            "briefing in January (`data/groups.csv`); the list is not exhaustive. The groups' email addresses are not published here.", "",
            "| Group | About | Website | Contact |", "|---|---|---|---|"]
    for g in groups:
        c = by_gs.get(g["contact_gs"])
        contact = f"{c['title']} {c['first_name']} {c['last_name']} (GS {c['gs_number']})".strip() if c else ""
        site = f"[{re.sub(r'^https?://(www.)?', '', g['website']).split('/')[0]}]({g['website']})" if g["website"] else ""
        out.append(f"| {esc(g['group'])}{' (' + g['short'] + ')' if g['short'].lower() not in g['group'].lower() else ''} | {esc(g['description'])} | {site} | {esc(contact)} |")
    (ROOT / "members.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote members.md: {len(members)} members, {held} statements linked")


if __name__ == "__main__":
    main()
