#!/usr/bin/env python3
"""Find the blogs, websites, podcasts, newsletters and social accounts that members mention in their
election statements. Usage: python3 agent/find_online.py [--no-fetch]
Reads statements/text/ (agent/extract_text.py writes it) and looks three ways: for the words that
announce an online presence (blog, Substack, newsletter, podcast, YouTube channel, "my website") with
any URL within a sentence of them; for every web address in the statement, less the email providers,
church and diocesan sites, campaigns and shorteners, which leaves the candidate personal sites; and
for social accounts. Each candidate site is fetched and called a blog when its page carries an RSS or
Atom feed, a blog path or the word blog in its title or navigation, a website otherwise, and dead
when it does not answer. Rows of data/online-elsewhere.csv (agent/find_online_elsewhere.py: Wikidata,
Wikipedia, Via Media and Psephizo) are added where the statement said nothing about that site, then
data/online-presence-manual.csv (gs_number, url, kind, action, note; action
add or drop) records decisions taken by hand and is applied last. Writes data/online-presence.csv."""
import csv, re, sys
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import DATA, ROOT, fetch, log, read_csv, write_csv

TEXT = ROOT / "statements" / "text"
OUT = DATA / "online-presence.csv"
MANUAL = DATA / "online-presence-manual.csv"
ELSEWHERE = DATA / "online-elsewhere.csv"
FIELDS = ["gs_number", "name", "constituency", "kind", "url", "title", "how", "evidence", "checked"]

# Words that announce an online presence, with the kind each suggests.
WORDS = [(re.compile(p, re.I), k) for p, k in [
    (r"\bv?blog(?:ging|ger|s)?\b", "blog"), (r"\bsubstack\b", "newsletter"), (r"\bnewsletter\b", "newsletter"),
    (r"\bpodcasts?\b", "podcast"), (r"\byou ?tube\b|\bvimeo\b", "video"), (r"\bmy (?:own )?(?:web ?site|web ?page|site)\b", "website"),
    (r"\bweekly (?:reflections?|column|thoughts?)\b", "blog"), (r"\bI write (?:regularly |weekly |monthly )?(?:at|on|for)\b", "blog")]]
URL = re.compile(r"(?<![^\s(\[\"'])(?:https?://[^\s<>\"')\]]+|www\.[a-z0-9-]+(?:\.[a-z0-9-]+)+(?:/[^\s<>\"')\]]*)?|"
                 r"[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|uk|me|info|blog|church|io|co|tv|fm|app|social|online|site|xyz|eu|ie|wales|scot|london)"
                 r"(?:/[^\s<>\"')\]]*)?)(?![\w@])", re.I)
EMAIL = re.compile(r"[\w.+`-]+@[\w-]+(?:\.[\w-]+)+")
PHONE = re.compile(r"(?:\+44 ?|\(?0)\d[\d() ]{7,12}\d")
MAIL_HOSTS = {"gmail.com", "googlemail.com", "hotmail.com", "hotmail.co.uk", "outlook.com", "live.com", "live.co.uk", "btinternet.com",
              "icloud.com", "me.com", "mac.com", "yahoo.com", "yahoo.co.uk", "ymail.com", "aol.com", "aol.co.uk", "proton.me",
              "protonmail.com", "sky.com", "talktalk.net", "virginmedia.com", "ntlworld.com", "btopenworld.com", "msn.com", "mail.com",
              "fastmail.com", "zoho.com", "blueyonder.co.uk", "tiscali.co.uk", "hotmail.es", "pm.me"}
SOCIAL = {"twitter.com": "social", "x.com": "social", "facebook.com": "social", "fb.com": "social", "instagram.com": "social", "bsky.app": "social",
          "threads.net": "social", "linkedin.com": "social", "mastodon.social": "social", "mastodon.online": "social", "tiktok.com": "social",
          "youtube.com": "video", "youtu.be": "video", "vimeo.com": "video", "substack.com": "newsletter", "anchor.fm": "podcast", "spotify.com": "podcast",
          "podbean.com": "podcast", "buzzsprout.com": "podcast", "apple.com": "podcast", "soundcloud.com": "podcast"}
SKIP = {"meet.google.com", "zoom.us", "tinyurl.com", "bit.ly", "t.co", "goo.gl", "forms.gle", "docs.google.com", "drive.google.com",
        "wa.me", "whatsapp.com", "churchofengland.org", "anglican.org", "wikipedia.org", "amazon.co.uk", "amazon.com", "eventbrite.co.uk",
        "eventbrite.com", "justgiving.com", "paypal.com", "gov.uk", "nhs.uk", "bbc.co.uk", "theguardian.com", "thetimes.co.uk",
        "churchtimes.co.uk", "telegraph.co.uk", "spck.org.uk", "ivpress.com", "grovebooks.co.uk", "sagepub.com", "amazon.de"}
ORG_RE = re.compile(r"diocese|dioc|cathedral|cofe|anglican|parish|church|minster|abbey|chapel|benefice|deanery|synod|\.ac\.uk$|\.sch\.uk$|"
                    r"\.gov\.uk$|\.nhs\.uk$|\.org\.uk$|parliament|school|college|university|hospice|charity|trust|foundation|savetheparish|togethercofe|"
                    r"cofesuffolk|dziegiels\.me$", re.I)
WINDOW = 160  # characters either side of a word in which a URL is taken to be the thing announced


def host_of(url):
    u = url if re.match(r"https?://", url, re.I) else "http://" + url
    h = (urlsplit(u).hostname or "").lower()
    return h[4:] if h.startswith("www.") else h


def registrable(host):
    """The site's name without subdomains: smob.uk, psephizo.com, bbc.co.uk."""
    parts = host.split(".")
    if len(parts) >= 3 and parts[-2] in ("co", "org", "ac", "gov", "me", "net", "sch", "nhs", "ltd", "plc") and parts[-1] == "uk":
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


def clean(url):
    url = url.rstrip(".,;:)]}>'\"")
    return url if re.match(r"https?://", url, re.I) else "https://" + url


def classify_host(host):
    """social / youtube / newsletter / podcast / mail / skip / organisation / candidate."""
    reg = registrable(host)
    if host in MAIL_HOSTS or reg in MAIL_HOSTS: return "mail"
    for h, k in SOCIAL.items():
        if host == h or host.endswith("." + h): return k
    if host in SKIP or reg in SKIP: return "skip"
    if ORG_RE.search(host): return "organisation"
    return "candidate"


def look_at(url):
    """Fetch a candidate site: (kind, title). blog when the page announces a feed or a blog."""
    st, ct, body = fetch(url, timeout=20)
    if st is None or st >= 400 or not body: return "dead", ""
    head = body[:200000]
    title = re.sub(r"\s+", " ", (re.search(r"<title[^>]*>(.*?)</title>", head, re.I | re.S) or [None, ""])[1]).strip()[:120]
    if re.search(r"/blog\b|^https?://blog\.", url, re.I): return "blog", title
    if re.search(r"fellowship|solicitors|\bltd\b|limited|society|trust|church|diocese|diocesan|fund\b|charity|worldwide|association|council|company|school|college", title, re.I):
        return "organisation", title
    platform = re.search(r"\.(?:wordpress|blogspot|substack|medium|ghost)\.", url, re.I)
    nav_blog = re.search(r"<a[^>]+href=[\"'][^\"']*(?:/blog|/posts|/articles|/writing)[\"'/#?]", head, re.I) or re.search(r"\bblog\b", title, re.I)
    dated = len(re.findall(r"href=[\"'][^\"']*/20\d\d/\d\d/", head)) >= 3  # three links to dated posts
    if platform or nav_blog or dated or re.search(r"/blog\b", url, re.I): return "blog", title
    return "website", title


def main():
    do_fetch = "--no-fetch" not in sys.argv
    members = {m["gs_number"]: m for m in read_csv(DATA / "members.csv")}
    if not TEXT.exists():
        sys.exit("statements/text/ is missing: run agent/extract_text.py first")
    found, seen_sites = [], {}
    for p in sorted(TEXT.glob("*.txt"), key=lambda p: int(p.stem)):
        gs, m = p.stem, members.get(p.stem)
        if not m: continue
        name = " ".join(x for x in (m["first_name"], m["last_name"]) if x)
        text = re.sub(r"\s+", " ", p.read_text(encoding="utf-8", errors="replace"))
        text_no_mail = EMAIL.sub(" ", text)
        urls = [(u.start(), clean(u.group(0))) for u in URL.finditer(text_no_mail)]
        rows, taken = {}, set()

        def add(kind, url, how, pos, length):
            key = (registrable(host_of(url)) if url else "word:" + kind)
            snippet = PHONE.sub("[phone]", text_no_mail[max(0, pos - 90): pos + length + 90]).strip()
            r = rows.get(key)
            if r and r["url"]: return
            rows[key] = dict(gs_number=gs, name=name, constituency=m["constituency"], kind=kind, url=url, title="", how=how,
                             evidence=("…" + snippet + "…"), checked="")

        for word, kind in WORDS:
            for w in word.finditer(text):
                near = [u for pos, u in urls if abs(pos - w.start()) <= WINDOW]
                near = [u for u in near if classify_host(host_of(u)) in ("candidate", "video", "newsletter", "podcast")]
                if near:
                    for u in near:
                        taken.add(u)
                        add(kind if classify_host(host_of(u)) == "candidate" else classify_host(host_of(u)), u, "word+url", w.start(), len(w.group(0)))
                else:
                    add(kind, "", "word", w.start(), len(w.group(0)))
        for pos, u in urls:
            if u in taken: continue
            k = classify_host(host_of(u))
            if k in ("mail", "skip", "organisation") or (k == "social" and ORG_RE.search(urlsplit(u).path)): continue
            add("candidate" if k == "candidate" else k, u, "url", pos, len(u))
        with_url = {r["kind"] for r in rows.values() if r["url"]}
        found += [r for r in rows.values() if r["url"] or r["kind"] not in with_url]

    # Fetch each candidate site once.
    for r in found:
        if r["url"] and classify_host(host_of(r["url"])) == "candidate":
            site = registrable(host_of(r["url"]))
            if site not in seen_sites:
                if do_fetch:
                    log(f"  looking at {r['url']}")
                    seen_sites[site] = look_at(r["url"])
                else:
                    seen_sites[site] = ("website", "")
            kind, r["title"] = seen_sites[site]
            if r["kind"] == "candidate" or (kind in ("dead", "organisation") and not r["how"].startswith("word")):
                r["kind"] = kind  # a bare address is what its page says it is; one the member announced keeps their word
                r["how"] += "+page" if kind in ("blog", "website") else ""
            elif kind == "dead":
                r["how"] += "+unreached"
            r["checked"] = __import__("datetime").date.today().isoformat() if do_fetch else ""
    found = [r for r in found if r["kind"] != "organisation"]

    # What the other sources found (agent/find_online_elsewhere.py), where the statement said nothing about that site.
    if ELSEWHERE.exists():
        have = {(r["gs_number"], registrable(host_of(r["url"]))) for r in found if r["url"]}
        for e in read_csv(ELSEWHERE):
            site = registrable(host_of(e["url"]))
            if e["kind"] in ("dead", "candidate") or (e["gs_number"], site) in have: continue
            m = members.get(e["gs_number"])
            if not m: continue
            have.add((e["gs_number"], site))
            found.append(dict(gs_number=e["gs_number"], name=e["name"], constituency=m["constituency"], kind=e["kind"], url=e["url"],
                              title=e["title"], how=e["source"], evidence=e["evidence"], checked=e["checked"]))
            # a word-only mention of the same kind is now answered
            found = [r for r in found if not (r["gs_number"] == e["gs_number"] and not r["url"] and r["kind"] == e["kind"])]

    # Hand decisions last.
    if MANUAL.exists():
        for h in read_csv(MANUAL):
            if h["action"] == "drop":  # by address, or by kind for a mention without one
                found = [r for r in found if not (r["gs_number"] == h["gs_number"] and (
                    (h["url"] and r["url"] and registrable(host_of(r["url"])) == registrable(host_of(h["url"]))) or
                    (not h["url"] and not r["url"] and (not h["kind"] or r["kind"] == h["kind"]))))]
            elif h["action"] == "add":
                m = members[h["gs_number"]]
                found = [r for r in found if not (r["gs_number"] == h["gs_number"] and r["url"] and registrable(host_of(r["url"])) == registrable(host_of(h["url"])))]
                found.append(dict(gs_number=h["gs_number"], name=" ".join(x for x in (m["first_name"], m["last_name"]) if x), constituency=m["constituency"],
                                  kind=h["kind"], url=h["url"], title="", how="hand", evidence=h["note"], checked=""))
    order = {"blog": 0, "writing": 1, "website": 2, "newsletter": 3, "podcast": 4, "video": 5, "social": 6, "dead": 7}
    found.sort(key=lambda r: (int(r["gs_number"]), order.get(r["kind"], 9), r["url"]))
    write_csv(OUT, found, FIELDS)
    kinds = Counter(r["kind"] for r in found)
    people = {k: len({r["gs_number"] for r in found if r["kind"] == k}) for k in kinds}
    print(f"wrote {OUT.relative_to(ROOT)}: {len(found)} rows for {len({r['gs_number'] for r in found})} members; " +
          ", ".join(f"{k} {kinds[k]} ({people[k]} members)" for k in sorted(kinds, key=lambda k: order.get(k, 9))))
    for r in found:
        if r["kind"] == "blog": print(f"  blog  {r['gs_number']:>4} {r['name']:<28} {r['url'] or '(no address given)'}  {r['title'][:50]}")


if __name__ == "__main__":
    main()
