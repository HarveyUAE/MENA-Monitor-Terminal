#!/usr/bin/env python3
"""Collect MENA headlines from public RSS feeds into data/feed.json (run every 15 minutes by GitHub Actions).
Also refreshes data/tv.json (YouTube channel ids for the live TV wall) once a day.
Standard library only. Usage: python scripts/fetch_feeds.py"""
import gzip, html, json, os, re, sys, urllib.request, zlib
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED_OUT = os.path.join(ROOT, "data", "feed.json")
TV_OUT = os.path.join(ROOT, "data", "tv.json")
UA = "Mozilla/5.0 (compatible; MENARiskTerminal/1.0; +https://github.com)"
KEEP_HOURS = 72
MAX_ITEMS = 250
G = "https://news.google.com/rss/search?hl=en-US&gl=US&ceid=US:en&q="

# (source name, url, label, grade)
FEEDS = [
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/politics/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/economics/news.rss", "global", "B2"),
    ("Bloomberg", "https://feeds.bloomberg.com/business/news.rss", "global", "B2"),
    ("BBC News", "https://feeds.bbci.co.uk/news/world/middle_east/rss.xml", "global", "B2"),
    ("BBC News", "https://feeds.bbci.co.uk/news/business/rss.xml", "global", "B2"),
    ("Financial Times", "https://www.ft.com/middle-east-north-africa?format=rss", "global", "B2"),
    ("Financial Times", "https://www.ft.com/world/mideast?format=rss", "global", "B2"),
    ("Semafor", "https://www.semafor.com/rss.xml", "global", "B3"),
    ("Al-Monitor", "https://www.al-monitor.com/rss", "regional", "B3"),
    ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "regional", "B3"),
    ("Gulf News", "https://gulfnews.com/feed", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/news/mena/?outputType=xml", "regional", "B3"),
    ("The National", "https://www.thenationalnews.com/arc/outboundfeeds/rss/category/business/?outputType=xml", "regional", "B3"),
    ("Daily News Egypt", "https://www.dailynewsegypt.com/feed/", "regional", "C3"),
    ("AGBI", "https://www.agbi.com/feed/", "business", "B3"),
    ("EnterpriseAM Egypt", "https://enterpriseam.com/egypt/feed/", "business", "B3"),
    ("EnterpriseAM UAE", "https://enterpriseam.com/uae/feed/", "business", "B3"),
    ("EnterpriseAM KSA", "https://enterpriseam.com/ksa/feed/", "business", "B3"),
    ("Arabian Business", "https://www.arabianbusiness.com/feed", "business", "C3"),
    ("OilPrice", "https://oilprice.com/rss/main", "business", "C3"),
    ("Splash247", "https://splash247.com/feed/", "business", "B3"),
    ("Hellenic Shipping News", "https://www.hellenicshippingnews.com/feed/", "business", "C3"),
    ("Middle East Eye", "https://www.middleeasteye.net/rss", "partisan", "C3"),
    ("Iran International", "https://www.iranintl.com/en/feed", "partisan", "C3"),
    ("GN", G + "site:reuters.com+(Iran+OR+Hormuz+OR+Houthi+OR+Gulf+OR+Saudi+OR+Kuwait+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:apnews.com+(Iran+OR+Hormuz+OR+Houthi+OR+Kuwait+OR+Saudi+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:english.aawsat.com+when:1d", "aggregator", None),
    ("GN", G + "site:arabnews.com+when:1d", "aggregator", None),
    ("GN", G + "site:lloydslist.com+when:2d", "aggregator", None),
    ("GN", G + "site:spglobal.com+(oil+OR+Hormuz+OR+OPEC+OR+LNG)+when:2d", "aggregator", None),
    ("GN", G + "(Lebanon+OR+Syria+OR+Hezbollah+OR+Gaza)+when:1d", "aggregator", None),
    ("GN", G + "(Sudan+OR+Libya+OR+Iraq+oil)+when:1d", "aggregator", None),
]
RELIABLE = {"Reuters": "B2", "AP News": "B2", "Associated Press": "B2", "Lloyd's List": "B2", "S&P Global": "B2",
            "Asharq Al-Awsat": "B3", "Arab News": "B3", "The Times of Israel": "B3", "Times of Israel": "B3"}
STATE = {"Tehran Times", "Press TV", "PressTV", "IRNA", "Tasnim News Agency", "Fars News Agency"}

KW = re.compile(r"\b(Iran|Iranian|Tehran|Hormuz|Houthi|Yemen|Red Sea|Saudi|Riyadh|Aramco|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|Qatar|Doha|Kuwait|Oman|Bahrain|Gulf|GCC|Egypt|Cairo|Suez|Israel|Gaza|Lebanon|Hezbollah|Syria|Iraq|Baghdad|Kurd\w*|Turkey|Turkish|Erdogan|Libya|Sudan|Jordan|OPEC|Brent|LNG|tanker|PIF|Tadawul|sukuk|Morocco|Algeria|Tunisia|Somalia|Somaliland|Ethiopia|Eritrea|Djibouti|Mideast|Middle East|CENTCOM|UKMTO|blockade)\b", re.I)
AR = re.compile(r"[؀-ۿ]")
NOISE = re.compile(r"boat show|air ?show|award|festival|celebrat|fashion|recipe|football|soccer|cricket|tennis|golf|Formula 1|\bF1\b|Grand Prix|concert|film|movie|cinema|luxury|villa|penthouse|restaurant|Black Friday|White Friday|\bsale\b|discount|wedding|horoscope|weather|lifestyle|celebrity|influencer|tourism campaign|perfume|real estate launch|property launch|lottery|raffle|visits .{0,40}(show|exhibition|stand|pavilion)", re.I)
PER_SOURCE = 30
THEATRES = [
    ("hormuz", r"Hormuz|UKMTO|Khasab|Strait|tanker"), ("redsea", r"Houthi|Red Sea|Bab el-Mandeb|Bab al-Mandab|Yemen|Jazan|Yanbu|Aden|Suez"),
    ("lebanon", r"Lebanon|Hezbollah|Beirut|UNIFIL"), ("syria", r"Syria|Damascus|Aleppo"), ("iraq", r"Iraq|Baghdad|Kurd|Erbil|Basra"),
    ("iran", r"Iran|Tehran|IRGC|Khamenei|Araghchi|nuclear"), ("levant", r"Israel|Gaza|West Bank|Netanyahu|Jordan|Hamas|Palestin"),
    ("turkey", r"Turkey|Turkish|T[uü]rkiye|Erdogan|Ankara"), ("sudan", r"Sudan|Khartoum|RSF|Darfur"),
    ("horn", r"Somalia|Somaliland|Ethiopia|Eritrea|Djibouti"), ("libya", r"Libya|Tripoli|Benghazi"),
    ("nile", r"Egypt|Cairo|Nile|GERD"), ("maghreb", r"Morocco|Algeria|Tunisia|Western Sahara|Rabat|Algiers"),
    ("eastmed", r"Cyprus|Eastern Mediterranean|Leviathan"), ("opec", r"OPEC|Brent|crude|oil price"),
]
TAGS = [("Conflict", r"strike|attack|missile|drone|killed|war\b|military|clash|troops|bomb|raid"),
        ("Shipping", r"tanker|shipping|vessel|freight|port\b|ships?\b|maritime|container"),
        ("Sanctions", r"sanction|OFAC|blockade|Treasury|designat"),
        ("Energy", r"\boil\b|gas\b|LNG|refiner|OPEC|crude|Aramco|ADNOC|energy"),
        ("Diplomacy", r"talks|ceasefire|minister|summit|negotiat|envoy|mediat|truce|diplomat"),
        ("Markets", r"stock|bond|sukuk|IPO|bank|econom|GDP|inflation|currency|invest|fund|market|budget|deal")]

def fetch(url, timeout=25):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip, deflate", "Accept-Language": "en-US,en;q=0.9"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(8_000_000); enc = r.headers.get("Content-Encoding", "")
    if enc == "gzip": data = gzip.decompress(data)
    elif enc == "deflate": data = zlib.decompress(data)
    return data

def tag(e): return e.split("}", 1)[-1]

def parse(data):
    root = ET.fromstring(data); out = []
    for it in root.iter():
        t = tag(it.tag)
        if t not in ("item", "entry"): continue
        d = {}
        for c in it:
            ct = tag(c.tag)
            if ct == "title": d["title"] = "".join(c.itertext()).strip()
            elif ct == "link": d.setdefault("link", (c.text or "").strip() or c.get("href", ""))
            elif ct in ("pubDate", "date", "published", "updated"): d.setdefault("date", (c.text or "").strip())
            elif ct in ("description", "summary"): d.setdefault("desc", "".join(c.itertext()).strip())
            elif ct == "source": d["src"] = (c.text or "").strip()
        out.append(d)
    return out

def to_utc(s):
    if not s: return None
    try: d = parsedate_to_datetime(s)
    except Exception:
        try: d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception: return None
    if d.tzinfo is None: d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)

def clean(s, n):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    return re.sub(r"\s+", " ", s).strip()[:n]

def classify(text, rules, default):
    for name, rx in rules:
        if re.search(rx, text, re.I): return name
    return default

def toks(s): return {w for w in re.findall(r"[a-z0-9]{4,}", s.lower())}

def get(f):
    try: return f, parse(fetch(f[1]))
    except Exception as e:
        print("feed failed:", f[0], f[1][:60], repr(e)[:80], file=sys.stderr); return f, []

def collect(now):
    cut = now - timedelta(hours=KEEP_HOURS); items = []
    with ThreadPoolExecutor(12) as ex:
        for (name, url, label, grade), entries in ex.map(get, FEEDS):
            for it in entries:
                d = to_utc(it.get("date"))
                if not d or d < cut or d > now + timedelta(hours=1): continue
                title = clean(it.get("title"), 300); desc = clean(it.get("desc"), 320)
                src, lab, gr = name, label, grade
                if name == "GN":
                    src = it.get("src") or (title.rsplit(" - ", 1)[-1] if " - " in title else "Google News")
                    if title.endswith(" - " + src): title = title[: -len(src) - 3]
                    desc = ""
                    gr = RELIABLE.get(src, "C3"); lab = "state" if src in STATE else "aggregator"
                    src = src + " (via Google News)"
                if not title or AR.search(title) or NOISE.search(title) or not KW.search(title + " " + desc): continue
                text = title + " " + desc
                tg = classify(text, TAGS, "Diplomacy")
                items.append({"t": d.strftime("%Y-%m-%dT%H:%M:%SZ"), "title": title, "source": src, "label": lab,
                              "url": it.get("link", ""), "theatre": classify(text, THEATRES, "gulf"), "tag": tg,
                              "weight": 2 if (tg == "Conflict" and gr and gr[0] in "AB") else 1, "summary": desc,
                              "grade": gr or "C3", "alsoReportedBy": [], "auto": True})
    return items

def merge(new, old, now):
    cut = now - timedelta(hours=KEEP_HOURS)
    byurl = {}
    for x in old + new:
        if x.get("url", "").startswith("https://") and to_utc(x["t"]) and to_utc(x["t"]) >= cut: byurl[x["url"]] = x
    rank = lambda x: (x["grade"] or "F6")
    out = []
    for x in sorted(byurl.values(), key=lambda x: x["t"], reverse=True):
        A = toks(x["title"]); dup = None
        for y in out:
            B = toks(y["title"]); inter = len(A & B)
            if inter >= 3 and inter / (len(A | B) or 1) >= 0.5: dup = y; break
        if dup is None: out.append(dict(x, alsoReportedBy=list(x.get("alsoReportedBy", []))))
        else:
            base = dup["source"].replace(" (via Google News)", ""); other = x["source"].replace(" (via Google News)", "")
            if rank(x) < rank(dup):  # keep the better-graded copy as lead
                dup.update({k: x[k] for k in ("title", "source", "label", "url", "grade", "summary")}); other = base
            if other not in dup["alsoReportedBy"] and other != dup["source"]: dup["alsoReportedBy"].append(other)
    capped, per = [], {}
    for x in out:
        k = x["source"]; per[k] = per.get(k, 0) + 1
        if per[k] <= PER_SOURCE: capped.append(x)
    return capped[:MAX_ITEMS]

def refresh_tv(now):
    try: tv = json.load(open(TV_OUT))
    except Exception: tv = {"channels": {}}
    last = tv.get("updated")
    if last and (now - to_utc(last)) < timedelta(hours=24) and tv.get("channels"): return False
    handles = {"Al Jazeera English": "aljazeeraenglish", "Al Jazeera Arabic": "aljazeera", "Al Arabiya": "AlArabiya",
               "Sky News Arabia": "skynewsarabia", "Asharq News": "asharqnews", "BBC News Arabic": "BBCNewsArabic",
               "DW News": "dwnews", "TRT World": "trtworld", "Bloomberg TV": "markets", "Sky News": "SkyNews", "CNBC Arabia": "CNBCArabia"}
    ch = dict(tv.get("channels", {}))
    for name, h in handles.items():
        try:
            s = fetch(f"https://www.youtube.com/@{h}", 20).decode("utf8", "replace")
            m = (re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', s)
                 or re.search(r'"externalId":"(UC[\w-]{22})"', s) or re.search(r'<meta itemprop="identifier" content="(UC[\w-]{22})"', s))
            if m: ch[name] = {"channel": m.group(1), "handle": h}
        except Exception as e:
            print("tv lookup failed:", name, repr(e)[:80], file=sys.stderr)
    json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "channels": ch}, open(TV_OUT, "w"), indent=1)
    return True

def main():
    now = datetime.now(timezone.utc)
    try: old = json.load(open(FEED_OUT)).get("items", [])
    except Exception: old = []
    new = collect(now)
    items = merge(new, old, now)
    if len(new) == 0 and old:
        print("no feed returned items; keeping previous file"); return
    json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "count": len(items), "items": items},
              open(FEED_OUT, "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"feed: {len(new)} fresh, {len(items)} kept")
    print("tv refreshed" if refresh_tv(now) else "tv unchanged")

if __name__ == "__main__":
    main()
