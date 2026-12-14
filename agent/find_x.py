#!/usr/bin/env python3
"""Find members' X (Twitter) accounts in sources that can be read without an X login.
Usage: python3 agent/find_x.py [--skip-sites] [--skip-dioceses]
Writes data/x-accounts.csv, one row per member and handle, from:
  statement  an x.com or twitter.com address, or an @handle, in the member's own election statement
  site       an X link on the home page of the member's own blog or website (data/online-presence.csv)
  diocese    an X link on a diocesan General Synod page (data/sources.csv) whose surrounding text names the member;
             the hosts that refuse scripts make this slow, so its rows are kept in data/x-accounts-dioceses.csv and
             --skip-dioceses reuses them
  wikidata   the X username recorded on the member's Wikidata item (already in data/online-presence.csv)
  websearch  data/x-accounts-websearch.csv, the handles a web search found with a page that names the member beside
             the handle (gs_number,name,handle,confidence,evidence_url,evidence_note), kept at the confidence given
  manual     data/x-accounts-manual.csv: gs_number,handle,action,note (add or drop)
Status: each handle is asked of X's public oEmbed endpoint (the embed-a-profile service, no login), which answers
for a live account and 404s for one that was closed, renamed or never existed; closed accounts stay in the file
with status 'closed' and leave the pages. --no-audit keeps the previous statuses.
Confidence: 'confirmed' when the member themself gives the handle (statement, own site, Wikidata, manual) and the
handle or the surrounding text carries their name; 'likely' for a diocesan page naming them beside the link, or a
member's own source whose handle does not carry their name (it may be their parish's account); the rows marked
'check' are the handles in a statement that look like a church's or organisation's. Share and intent links are
skipped. Nothing is read from X itself; the browser pass confirms the candidates against the profile."""
import csv, datetime, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, ROOT, fetch, fold, log, read_csv, write_csv
from find_online import EMAIL, PHONE, host_of

OUT = DATA / "x-accounts.csv"
MANUAL = DATA / "x-accounts-manual.csv"
WEBSEARCH = DATA / "x-accounts-websearch.csv"
DIOCESES = DATA / "x-accounts-dioceses.csv"  # the diocesan pages' rows, kept so a rerun can skip that slow scan
TEXT = ROOT / "statements" / "text"
FIELDS = ["gs_number", "name", "constituency", "handle", "url", "source", "evidence", "confidence", "status", "checked"]
OEMBED = "https://publish.twitter.com/oembed?url=https://twitter.com/{}"  # X's public oEmbed endpoint: 200 for a live account, 404 for none
TODAY = datetime.date.today().isoformat()
X_URL = re.compile(r"https?://(?:www\.|mobile\.)?(?:x\.com|twitter\.com)/(?:#!/)?@?([A-Za-z0-9_]{1,15})(?![A-Za-z0-9_])", re.I)
AT = re.compile(r"(?<![\w.\-/])@([A-Za-z0-9_]{2,15})\b(?!\.[a-z]{2,})")
NOT_HANDLES = {"intent", "share", "home", "i", "search", "hashtag", "login", "signup", "settings", "explore", "messages", "notifications",
               "privacy", "tos", "about", "download", "en", "compose", "account"}
MAIL_TAIL = re.compile(r"^(gmail|ymail|outlook|hotmail|icloud|btinternet|yahoo|proton|protonmail|me|live|aol|googlemail|manx)$", re.I)
WORDS_X = re.compile(r"\b(twitter|tweet|x\.com|on x\b|follow me|@)", re.I)


def member_name(m):
    return " ".join(x for x in (m["first_name"], m["last_name"]) if x)


def name_in(m, text):
    """Does the text (a handle or a snippet) carry the member's surname, or a first name with the surname's initial?"""
    t = fold(text).replace("_", " ").replace("-", " ")
    sur = fold(m["last_name"]).replace(" ", "").replace("-", "")
    flat = re.sub(r"[^a-z0-9]", "", t)
    if sur and sur in flat: return True
    first = fold(m["first_name"]).split()[0] if m["first_name"].strip() else ""
    return bool(first and len(first) > 3 and first in flat and sur[:1] and re.search(rf"{first}{sur[0]}", flat))


def snippet(text, i, j, w=70):
    """The text around a match, without the emails, phone numbers and control characters statements carry."""
    s = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", " ", text[max(0, i - 3 * w):j + 3 * w])  # a wide window, so a number is scrubbed whole
    s = PHONE.sub("[phone]", EMAIL.sub("[email]", s))
    k = s.find(text[i:j]); k = k if k >= 0 else len(s) // 2
    return re.sub(r"\s+", " ", s[max(0, k - w):k + (j - i) + w]).strip()


def garbled(text):
    """A statement whose text came out of its PDF as symbol soup (a font without a text mapping)."""
    letters = sum(ch.isalpha() and ch.isascii() for ch in text)
    return letters < 0.5 * max(1, len(re.sub(r"\s", "", text)))


def from_statements(members):
    rows = []
    for p in sorted(TEXT.glob("*.txt")):
        m = members.get(p.stem)
        if not m: continue
        text = p.read_text(encoding="utf-8", errors="replace")
        if garbled(text): continue
        seen = set()
        for mt in X_URL.finditer(text):
            h = mt.group(1)
            if h.lower() in NOT_HANDLES or h.lower() in seen: continue
            seen.add(h.lower())
            rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=h, url=f"https://x.com/{h}",
                             source="statement", evidence=snippet(text, mt.start(), mt.end()),
                             confidence="confirmed" if name_in(m, h) else "likely", checked=TODAY))
        for mt in AT.finditer(text):
            h = mt.group(1)
            if h.lower() in seen or MAIL_TAIL.match(h) or h.isdigit(): continue
            around = text[max(0, mt.start() - 120):mt.end() + 60]
            if "@" + h + "." in around or re.search(rf"\w@{re.escape(h)}", text): continue  # an email address
            if re.fullmatch(r"[A-Z0-9]{2,8}", h) and not name_in(m, h): continue  # a postcode or a code
            seen.add(h.lower())
            # the member's own statement giving a handle beside "Twitter" or "X" is their word for it
            given = name_in(m, h) or WORDS_X.search(around.replace("@" + h, ""))
            rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=h, url=f"https://x.com/{h}",
                             source="statement", evidence=snippet(text, mt.start(), mt.end()),
                             confidence="confirmed" if given else "check", checked=TODAY))
    return rows


def x_links(body, base=""):
    """(handle, surrounding text) for every X profile link in a page."""
    out = []
    for mt in re.finditer(r'<a[^>]+href="(https?://(?:www\.|mobile\.)?(?:x\.com|twitter\.com)/[^"]*)"[^>]*>(.*?)</a>', body, re.I | re.S):
        u = mt.group(1)
        if re.search(r"/(intent|share|hashtag|search|i/|home)\b", u) or "?text=" in u or "url=" in u: continue
        h = X_URL.match(u)
        if not h or h.group(1).lower() in NOT_HANDLES: continue
        i = body.rfind("<", 0, max(0, mt.start() - 400))
        ctx = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body[max(0, mt.start() - 600):mt.end() + 300]))
        out.append((h.group(1), ctx))
    return out


def from_sites(members, online):
    rows = []
    for r in online:
        if r["kind"] not in ("blog", "website") or not r["url"]: continue
        m = members.get(r["gs_number"])
        if not m: continue
        st, ct, body = fetch(r["url"], timeout=25)
        if st != 200 or not body or "html" not in (ct or ""): continue
        for h, ctx in {h: c for h, c in x_links(body)}.items():
            rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=h, url=f"https://x.com/{h}",
                             source="site", evidence=f"X link on {host_of(r['url'])} ({r['kind']} given in the statement)",
                             confidence="confirmed" if name_in(m, h) else "likely", checked=TODAY))
    return rows


def from_dioceses(members):
    """X links on the diocesan Synod pages whose nearby text names a member."""
    rows = []
    sources = [s for s in read_csv(DATA / "sources.csv") if int(s["score"]) >= 12 and int(s["surnames_matched"]) >= 2]
    manual = DATA / "sources-manual.csv"
    if manual.exists(): sources += read_csv(manual)
    by_dio = {}
    for m in members.values():
        by_dio.setdefault(m["constituency"], []).append(m)
    seen_pages = set()
    for s in sources:
        if s["url"] in seen_pages: continue
        seen_pages.add(s["url"])
        ms = by_dio.get(s["diocese"], [])
        if not ms: continue
        st, ct, body = fetch(s["url"], timeout=25)
        if st != 200 or not body: log(f"    {st} {s['url']}"); continue
        for h, ctx in x_links(body):
            named = [m for m in ms if re.search(rf"\b{re.escape(fold(m['last_name']))}\b", fold(ctx))]
            if len(named) != 1: continue
            m = named[0]
            rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=h, url=f"https://x.com/{h}",
                             source="diocese", evidence=f"X link beside the member's name on {s['url']}",
                             confidence="confirmed" if name_in(m, h) else "likely", checked=TODAY))
    return rows


def from_wikidata(members, online):
    rows = []
    for r in online:
        mt = X_URL.match(r["url"]) if r["kind"] == "social" else None
        m = members.get(r["gs_number"])
        if mt and m:
            rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=mt.group(1), url=f"https://x.com/{mt.group(1)}",
                             source="wikidata", evidence=r["evidence"], confidence="confirmed", checked=r["checked"] or TODAY))
    return rows


def main():
    members = {m["gs_number"]: m for m in read_csv(DATA / "members.csv")}
    online = read_csv(DATA / "online-presence.csv")
    rows = from_statements(members)
    log(f"  statements: {len(rows)} handles")
    rows += from_wikidata(members, online)
    if "--skip-sites" not in sys.argv:
        n = len(rows); rows += from_sites(members, online); log(f"  own sites: {len(rows) - n} handles")
    if "--skip-dioceses" not in sys.argv:
        dio = from_dioceses(members); log(f"  diocesan pages: {len(dio)} handles")
        write_csv(DIOCESES, dio, FIELDS)
    else:
        dio = read_csv(DIOCESES) if DIOCESES.exists() else []
    rows += dio
    if WEBSEARCH.exists():
        for r in read_csv(WEBSEARCH):
            m = members.get(r["gs_number"])
            h = r["handle"].strip().lstrip("@")
            if not m or not h or h.lower() == "none" or r["confidence"] not in ("confirmed", "likely"): continue
            rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=h, url=f"https://x.com/{h}",
                             source="websearch", evidence=f"{r['evidence_note']} ({r['evidence_url']})".strip(), confidence=r["confidence"], checked=TODAY))
    if MANUAL.exists():
        for r in read_csv(MANUAL):
            m = members.get(r["gs_number"])
            if not m: continue
            if r["action"] == "drop":
                rows = [x for x in rows if not (x["gs_number"] == r["gs_number"] and x["handle"].lower() == r["handle"].lower())]
            else:
                rows.append(dict(gs_number=m["gs_number"], name=member_name(m), constituency=m["constituency"], handle=r["handle"], url=f"https://x.com/{r['handle']}",
                                 source="manual", evidence=r["note"], confidence="confirmed", checked=TODAY))
    rank = {"confirmed": 0, "likely": 1, "check": 2}
    best = {}
    for r in sorted(rows, key=lambda r: rank[r["confidence"]]):
        best.setdefault((r["gs_number"], r["handle"].lower()), r)
    rows = sorted(best.values(), key=lambda r: (int(r["gs_number"]), rank[r["confidence"]], r["handle"].lower()))
    previous = {r["handle"].lower(): r.get("status", "") for r in read_csv(OUT)} if OUT.exists() else {}
    status = {} if "--no-audit" not in sys.argv else previous
    for r in rows:
        h = r["handle"].lower()
        if h not in status:
            st, ct, body = fetch(OEMBED.format(r["handle"]), timeout=25, sleep=1.0)
            status[h] = "live" if st == 200 else "closed" if st == 404 else previous.get(h) or "unchecked"
            if status[h] != "live": log(f"  {status[h]} ({st}): @{r['handle']} {r['name']}")
        r["status"] = status[h]
    write_csv(OUT, rows, FIELDS)
    from collections import Counter
    c = Counter(r["confidence"] for r in rows)
    live = [r for r in rows if r["status"] == "live"]
    print(f"wrote {OUT.relative_to(ROOT)}: {len(rows)} handles for {len({r['gs_number'] for r in rows})} members; "
          + ", ".join(f"{k} {c[k]}" for k in rank if c[k]) + f"; live {len(live)}, closed {sum(r['status'] == 'closed' for r in rows)}, "
          f"unchecked {sum(r['status'] == 'unchecked' for r in rows)}; sources " + ", ".join(f"{s} {n}" for s, n in sorted(Counter(r['source'] for r in rows).items())))


if __name__ == "__main__":
    main()
