#!/usr/bin/env python3
"""Find members' blogs, websites and social accounts from sources other than their statements.
Usage: python3 agent/find_online_elsewhere.py [--skip-viamedia] [--skip-psephizo]
Three sources, each recorded in data/online-elsewhere.csv with its evidence, for agent/find_online.py to
merge (a statement's own mention wins; data/online-presence-manual.csv is applied after both):
  wikidata   the properties of the Wikidata item behind each member's Wikipedia article (data/wikipedia.csv):
             official website, official blog, and the X, Instagram, Facebook, YouTube, Mastodon, Bluesky and
             LinkedIn identifiers; a website is fetched to tell a blog from a site, as find_online.py does.
  wikipedia  the article's external links whose host carries the member's surname (gerrylynch.co.uk), which
             catches a personal site the item does not record.
  viamedia   the writer of every post on Via Media News (viamedia.news, 750 posts in its sitemap): the "by ..."
             line that opens the text, or the author tag when there is none, matched to a member by name.
  psephizo   the guest posts on Psephizo (psephizo.com/tag/guest), whose opening line is "<writer> writes:",
             matched to a member by name.
Thinking Anglicans refuses scripted requests and is not read. Name matches are exact on first and last name
after folding, and a name shared by two members is skipped; a wrong match is dropped in the manual file."""
import csv, datetime, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, SESSION, fetch, fold, log, read_csv, write_csv
from find_online import classify_host, host_of, look_at, registrable

OUT = DATA / "online-elsewhere.csv"
FIELDS = ["gs_number", "name", "source", "kind", "url", "title", "evidence", "checked"]
WIKI_UA = "synod-statements-agent/1.0 (https://github.com/AndrewDGordon/synod)"
# Wikidata property -> (kind, how to turn the value into a URL)
PROPS = {"P856": ("website", lambda v: v), "P1581": ("blog", lambda v: v),
         "P2002": ("social", lambda v: f"https://x.com/{v}"), "P2003": ("social", lambda v: f"https://www.instagram.com/{v}/"),
         "P2013": ("social", lambda v: f"https://www.facebook.com/{v}"), "P2397": ("video", lambda v: f"https://www.youtube.com/channel/{v}"),
         "P4033": ("social", lambda v: "https://" + v.split("@")[-1] + "/@" + v.split("@")[-2] if v.count("@") >= 1 else v),
         "P6634": ("social", lambda v: f"https://www.linkedin.com/in/{v}/"), "P12361": ("social", lambda v: f"https://bsky.app/profile/{v}")}
TODAY = datetime.date.today().isoformat()


def wiki_api(host, **params):
    r = SESSION.get(f"https://{host}/w/api.php", params=dict(params, format="json"), headers={"User-Agent": WIKI_UA}, timeout=30)
    r.raise_for_status()
    return r.json()


def member_name(m):
    return " ".join(x for x in (m["first_name"], m["last_name"]) if x)


def name_index(members):
    """folded 'first last' -> member, for names that only one member bears."""
    seen = {}
    for m in members:
        if not m["last_name"].strip(): continue
        k = fold(member_name(m))
        seen[k] = None if k in seen else m
    return {k: v for k, v in seen.items() if v}


def from_wikidata(wiki, members, cache):
    rows = []
    by_title = {}
    titles = [r["url"].rsplit("/wiki/", 1)[1] for r in wiki]
    for i in range(0, len(titles), 50):
        for p in wiki_api("en.wikipedia.org", action="query", prop="pageprops|extlinks", ppprop="wikibase_item", ellimit=500,
                          titles="|".join(titles[i:i + 50]), redirects=1)["query"]["pages"].values():
            if "pageprops" in p: by_title[p["title"]] = (p["pageprops"]["wikibase_item"], [e["*"] for e in p.get("extlinks", [])])
    label_of = {}
    for r in wiki_api("www.wikidata.org", action="wbgetentities", ids="|".join(PROPS), props="labels", languages="en")["entities"].values():
        label_of[r["id"]] = r["labels"].get("en", {}).get("value", r["id"])
    for r in wiki:
        m = members.get(r["gs_number"])
        title = r["url"].rsplit("/wiki/", 1)[1].replace("_", " ")
        hit = by_title.get(title) or next((v for t, v in by_title.items() if fold(t) == fold(title)), None)
        if not m or not hit: continue
        qid, extlinks = hit
        ent = wiki_api("www.wikidata.org", action="wbgetentities", ids=qid, props="claims")["entities"][qid]
        for pid, (kind, to_url) in PROPS.items():
            for c in ent.get("claims", {}).get(pid, []):
                v = c["mainsnak"].get("datavalue", {}).get("value")
                if not isinstance(v, str): continue
                url = to_url(v)
                if kind in ("website", "blog") and classify_host(host_of(url)) != "candidate": continue  # a university page or a register, not the member's own
                rows.append(dict(gs_number=m["gs_number"], name=member_name(m), source="wikidata", kind=kind, url=url, title="",
                                 evidence=f"{label_of.get(pid, pid)} ({pid}) of Wikidata item {qid}", checked=TODAY))
        surname = fold(m["last_name"]).replace(" ", "")
        for e in extlinks:
            h = host_of(e)
            if classify_host(h) == "candidate" and surname and surname in registrable(h).replace("-", "").replace(".", ""):
                rows.append(dict(gs_number=m["gs_number"], name=member_name(m), source="wikipedia", kind="candidate", url=e, title="",
                                 evidence=f"external link of the Wikipedia article {title}", checked=TODAY))
    # One row per member and site: the item's claim before the article's link, the shortest address, no repeats.
    best = {}
    for r in sorted(rows, key=lambda r: (r["source"] != "wikidata", len(r["url"]))):
        best.setdefault((r["gs_number"], r["kind"] == "social" and r["url"] or registrable(host_of(r["url"]))), r)
    rows = list(best.values())
    # A site is fetched once to tell a blog from a website.
    for r in rows:
        if r["kind"] in ("website", "candidate") and classify_host(host_of(r["url"])) == "candidate":
            site = registrable(host_of(r["url"]))
            if site not in cache:
                log(f"  looking at {r['url']}")
                cache[site] = look_at(r["url"])
            kind, r["title"] = cache[site]
            r["kind"] = kind if kind in ("blog", "website", "dead") else r["kind"] if r["kind"] != "candidate" else "website"
    return rows


def sitemap_urls(url):
    st, ct, body = fetch(url, timeout=30)
    return re.findall(r"<loc>\s*(?:<!\[CDATA\[)?\s*(https?://[^\s<\]]+)", body or "")


def from_viamedia(names):
    """Each post's author meta tag; one row per member who has written there."""
    posts = sitemap_urls("https://viamedia.news/post-sitemap.xml")
    log(f"  Via Media: {len(posts)} posts")
    by = {}
    for u in posts:
        st, ct, body = fetch(u, timeout=25, sleep=0.3)
        if not body: continue
        # The post's author tag names the editor who posted it; the writer is the "by ..." line that opens the text.
        page = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", body, flags=re.S)
        i = page.find("<h1")
        txt = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", page[i:i + 6000]))
        line = re.search(r"(?<!Written )\bby (?:the )?(?:(?:Revd?|Rev|Rt|Very|Most|Dr|Canon|Prof(?:essor)?|Bishop|Archdeacon|Dean|Fr|Sr|Mother|Sister|Brother|Ven|Sir|Dame)\.? )*"
                       r"([A-Z][\w'’-]+(?: [A-Z][\w'’-]+){1,3})", txt[:900])
        a = re.search(r'<meta name="author" content="([^"]+)"', body)
        writer = line.group(1) if line else (a.group(1) if a else "")
        m = names.get(fold(writer)) or next((v for k, v in names.items() if fold(writer).endswith(" " + k)), None)
        if m:
            d = re.search(r"/(20\d\d/\d\d/\d\d)/", u)
            by.setdefault(m["gs_number"], (m, [])) [1].append((d.group(1).replace("/", "-") if d else "", u))
    rows = []
    for gs, (m, ps) in by.items():
        ps.sort(reverse=True)
        rows.append(dict(gs_number=gs, name=member_name(m), source="viamedia", kind="writing", url=ps[0][1], title="Via Media News",
                         evidence=f"writer of {len(ps)} post{'s' if len(ps) > 1 else ''} on Via Media News, latest {ps[0][0]}", checked=TODAY))
    return rows


def from_psephizo(names):
    """Guest posts whose opening lines name a member as the writer."""
    posts, page = [], 1
    while True:
        st, ct, body = fetch(f"https://www.psephizo.com/tag/guest/page/{page}/" if page > 1 else "https://www.psephizo.com/tag/guest/", timeout=25)
        if st != 200 or not body: break
        found = re.findall(r'<h2[^>]*class="[^"]*entry-title[^"]*"[^>]*>\s*<a[^>]*href="([^"]+)"', body)
        if not found: break
        posts += found; page += 1
    posts = list(dict.fromkeys(posts))
    log(f"  Psephizo: {len(posts)} guest posts")
    by = {}
    for u in posts:
        st, ct, body = fetch(u, timeout=25, sleep=0.3)
        if not body: continue
        content = re.search(r'<div[^>]+class="[^"]*entry-content[^"]*"[^>]*>(.*)', body, re.S)
        intro = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", (content.group(1) if content else body)[:3000])).strip()
        byline = re.match(r"(?:.{0,80}?\b)?([A-Z][\w'’.-]+(?: [A-Z][\w'’.-]+){1,4}) writes ?:", intro[:200])  # "Jon Kuhrt writes:"
        if not byline: continue
        writer = fold(re.sub(r"^(?:the |rt |most |very )?(?:revd?|rev|dr|canon|bishop|archdeacon|dean|prof(?:essor)?|fr|sir|dame)\.? ", "", byline.group(1).lower()))
        m = names.get(writer) or next((v for k, v in names.items() if writer.endswith(" " + k) or writer.startswith(k + " ")), None)
        if m:
            d = re.search(r"<time[^>]+datetime=\"(\d{4}-\d\d-\d\d)", body)
            by.setdefault(m["gs_number"], (m, []))[1].append((d.group(1) if d else "", u))
    rows = []
    for gs, (m, ps) in by.items():
        ps.sort(reverse=True)
        rows.append(dict(gs_number=gs, name=member_name(m), source="psephizo", kind="writing", url=ps[0][1], title="Psephizo (guest post)",
                         evidence=f"writer of {len(ps)} guest post{'s' if len(ps) > 1 else ''} on Psephizo (\"... writes:\"), latest {ps[0][0]}", checked=TODAY))
    return rows


def main():
    members = {m["gs_number"]: m for m in read_csv(DATA / "members.csv")}
    names = name_index(members.values())
    wiki = [r for r in read_csv(DATA / "wikipedia.csv") if r["status"] in ("confirmed", "likely")]
    cache = {}
    rows = from_wikidata(wiki, members, cache)
    log(f"  Wikidata and Wikipedia: {len(rows)} rows")
    if "--skip-viamedia" not in sys.argv: rows += from_viamedia(names)
    if "--skip-psephizo" not in sys.argv: rows += from_psephizo(names)
    rows.sort(key=lambda r: (int(r["gs_number"]), r["source"], r["kind"], r["url"]))
    write_csv(OUT, rows, FIELDS)
    from collections import Counter
    c = Counter((r["source"], r["kind"]) for r in rows)
    print(f"wrote {OUT.relative_to(DATA.parent)}: {len(rows)} rows for {len({r['gs_number'] for r in rows})} members; " +
          ", ".join(f"{s} {k} {n}" for (s, k), n in sorted(c.items())))


if __name__ == "__main__":
    main()
