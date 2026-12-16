"""Collect attributed public reports separately from the ranked news wire."""
import concurrent.futures
import json
import re
import textwrap
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlsplit
from xml.etree import ElementTree

from atomic_io import write_json
from safe_http import read_capped
from urllib.request import HTTPRedirectHandler, Request, build_opener
from fetch_feeds import held_news_urls, news_url_allowed
from taxonomy import theatres_of

OUTPUT = Path(__file__).resolve().parents[1] / "data/signals.json"
# Pin the publishing identity as well as the human-readable domain.
ACCOUNTS = {
    "unocha.org": ("UN OCHA", "vo3sufoyxt7t4lrif7gdwy53"),
    "unhcr.org": ("UN Refugee Agency", "t3wq4mb3cifph6ywthtpgaoc"),
    "wfp.org": ("World Food Programme", "tx44repcjwmqnl4ivni5kqve"),
    "netblocks.org": ("NetBlocks", "xnqnvmwuju4ipj7dehiuxonh"),
    "crisisgroup.org": ("Crisis Group", "xs7gq62ft7xnqwmh65zfo7jw"),
    "iea.org": ("International Energy Agency", "ppavi77mhpt7smqco4zeswop"),
    "bellingcat.com": ("Bellingcat", "sb54dpdfefflykmf5bcfvr7t"),
}
SITES = {
    "un": ("UN News", "https://news.un.org/en/news/region/middle-east",
           "https://news.un.org/feed/subscribe/en/news/region/middle-east/feed/rss.xml"),
    "investigations": ("Bellingcat", "https://www.bellingcat.com/", "https://www.bellingcat.com/feed/"),
    "energy": ("US Energy Information Administration", "https://www.eia.gov/todayinenergy/",
               "https://www.eia.gov/rss/todayinenergy.xml"),
    "hazards": ("GDACS", "https://www.gdacs.org/", "https://www.gdacs.org/xml/rss.xml"),
}
REGIONS = {
    "Gulf": "gulf|hormuz|saudi|riyadh|emirati|emirates|uae|dubai|abu dhabi|bahrain|kuwait|qatar|oman|muscat|doha",
    "Iran": "iran|iranian|tehran",
    "Red Sea": "red sea|suez|yemen|yemeni|hodeidah|aden|houthis?|bab el.mandeb",
    "Israel & Palestine": "israel|israeli|palestin\\w*|gaza|jerusalem|west bank|rafah|tel aviv",
    "Levant & Iraq": "lebanon|lebanese|beirut|syria|syrian|damascus|jordan|amman|iraq|iraqi|baghdad",
    "North Africa": "egypt|egyptian|cairo|morocc\\w+|algeria|tunisia|libya|maghreb",
    "Sudan": "sudan|sudanese|khartoum|darfur",
    "Türkiye": "türkiye|turkey|turkish|ankara|istanbul",
    "Horn of Africa": "somalia|ethiopia|eritrea|djibouti|horn of africa",
    "Regional": "mena|middle east|north africa",
}


NOT_REGIONAL = r"\b(?:south sudan\w*|gulf of (?:mexico|america|guinea))\b"


# Display area -> (theatre keys that area can mean, default when the text names none of them).
AREA_THEATRES = {
    "Gulf": (("gulf", "hormuz"), "gulf"),
    "Iran": (("iran",), "iran"),
    "Red Sea": (("redsea",), "redsea"),
    "Israel & Palestine": (("levant",), "levant"),
    "Levant & Iraq": (("levant", "lebanon", "syria", "iraq"), "levant"),
    "Sudan": (("sudan",), "sudan"),
    "Türkiye": (("turkey",), "turkey"),
    "Horn of Africa": (("horn",), "horn"),
}


def theatres(title, areas=()):
    """Wire theatre keys (see taxonomy.THEATRES) for a signal, so signals can be joined to the wire. Text
    classification comes first; an area label adds its default theatre only when the text names none of the
    theatres that area covers. North Africa and Regional name no single theatre, so they add nothing."""
    keys = theatres_of(re.sub(NOT_REGIONAL, "", title, flags=re.I))
    for area in areas:
        group, default = AREA_THEATRES.get(area, ((), None))
        if default and not any(key in group for key in keys):
            keys.append(default)
    return keys


def regions(title):
    text = re.sub(NOT_REGIONAL, "", title.casefold())
    return [key for key, pattern in REGIONS.items() if re.search(r"\b(?:" + pattern + r")\b", text)]


def posts(key, raw):
    did = "did:plc:" + ACCOUNTS[key][1]
    feed = json.loads(raw)["feed"]
    if not isinstance(feed, list):
        raise ValueError("invalid feed")
    matched = False
    for entry in feed:
        if "reason" in entry or "reply" in entry:
            continue
        p = entry["post"]
        if p["author"]["did"] != did or p["author"]["handle"] != key:
            continue
        matched = True
        record = p["record"]
        path = re.fullmatch(r"at://" + re.escape(did) + r"/app\.bsky\.feed\.post/([a-z0-9]+)", p["uri"])
        if not path or "reply" in record or p.get("labels"):
            continue
        text = re.sub(r"https?://\S+", "", record["text"])
        yield text, "https://bsky.app/profile/" + did + "/post/" + path[1], record["createdAt"]
    if feed and not matched:
        raise ValueError("no matching author")


def reports(key, raw):
    if b"<!DOCTYPE" in raw.upper():
        raise ValueError("unexpected document type")
    items = ElementTree.fromstring(raw).findall("./channel/item")
    if not items:
        raise ValueError("missing items")
    for row in items:
        title = row.findtext("title") or ""
        link = (row.findtext("link") or "").strip()
        if key == "hazards":
            if not title.lower().startswith(("orange ", "red ")):
                continue
            link = link.replace("http://www.gdacs.org/", "https://www.gdacs.org/")
        url = urlsplit(link)
        if url.scheme != "https" or url.netloc != urlsplit(SITES[key][1]).netloc:
            continue
        yield title, link, row.findtext("pubDate")


def collect(key, raw, now):
    rows = []
    for text, url, date in (posts if key in ACCOUNTS else reports)(key, raw):
        try:
            stamp = (datetime.fromisoformat(date.replace("Z", "+00:00")) if key in ACCOUNTS
                     else parsedate_to_datetime(date))
            if not stamp.tzinfo or not now - timedelta(days=14) <= stamp <= now + timedelta(minutes=2):
                continue
        except (ValueError, TypeError, AttributeError, OverflowError):
            continue
        title = textwrap.shorten(" ".join(text.split()), 225, placeholder="…")
        if re.search(r"\b(hiring|vacanc(?:y|ies)|apply now|join our team|job opening|donate now)\b", title, re.I):
            continue
        areas = regions(title)
        if title and (areas or key == "un"):
            rows.append(dict(source=key, title=title, url=url, areas=areas or ["Regional"],
                             theatres=theatres(title, areas),
                             at=stamp.astimezone(timezone.utc).isoformat(timespec="seconds")))
    return sorted(rows, key=lambda x: x["at"], reverse=True)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read(url):
    # Only fixed HTTPS endpoints above. Do not follow a publisher to another host.
    req = Request(url, headers={"User-Agent": "MENA-Monitor/1.0"})
    with build_opener(NoRedirect()).open(req, timeout=15) as response:
        return read_capped(response, 2_000_000)


def snapshot(previous, now, holds, fetch=read):
    last = {s["id"]: s for s in previous.get("sources", [])}
    cutoff = (now - timedelta(days=14)).isoformat()

    def check(key):
        if key in ACCOUNTS:
            name = ACCOUNTS[key][0]
            home = "https://bsky.app/profile/" + key
            url = "https://public.api.bsky.app/xrpc/app.bsky.feed.getAuthorFeed?actor=" + key + "&limit=50&filter=posts_no_replies"
        else:
            name, home, url = SITES[key]
        source = dict(id=key, name=name, home=home, kind="social" if key in ACCOUNTS else "web")
        try:
            rows = collect(key, fetch(url), now)
            source.update(ok=True, checked=now.isoformat())
        except Exception as error:
            print(key, type(error).__name__)
            source.update(ok=False, checked=last.get(key, {}).get("checked"))
            rows = [{**r, "theatres": r.get("theatres") or theatres(r["title"], r.get("areas", ()))}
                    for r in previous.get("items", []) if r["source"] == key and r["at"] >= cutoff]
        unique, titles = {}, set()
        for row in rows:
            phrase = row["title"].casefold()[:100]
            if phrase not in titles and news_url_allowed(row, holds):
                titles.add(phrase)
                unique.setdefault(row["url"], row)
        return source, list(unique.values())[:15]

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        result = list(pool.map(check, [*ACCOUNTS, *SITES]))
    return dict(asOf=now.isoformat(), sources=[s for s, _ in result],
                items=sorted([r for _, rows in result for r in rows], key=lambda r: r["at"], reverse=True))


if __name__ == "__main__":
    old = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    data = snapshot(old, datetime.now(timezone.utc).replace(microsecond=0), held_news_urls())
    write_json(OUTPUT, data, indent=2)
    print(sum(s["ok"] for s in data["sources"]), "sources checked,", len(data["items"]), "items")
