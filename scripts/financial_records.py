"""Direct issuer listings for country research. Keep them separate from the news wire."""
import html
import json
import re
import ssl
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import NamedTuple
from xml.etree import ElementTree
from zoneinfo import ZoneInfo

import boi_detail
import tcmb_detail
import safe_http
from ai_drafts import iso, parse_time
from aramco_releases import parse_aramco
from atomic_io import write_json
from boi_releases import parse_boi
from fetch_feeds import held_news_urls, news_url_allowed
from gulf_releases import parse_cbk, parse_ndmc


class Listing(NamedTuple):
    country: str
    publisher: str
    url: str
    prefix: str
    kind: str = "release"


AE = "https://centralbank.ae/en/"
BH = "https://www.cbb.gov.bh/media-center/"
IL = "https://www.boi.org.il/en/communication-and-publications/press-releases/"
KW = "https://www.cbk.gov.kw/en/cbk-news/announcements-and-press-releases/press-releases"
SA = "https://www.ndmc.gov.sa/en/"
ENERGY = "https://www.aramco.com/en/news-media/news"
TR = "https://www.tcmb.gov.tr/wps/wcm/connect/"
RSS = TR + "EN/TCMB+EN/Bottom+Menu/Other/RSS/"
MENU = TR + "en/tcmb+en/main+menu/"
CBRT = "Central Bank of the Republic of Türkiye"
CBUAE = "Central Bank of the UAE"
SOURCES = {
    "ae-news": Listing("AE", CBUAE, AE + "rss-feed/news-and-insights/",
                       AE + "news-and-publications/news-and-insights/"),
    "ae-publications": Listing("AE", CBUAE, AE + "rss-feed/publications-rss-feed/",
                               AE + "news-and-publications/publications/", "statistics"),
    "bh": Listing("BH", "Central Bank of Bahrain", BH + "feed/", BH),
    "kw": Listing("KW", "Central Bank of Kuwait", KW, KW + "/"),
    "sa": Listing("SA", "National Debt Management Center", SA + "news-and-press-releases", SA + "w/"),
    "il": Listing("IL", "Bank of Israel", IL, IL),
    "tr-data": Listing("TR", CBRT, RSS + "Data", MENU + "statistics/", "statistics"),
    "tr-press": Listing("TR", CBRT, RSS + "Press+Releases", MENU + "announcements/press+releases/"),
    "sa-energy": Listing("SA", "Saudi Aramco", ENERGY, ENERGY + "/", "company"),
}
PARSERS = {"il": parse_boi, "sa": parse_ndmc, "kw": parse_cbk, "sa-energy": parse_aramco}
COUNTRY = {"AE": "UAE", "BH": "Bahrain", "KW": "Kuwait", "IL": "Israel", "SA": "Saudi Arabia", "TR": "Türkiye"}
TOPIC = re.compile(r"\b(?:monetary|foreign (?:exchange|currency)|reserves?|inflation|policy rate|discount rate|"
                   r"interest (?:and profit )?rates?|base rate|repo rate|sukuk|treasury|bonds?|debt|credit|lending|banking statistics|"
                   r"financial stability|balance of payments|economic (?:review|bulletin|forecast|outlook)|"
                   r"bank loans?|liquidity|oil|gas|refinery|production|crude|energy)\b", re.I)
PATH = Path(__file__).resolve().parents[1] / "data" / "financial-records.json"


def xml_rows(key, body):
    text = body.decode("utf-8-sig")
    if "<!DOCTYPE" in text:
        raise ValueError("Unexpected document type")
    root = ElementTree.fromstring(text)
    atom = key.startswith("tr-")
    for item in root.findall("{*}entry" if atom else "./channel/item"):
        title = item.findtext("{*}title") or ""
        summary = ""
        try:
            if atom:
                link = item.find("{*}link").get("href", "")
                link = re.sub("^http://", "https://", link)
                stamp = datetime.strptime(item.findtext("{*}published").strip(), "%b %d, %Y, %I:%M:%S %p")
                date = iso(stamp.replace(tzinfo=ZoneInfo("Europe/Istanbul")))
            else:
                link = (item.findtext("link") or "").strip()
                raw = item.findtext("pubDate").strip()
                if key == "bh":
                    stamp = parsedate_to_datetime(raw)
                    if not stamp.tzinfo:
                        continue
                    date = iso(stamp)
                    excerpt = html.unescape(item.findtext("description") or "")
                    sentence = re.match(r".{1,399}?[.!?](?=\s|$)", re.sub("<[^>]*>", "", excerpt).strip())
                    if sentence:
                        summary = sentence[0]
                else:
                    date = datetime.strptime(raw, "%d %B %Y").date().isoformat()
        except (ValueError, AttributeError, OverflowError):
            continue
        yield title, link, date, summary


def normalize(key, title, url, date, summary, now):
    spec = SOURCES[key]
    if not all(isinstance(v, str) for v in (title, url, date, summary)):
        return
    title = " ".join(title.split())
    stamp = parse_time(date)
    path = url.removeprefix(spec.prefix)
    if (not stamp or stamp > now or date not in (iso(stamp), stamp.date().isoformat())
            or not 8 <= len(title) <= 450 or not url.startswith(spec.prefix)
            or not re.fullmatch(r"[A-Za-z0-9+_./-]{1,600}", path)
            or any(p in ("", ".", "..") for p in path.rstrip("/").split("/"))
            or path.rstrip("/") == "feed"):
        return
    return dict(sourceId=key, country=spec.country, title=title, url=url, publishedAt=date,
                summary=" ".join(summary.split())[:400], kind=spec.kind)


def failure_code(error):
    # Report the type only. Never put source content or URLs in workflow logs.
    if isinstance(error, urllib.error.HTTPError):
        return f"HTTP {error.code}"
    reason = getattr(error, "reason", error)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return f"certificate validation {reason.verify_code}"
    return type(reason).__name__


def fetch_listing(url):
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; MENA Monitor Terminal)"})
    with safe_http.open_url(request, timeout=10) as response:
        if response.geturl() != url or response.status != 200:
            raise ValueError("Unexpected listing")
        body = safe_http.read_capped(response, 3_000_000)
        return safe_http.bounded_decompress(body, response.headers.get("Content-Encoding", "").lower(), 4_000_000)


def read(path):
    try:
        doc = json.loads(path.read_text(encoding="utf8"))
        if isinstance(doc, dict) and doc.get("version") == 1 and all(
                isinstance(doc.get(k), list) and all(isinstance(r, dict) for r in doc[k]) for k in ("sources", "records")):
            return doc
    except (OSError, ValueError):
        pass
    return {}


def unique(rows):
    by_url = {}
    for row in rows:
        if row and by_url.setdefault(row["url"], row) != row:
            by_url[row["url"]] = None
    return [r for r in by_url.values() if r]


def enrich(key, rows, fetch, holds):
    # A missing or revised document must leave a notice, never a guessed observation.
    for row in rows[:12]:
        title, date = row["title"], row["publishedAt"]
        if not allowed(row, holds):
            continue
        try:
            if key == "il" and title.startswith("Foreign Exchange Reserves at the Bank of Israel,"):
                row["summary"] = boi_detail.extract(title, date, fetch(row["url"]))
            if key == "tr-data" and tcmb_detail.series(title, date)[0]:
                row["summary"] = tcmb_detail.extract(title, date, fetch(row["url"]), fetch)
        except Exception as error:
            print(f"{key} detail unavailable ({failure_code(error)})")


def cached(doc, key, now):
    for row in doc.get("records", []):
        if row.get("sourceId") == key and row.get("country") == SOURCES[key].country:
            yield normalize(key, row.get("title"), row.get("url"), row.get("publishedAt"), row.get("summary", ""), now)


def allowed(row, holds):
    title = COUNTRY[row["country"]] + " · " + row["title"]
    return news_url_allowed(row, holds) and news_url_allowed(dict(row, title=title), holds)


def relevant(title):
    return TOPIC.search(title) and not re.search(r"\b(?:participates?|hosts?|attends?|workshop|conference)\b", title, re.I)


def collect(previous, now, holds, fetch=fetch_listing):
    def one(key):
        spec = SOURCES[key]
        old = next((r for r in previous.get("sources", []) if r.get("id") == key), {})
        success = parse_time(old.get("lastSuccessAt"))
        if success and success > now:
            success = None
        checked = parse_time(old.get("checkedAt"))
        rows = unique(cached(previous, key, now))
        status = "retained" if success else "unavailable"
        if checked and now - timedelta(hours=6) < checked <= now:
            if success == checked and old.get("status") == "ok":
                status = "ok"
        else:
            checked = now
            try:
                body = fetch(spec.url)
                raw = PARSERS[key](body) if key in PARSERS else xml_rows(key, body)
                fresh = [record for fields in raw if (record := normalize(key, *fields, now))]
                if not fresh:
                    raise ValueError("No dated documents")
                rows, success, status = unique(fresh), now, "ok"
                enrich(key, rows, fetch, holds)
            except Exception as error:  # an individual publisher must never block the wire
                print(f"{key} listing unavailable ({failure_code(error)})")
        meta = dict(id=key, country=spec.country, publisher=spec.publisher, checkedAt=iso(checked),
                    lastSuccessAt=iso(success) if success else None, status=status)
        valid = [r for r in rows if r and success and parse_time(r["publishedAt"]) <= success
                 and r["publishedAt"] >= (iso(now - timedelta(days=45))[:10] if len(r["publishedAt"]) == 10
                                          else iso(now - timedelta(days=45)))
                 and relevant(r["title"]) and allowed(r, holds)]
        return meta, {r["url"]: r for r in sorted(valid, key=lambda r: r["publishedAt"])}

    doc = dict(version=1, sources=[], records=[])
    with ThreadPoolExecutor(max_workers=5) as pool:
        for meta, rows in pool.map(one, SOURCES):
            doc["sources"].append(meta)
            doc["records"].extend(rows.values())
    doc["records"].sort(key=lambda r: r["publishedAt"], reverse=True)
    return doc


class IssuerReport(dict):
    """In-memory marker. Serialized wire metadata cannot grant issuer routing."""


ACTIONS = {
    "bh": r"CBB(?:’s Monthly Issue of| [0-9]+ Month)? (?:Treasury Bills|Ijara Murabaha Sukuk)(?: Issue No\. [0-9]+)? Oversubscribed",
    "sa": r"NDMC closes the [A-Za-z]+ [0-9]{4} Issuance under the Saudi Arabian Government SAR-denominated Sukuk Program",
    "ae-news": r"CBUAE (?:raises|cuts|lowers|maintains|keeps) (?:the )?Base Rate(?: unchanged)? (?:by|at|to) [0-9]+(?:\.[0-9]+)?(?: Basis Points|%)",
    "kw": r"CBK (?:raises|cuts|lowers|maintains|keeps) (?:the )?Discount Rate (?:by|at|to) [0-9]+(?:\.[0-9]+)?(?: Basis Points|%)(?: to [0-9]+(?:\.[0-9]+)?%)?",
}


def actionable(key, row):
    title, date, summary = row["title"], row["publishedAt"], row["summary"]
    if key == "tr-data":
        return tcmb_detail.valid_observation(title, date, summary)
    if key == "il":
        return boi_detail.valid_observation(title, date, summary)
    return key in ACTIONS and re.fullmatch(ACTIONS[key], title, re.I)


def reports(doc, now, holds):
    """Only dated decisions and observations. Notices and company news stay in the reader."""
    candidates = {}
    for key, spec in SOURCES.items():
        meta = [r for r in doc.get("sources", []) if r.get("id") == key]
        if len(meta) != 1 or spec.kind == "company":
            continue
        state = meta[0]
        success = parse_time(state.get("lastSuccessAt"))
        if (state.get("status") != "ok" or state.get("country") != spec.country
                or state.get("publisher") != spec.publisher or not success
                or state.get("checkedAt") != iso(success) or not now - timedelta(hours=24) <= success <= now):
            continue
        for row in unique(cached(doc, key, success)):
            if not row or not relevant(row["title"]) or not allowed(row, holds):
                continue
            if parse_time(row["publishedAt"]) < now - timedelta(days=7):
                continue
            if not actionable(key, row):
                continue
            country = spec.country
            dimension = ("credit" if key in ("sa", "bh") else "fx" if key == "il" or
                         row["title"].startswith(tcmb_detail.FX) else "macro")
            item = IssuerReport(row, dimension=dimension, source=spec.publisher, label="official", grade="A2", severity=1,
                                title=COUNTRY[country] + " · " + row["title"])
            candidates.setdefault(country, []).append(item)
    for rows in candidates.values():
        seen = set()
        for item in sorted(rows, key=lambda r: r["publishedAt"], reverse=True):
            title = item["title"].casefold()
            if title not in seen:
                yield item
                seen.add(title)
            if len(seen) == 2:
                break


def needs_pdf(now):
    checks = [parse_time(s.get("checkedAt")) for s in read(PATH).get("sources", []) if s.get("id") == "tr-data"]
    return not any(t and now - timedelta(hours=6) < t <= now for t in checks)


if __name__ == "__main__":
    output = collect(read(PATH), datetime.now(timezone.utc), held_news_urls())
    write_json(PATH, output, separators=(",", ":"))
    print(f"{len(output['records'])} direct financial records")
