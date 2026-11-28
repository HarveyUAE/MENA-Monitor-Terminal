#!/usr/bin/env python3
"""Collect MENA headlines from public RSS feeds into data/feed.json (run every 15 minutes by GitHub Actions).
Also refreshes data/tv.json (YouTube channel ids and active live video ids for the live TV wall).
Standard library only. Usage: python scripts/fetch_feeds.py"""
import argparse, gzip, html, json, os, re, sys, urllib.request, zlib
import xml.etree.ElementTree as ET
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FEED_OUT = os.path.join(ROOT, "data", "feed.json")
TV_OUT = os.path.join(ROOT, "data", "tv.json")
UA = "Mozilla/5.0 (compatible; MENARiskTerminal/1.0; +https://github.com)"
KEEP_HOURS = 72
MAX_ITEMS = 350
PER_SOURCE = 30
MAX_GN_C3 = 60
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
    ("France 24", "https://www.france24.com/en/middle-east/rss", "global", "B2"),
    ("Semafor", "https://www.semafor.com/rss.xml", "global", "B3"),
    ("Al-Monitor", "https://www.al-monitor.com/rss", "regional", "B3"),
    ("Al Jazeera English", "https://www.aljazeera.com/xml/rss/all.xml", "regional", "B3"),
    ("Amwaj.media", "https://amwaj.media/rss", "regional", "B3"),
    ("The New Arab", "https://www.newarab.com/rss", "regional", "C3"),
    ("Radio Dabanga", "https://www.dabangasudan.org/en/feed", "regional", "B3"),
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
    ("gCaptain", "https://gcaptain.com/feed/", "business", "B3"),
    ("Maritime Executive", "https://maritime-executive.com/articles.rss", "business", "B3"),
    ("Middle East Eye", "https://www.middleeasteye.net/rss", "partisan", "C3"),
    ("Iran International", "https://www.iranintl.com/en/feed", "partisan", "C3"),
    ("GN", G + "site:reuters.com+(Iran+OR+Hormuz+OR+Houthi+OR+Gulf+OR+Saudi+OR+Kuwait+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:apnews.com+(Iran+OR+Hormuz+OR+Houthi+OR+Kuwait+OR+Saudi+OR+Israel)+when:1d", "aggregator", None),
    ("GN", G + "site:english.aawsat.com+when:1d", "aggregator", None),
    ("GN", G + "site:arabnews.com+when:1d", "aggregator", None),
    ("GN", G + "site:lloydslist.com+when:2d", "aggregator", None),
    ("GN", G + "site:spglobal.com+(oil+OR+Hormuz+OR+OPEC+OR+LNG)+when:2d", "aggregator", None),
    ("GN", G + "site:mees.com+when:7d", "aggregator", None),
    ("GN", G + "site:middleeasteye.net+when:1d", "aggregator", None),
    ("GN", G + "(Lebanon+OR+Syria+OR+Hezbollah+OR+Gaza)+when:1d", "aggregator", None),
    ("GN", G + "(Sudan+OR+Libya+OR+Iraq+oil)+when:1d", "aggregator", None),
]
# Headline-only Google News index links to Tier-1 outlets inherit B reliability but are credibility-capped at 3 (B3).
RELIABLE = {
    "Reuters": "B3", "AP News": "B3", "Associated Press": "B3",
    "Lloyd's List": "B3", "S&P Global": "B3", "Bloomberg": "B3", "Bloomberg.com": "B3",
    "Asharq Al-Awsat": "B3", "ASHARQ AL-AWSAT English": "B3", "Arab News": "B3",
    "The National": "B3", "Al-Monitor": "B3", "MEES": "B3",
    "The Times of Israel": "B3", "Times of Israel": "B3",
}
SRC_ALIAS = {
    "Crude Oil Prices Today | OilPrice.com": "OilPrice",
    "www.thenationalnews.com": "The National",
    "Al Jazeera": "Al Jazeera English",
    "www.mees.com": "MEES",
    "ASHARQ AL-AWSAT English": "Asharq Al-Awsat",
    "Times of Israel": "The Times of Israel",
    "Associated Press": "AP News",
    "Bloomberg.com": "Bloomberg",
    "Fana News -": "Fana News",
}
STATE = {
    "Tehran Times", "Press TV", "PressTV", "IRNA", "Tasnim News Agency",
    "Fars News Agency", "وكالة الأنباء السعودية", "Saudi Press Agency",
}
PARTISAN = {"Middle East Eye", "Iran International", "thecradle.co"}
LOCAL_GENERAL = {"Gulf News", "The National", "Daily News Egypt", "Arabian Business"}

BLOCKED_SRC = re.compile(
    r"\b(Facebook|Instagram|TikTok|YouTube|Reddit|Pinterest|MSN|Yahoo|AOL|Barchart\.com|KRDO|NL Times|Muslim Network TV|Vietnam\.vn|Daily Sun|livetube\.tv|debuglies\.com|Cineuropa|Kursiv Media|WGAL|ABC27)\b|巴士的報|联合早报",
    re.I,
)
KW = re.compile(
    r"\b(Iran|Iranian|Tehran|Hormuz|Houthi|Yemen|Red Sea|Saudi|Riyadh|Aramco|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|Qatar|QatarEnergy|Doha|Kuwait|Oman|Bahrain|Gulf|GCC|Egypt|Cairo|Suez|Misr|EGX|EGP|CBE|TASI|ADX|DFM|SAMA|QCB|CBUAE|SABIC|Israel|Gaza|Lebanon|Hezbollah|Syria|Iraq|Baghdad|Kurd\w*|Turkey|Turkish|Erdogan|Libya|Sudan|Jordan|OPEC|Brent|LNG|tanker|PIF|Tadawul|sukuk|Morocco|Algeria|Tunisia|Somalia|Somaliland|Ethiopia|Eritrea|Djibouti|Mideast|Middle East|CENTCOM|UKMTO|blockade)\b",
    re.I,
)
RISK_KW = re.compile(
    r"\b(strike\w*|attack\w*|missile\w*|drone\w*|killed|killing|war\b|military|clash\w*|troops|bomb\w*|raid\w*|nuclear|IRGC|Houthi\w*|Hezbollah|Hamas|RSF|IDF|CENTCOM|UKMTO|UNIFIL|ceasefire|truce|talks|summit|negotiat\w*|envoy|mediat\w*|diplomat\w*|minister\w*|president|king|crown prince|parliament|cabinet|election\w*|sanction\w*|OFAC|blockade|tariff\w*|embargo|Treasury|designat\w*|tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|maritime|container\w*|Hormuz|Bab el-Mandeb|Red Sea|Suez|\boil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|Aramco|ADNOC|Sonatrach|pipeline\w*|stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|central bank|econom\w*|GDP|inflation|currency|devaluat\w*|peg|reserves|deficit|debt|CDS|rating\w*|Moody|Fitch|S&P|IMF|World Bank|invest\w*|fund\w*|SWF|PIF|Mubadala|ADIA|ADQ|QIA|KIA|market\w*|budget|fiscal|deal\w*|billion|million|export\w*|import\w*|trade|security|intelligence|espionage|spy|cyber|arrest\w*|court|crackdown|smuggl\w*|protest\w*|unrest|refugee\w*|aid|famine|hunger|water|dam|GERD)\b",
    re.I,
)
AR = re.compile(r"[؀-ۿ]")
NOISE = re.compile(
    r"boat show|air ?show|award|festival|celebrat|fashion|recipe|football|soccer|cricket|tennis|golf|basketball|\bFIBA\b|\bNBA\b|Gilas|halftime|playoffs|tournament|championship|World Cup qualifier|Formula 1|\bF1\b|Grand Prix|concert|film|movie|cinema|theatre review|movie review|film review|^Review:|Sherlock Holmes|mahjong|luxury|villa|penthouse|restaurant|Black Friday|White Friday|\bsale\b|discount|wedding|horoscope|weather|lifestyle|celebrity|influencer|tourism campaign|perfume|real estate launch|property launch|lottery|raffle|black-point|safe driving|smoke-free|yacht|f-bomb|entertainer|visits .{0,40}(show|exhibition|stand|pavilion)",
    re.I,
)

THEATRES = [
    ("hormuz", r"\b(Hormuz|UKMTO|JMIC|Khasab|Fujairah|Ras Laffan|Strait of Hormuz)\b"),
    ("redsea", r"\b(Houthi\w*|Ansar Allah|Red Sea|Bab el-Mandeb|Bab al-Mandab|Yemen\w*|Sanaa|Jazan|Yanbu|Aden|Suez)\b"),
    ("opec", r"\b(OPEC\+?|Brent|oil quota|production ceiling|output cut|crude price|oil price|Aramco OSP)\b"),
    ("iran", r"\b(Iran\w*|Tehran|IRGC|Khamenei|Araghchi|Pezeshkian|Isfahan|Natanz|Fordow|nuclear)\b"),
    ("levant", r"\b(Israel\w*|Gaza|West Bank|Netanyahu|Jerusalem|IDF|Knesset|Jordan\w*|Amman|Hamas|Palestin\w*)\b"),
    ("lebanon", r"\b(Lebanon|Lebanese|Hezbollah|Beirut|UNIFIL|Litani)\b"),
    ("syria", r"\b(Syria\w*|Damascus|Aleppo|Idlib|Latakia|Golan)\b"),
    ("iraq", r"\b(Iraq\w*|Baghdad|Kurd\w*|Erbil|Basra|Kirkuk)\b"),
    ("sudan", r"\b(Sudan\w*|Khartoum|RSF|SAF|Darfur|El Fasher|Port Sudan)\b"),
    ("turkey", r"\b(Turkey|Turkish|T[uü]rkiye|Erdogan|Ankara|PKK|lira)\b"),
    ("horn", r"\b(Somalia|Somaliland|Ethiopia\w*|Eritrea\w*|Djibouti|Addis Ababa|Mogadishu)\b"),
    ("libya", r"\b(Libya\w*|Tripoli|Benghazi|Haftar|NOC)\b"),
    ("nile", r"\b(Egypt\w*|Cairo|Nile|GERD|Aswan|Egyptian pound)\b"),
    ("maghreb", r"\b(Morocco|Moroccan|Algeria\w*|Tunisia\w*|Western Sahara|Rabat|Algiers|Tunis|Sonatrach|Polisario)\b"),
    ("eastmed", r"\b(Cyprus|Eastern Mediterranean|Leviathan|Tamar|Karish|EastMed)\b"),
    ("gulf", r"\b(Saudi|Riyadh|Aramco|PIF|Tadawul|UAE|Emirat\w*|Dubai|Abu Dhabi|ADNOC|ADX|DFM|Mubadala|ADIA|ADQ|Qatar\w*|Doha|QIA|Kuwait\w*|Oman\w*|Muscat|Duqm|Bahrain\w*|Manama|GCC|sukuk|Gulf)\b"),
]
TAGS = [
    ("Conflict", r"\b(strike\w*|attack\w*|missile\w*|drone\w*|kill\w*|war\b|military|clash\w*|troops|bomb\w*|raid\w*|IDF|IRGC|UNIFIL|peacekeeper\w*|disarm\w*|casualt\w*|hostage\w*|intercept\w*|shelling|airspace|spy|espionage|navy|armed|fighter\w*|insurgent\w*|smuggl\w*|famine|hunger)\b"),
    ("Shipping", r"\b(tanker\w*|shipping|vessel\w*|freight|port\b|ports\b|ships?\b|maritime|container\w*|transit\w*|rerout\w*|war-risk|convoy|escort)\b"),
    ("Sanctions", r"\b(sanction\w*|OFAC|blockade|Treasury|designat\w*|embargo|export control\w*|blacklist\w*|asset freeze)\b"),
    ("Energy", r"\b(oil\b|gas\b|LNG|refiner\w*|OPEC\+?|crude|Brent|Aramco|ADNOC|Sonatrach|pipeline\w*|energy|petrochemical\w*|barrels|mb/d|quota)\b"),
    ("Markets", r"\b(stock\w*|bond\w*|sukuk|IPO\w*|bank\w*|econom\w*|GDP|inflation|currency|devaluat\w*|reserves|deficit|debt|CDS|rating\w*|IMF|invest\w*|fund\w*|SWF|PIF|Mubadala|ADIA|QIA|Tadawul|ADX|DFM|market\w*|budget|fiscal|deal\w*|billion|million)\b"),
    ("Diplomacy", r"\b(talks|ceasefire|minister\w*|summit|negotiat\w*|envoy|mediat\w*|truce|diplomat\w*|embassy|ambassador|treaty|accord|UN\b|United Nations|coalition|election\w*|parliament|court|ruling)\b"),
]


def fetch(url, timeout=25):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept-Encoding": "gzip, deflate",
            "Accept-Language": "en-US,en;q=0.9",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(8_000_000)
        enc = r.headers.get("Content-Encoding", "")
    if enc == "gzip":
        data = gzip.decompress(data)
    elif enc == "deflate":
        data = zlib.decompress(data)
    return data


def tag(e):
    return e.split("}", 1)[-1]


def parse(data):
    root = ET.fromstring(data)
    out = []
    for it in root.iter():
        t = tag(it.tag)
        if t not in ("item", "entry"):
            continue
        d = {}
        for c in it:
            ct = tag(c.tag)
            if ct == "title":
                d["title"] = "".join(c.itertext()).strip()
            elif ct == "link":
                if c.get("rel") != "self":
                    d.setdefault("link", (c.text or "").strip() or c.get("href", ""))
            elif ct in ("pubDate", "date", "published", "updated"):
                d.setdefault("date", (c.text or "").strip())
            elif ct in ("description", "summary"):
                val = "".join(c.itertext()).strip()
                if val:
                    d.setdefault("desc", val)
            elif ct == "encoded" or c.tag in ("{http://www.w3.org/2005/Atom}content", "content"):
                val = "".join(c.itertext()).strip()
                if val:
                    d.setdefault("content", val)
            elif ct == "source":
                d["src"] = (c.text or "").strip()
        if not d.get("desc") and d.get("content"):
            d["desc"] = d["content"]
        out.append(d)
    return out


def to_utc(s):
    if not s:
        return None
    try:
        d = parsedate_to_datetime(s)
    except Exception:
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
        except Exception:
            return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def clean(s, n, ellipsis=False):
    s = html.unescape(re.sub(r"<[^>]+>", " ", s or ""))
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) <= n:
        return s
    if not ellipsis:
        return s[:n]
    cut = s[: n - 1]
    if " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:-") + "…"


def clean_summary(raw, title, n=300):
    s = clean(raw, 1200)
    if not s:
        return ""
    if title and s.lower().startswith(title.lower()):
        s = s[len(title) :].lstrip(" :-–—")
    s = re.sub(
        r"^Submitted by [^0-9]+ on (?:Mon|Tue|Wed|Thu|Fri|Sat|Sun),\s*\d{2}/\d{2}/\d{4}\s*-\s*\d{2}:\d{2}\s*",
        "",
        s,
        flags=re.I,
    )
    s = re.sub(
        r"^(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),\s+[A-Z][a-z]+\s+\d{1,2},\s+\d{4}\s*",
        "",
        s,
    )
    if title and s.lower().startswith(title.lower()):
        s = s[len(title) :].lstrip(" :-–—")
    return clean(s, n, ellipsis=True)


def norm_src(src):
    s = (src or "").strip()
    return SRC_ALIAS.get(s, s)


def classify_scored(title, desc, rules, default):
    """Score rules with 3x weight on headline matches and 1x on description matches."""
    best, best_score = default, 0
    for name, rx in rules:
        score = 3 * len(re.findall(rx, title, re.I)) + len(re.findall(rx, desc, re.I))
        if score > best_score:
            best, best_score = name, score
    return best


def get(f):
    try:
        return f, parse(fetch(f[1]))
    except Exception as e:
        print("feed failed:", f[0], f[1][:60], repr(e)[:80], file=sys.stderr)
        return f, None


def collect(now):
    cut = now - timedelta(hours=KEEP_HOURS)
    items, reachable = [], 0
    with ThreadPoolExecutor(12) as ex:
        for (name, url, label, grade), entries in ex.map(get, FEEDS):
            if entries is None:
                continue
            reachable += 1
            for it in entries:
                d = to_utc(it.get("date"))
                if not d or d < cut or d > now + timedelta(hours=1):
                    continue
                title = clean(it.get("title"), 300)
                desc = clean_summary(it.get("desc"), title, 300)
                src, lab, gr = name, label, grade
                if name == "GN":
                    raw_src = it.get("src") or (title.rsplit(" - ", 1)[-1] if " - " in title else "Google News")
                    if title.endswith(" - " + raw_src):
                        title = title[: -len(raw_src) - 3]
                    src_base = norm_src(raw_src)
                    if BLOCKED_SRC.search(src_base):
                        continue
                    desc = ""
                    gr = RELIABLE.get(src_base, "C3")
                    lab = "state" if src_base in STATE else "partisan" if src_base in PARTISAN else "aggregator"
                    src = src_base + " (via Google News)"
                text = title + " " + desc
                if not title or AR.search(title) or NOISE.search(title) or not KW.search(text):
                    continue
                if name in LOCAL_GENERAL and not RISK_KW.search(text):
                    continue
                if not RISK_KW.search(text):
                    continue
                tg = classify_scored(title, desc, TAGS, "Diplomacy")
                th = classify_scored(title, desc, THEATRES, "gulf")
                items.append({
                    "t": iso(d),
                    "publishedAt": iso(d),
                    "title": title,
                    "source": src,
                    "label": lab,
                    "url": it.get("link", ""),
                    "theatre": th,
                    "tag": tg,
                    "weight": 2 if (tg == "Conflict" and gr and gr[0] in "AB") else 1,
                    "summary": desc,
                    "grade": gr or "C3",
                    "alsoReportedBy": [],
                    "reportingOrigin": reporting_origin(src, it.get("desc") or ""),
                    "auto": True,
                })
    return items, reachable


def _sanitize_also(lst, lead_base):
    out = []
    for raw in lst or []:
        s = norm_src(str(raw).replace(" (via Google News)", ""))
        if s and s != lead_base and not BLOCKED_SRC.search(s) and s not in out:
            out.append(s)
    return out


def canonical_url(value):
    try:
        url = urlsplit(value)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            return ""
        query = urlencode([(k, v) for k, v in parse_qsl(url.query, keep_blank_values=True)
                           if not k.lower().startswith(("utm_", "at_"))])
        return urlunsplit((url.scheme, url.netloc.lower(), url.path, query, ""))
    except (TypeError, ValueError):
        return ""


def reporting_origin(source, desc):
    name = source.replace(" (via Google News)", "")
    if name in {"AP News", "Associated Press"}:
        return "Associated Press"
    for wire in ("Reuters", "Associated Press", "AFP"):
        # A credit in the lead signals syndication. A later quote of another outlet
        # does not establish which newsroom produced the story.
        if name == wire or re.search(r"\(" + wire + r"\)\s*[-–—]|^\s*(?:by )?" + wire + r"\b", clean(desc, 240), re.I):
            return wire
    return ""


def merge(new, old, now):
    cut = now - timedelta(hours=KEEP_HOURS)
    byurl = {}
    for raw in old + new:
        url = canonical_url(raw.get("url", ""))
        d = to_utc(raw.get("publishedAt") or raw.get("t"))
        if not url or not d or d < cut or d > now + timedelta(hours=1):
            continue
        title = clean(raw.get("title"), 300)
        raw_source = raw.get("source", "")
        is_gn = raw_source.endswith(" (via Google News)")
        src_base = norm_src(raw_source[: -len(" (via Google News)")] if is_gn else raw_source)
        if not title or AR.search(title) or BLOCKED_SRC.search(src_base) or NOISE.search(title):
            continue
        desc = "" if is_gn else clean_summary(raw.get("summary"), title, 300)
        text = title + " " + desc
        if not KW.search(text) or not RISK_KW.search(text):
            continue
        tg = classify_scored(title, desc, TAGS, "Diplomacy")
        th = classify_scored(title, desc, THEATRES, "gulf")
        if is_gn:
            gr = RELIABLE.get(src_base, "C3")
            lab = "state" if src_base in STATE else "partisan" if src_base in PARTISAN else "aggregator"
            src = src_base + " (via Google News)"
        else:
            gr = raw.get("grade") or "C3"
            lab = "state" if src_base in STATE else "partisan" if src_base in PARTISAN else (raw.get("label") or "regional")
            src = src_base
        x = dict(raw)
        x.update({
            "title": title,
            "t": iso(d),
            "source": src,
            "label": lab,
            "theatre": th,
            "tag": tg,
            "summary": desc,
            "grade": gr,
            "weight": 2 if (tg == "Conflict" and gr and gr[0] in "AB") else 1,
            "alsoReportedBy": _sanitize_also(raw.get("alsoReportedBy"), src_base),
        })
        byurl[url] = x
    # Keep each article intact. The event view can group reports without
    # overwriting publication dates or discarding the original URLs.
    out = sorted(byurl.values(), key=lambda x: x["t"], reverse=True)
    capped, per, gn_c3 = [], {}, 0
    for x in out:
        if x.get("source", "").endswith(" (via Google News)") and x.get("grade") == "C3":
            if gn_c3 >= MAX_GN_C3:
                continue
            gn_c3 += 1
        k = x["source"]
        per[k] = per.get(k, 0) + 1
        if per[k] <= PER_SOURCE:
            capped.append(x)
    return capped[:MAX_ITEMS]


DIRECT_HLS = {
    "Al Jazeera English": "https://live-hls-apps-aje-fa.getaj.net/AJE/index.m3u8",
    "Al Jazeera Arabic": "https://live-hls-web-aja.getaj.net/AJA/index.m3u8",
    "Al Arabiya": "https://shls-live-enc.edgenextcdn.net/out/v1/f5f319206ed740f9a831f2097c2ead23/index.m3u8",
    "Sky News Arabia": "https://live-stream.skynewsarabia.com/c-horizontal-channel/horizontal-stream/index.m3u8",
    "Asharq News": "https://shd-gcp-live.edgenextcdn.net/live/bitmovin-asharq/10ae30c64e21402c8116a7fb1e5aa789/index.m3u8",
    "i24NEWS English": "https://i24newsenglish-cdn.encoders.immergo.tv/master.m3u8",
    "BBC News Arabic": "https://vs-hls-pushb-ww-live.akamaized.net/x=4/i=urn:bbc:pips:service:bbc_arabic_tv/pc_hd_abr_v2.m3u8",
    "France 24 English": "https://live.france24.com/hls/live/2037218-b/F24_EN_HI_HLS/master_5000.m3u8",
    "DW News": "https://dwamdstream102.akamaized.net/hls/live/2015525/dwstream102/index.m3u8",
    "TRT World": "https://tv-trtworld.medya.trt.com.tr/master.m3u8",
    "Bloomberg TV": "https://www.bloomberg.com/media-manifest/streams/eu.m3u8",
    "Sky News": "https://linear901-oo-hls0-prd-gtm.delivery.skycdp.com/17501/sde-fast-skynews/master.m3u8",
    "CNBC Arabia": "https://cnbc-live.akamaized.net/cnbc/master.m3u8",
}


def refresh_tv(now):
    try:
        tv = json.load(open(TV_OUT))
    except Exception:
        tv = {"channels": {}}
    handles = {
        "Al Jazeera English": "aljazeeraenglish",
        "Al Jazeera Arabic": "aljazeera",
        "Al Arabiya": "AlArabiya",
        "Sky News Arabia": "skynewsarabia",
        "Asharq News": "asharqnews",
        "i24NEWS English": "i24NEWS_EN",
        "BBC News Arabic": "BBCNewsArabic",
        "France 24 English": "France24_en",
        "DW News": "dwnews",
        "TRT World": "trtworld",
        "Bloomberg TV": "markets",
        "Sky News": "SkyNews",
        "CNBC Arabia": "CNBCArabia",
    }
    prev_ch = tv.get("channels", {})
    last = tv.get("updated")
    all_present = all(name in prev_ch for name in handles)
    all_hls = all(prev_ch.get(name, {}).get("hls") == DIRECT_HLS.get(name) for name in handles)
    if last and to_utc(last) and (now - to_utc(last)) < timedelta(hours=2) and all_present and all_hls:
        return False
    ch = dict(prev_ch)
    for name, h in handles.items():
        hls_url = DIRECT_HLS.get(name)
        existing = ch.get(name, {})
        try:
            try:
                s = fetch(f"https://www.youtube.com/@{h}/live", 20).decode("utf8", "replace")
            except Exception:
                s = fetch(f"https://www.youtube.com/@{h}", 20).decode("utf8", "replace")
            m = (
                re.search(r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[\w-]{22})"', s)
                or re.search(r'"channelId":"(UC[\w-]{22})"', s)
                or re.search(r'"externalId":"(UC[\w-]{22})"', s)
                or re.search(r'<meta itemprop="identifier" content="(UC[\w-]{22})"', s)
            )
            vid = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', s)
            is_live = bool(re.search(r'"isLive":true', s))
            if m:
                entry = {"channel": m.group(1), "handle": h}
                if vid and is_live:
                    entry["video"] = vid.group(1)
                if hls_url:
                    entry["hls"] = hls_url
                ch[name] = entry
            elif hls_url and existing:
                entry = dict(existing)
                entry["hls"] = hls_url
                ch[name] = entry
        except Exception as e:
            print("tv lookup failed:", name, repr(e)[:80], file=sys.stderr)
            if hls_url and existing:
                entry = dict(existing)
                entry["hls"] = hls_url
                ch[name] = entry
    if ch == prev_ch and os.path.exists(TV_OUT):
        return False
    json.dump({"updated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "channels": ch}, open(TV_OUT, "w"), indent=1)
    return True


def iso(now):
    return now.strftime("%Y-%m-%dT%H:%M:%SZ")


def refresh_headlines():
    try:
        with open(FEED_OUT, encoding="utf8") as f:
            previous = json.load(f)
    except (OSError, ValueError):
        previous = {}
    now = datetime.now(timezone.utc)
    old = previous.get("items", [])
    new, reachable = collect(now)
    items = merge(new, old, now) if reachable else old
    checked = iso(datetime.now(timezone.utc))
    # A failed or heavily degraded pass should not reset the wire's freshness clock.
    healthy = reachable * 2 >= len(FEEDS)
    feed = {
        "updated": checked if items != old else previous.get("updated"),
        "checkedAt": checked,
        "lastSuccessfulCheck": checked if healthy else previous.get("lastSuccessfulCheck", previous.get("updated")),
        "sources": {"reachable": reachable, "configured": len(FEEDS)},
        "count": len(items),
        "items": items,
    }
    with open(FEED_OUT, "w", encoding="utf8") as f:
        json.dump(feed, f, ensure_ascii=False, separators=(",", ":"))
    print(f"feed: {reachable}/{len(FEEDS)} sources reachable, {len(new)} candidates, {len(items)} kept")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--headlines-only", action="store_true")
    mode.add_argument("--tv-only", action="store_true")
    args = parser.parse_args()
    if not args.tv_only:
        refresh_headlines()
    if not args.headlines_only:
        print("tv refreshed" if refresh_tv(datetime.now(timezone.utc)) else "tv unchanged")


if __name__ == "__main__":
    main()
