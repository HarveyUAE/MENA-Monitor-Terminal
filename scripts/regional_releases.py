"""Dated issuer listings. Announcements of auctions, policy proposals and news
from a ministry's press service are for research, never independent confirmation.
"""
import html
import json
import re
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree


LINKS = {
    "OM": ("Oman Ministry of Finance", "https://www.mof.gov.om/en/news"),
    "QA": ("Qatar Ministry of Finance", "https://www.mof.gov.qa/en/news"),
    "IQ": ("Central Bank of Iraq", "https://cbi.iq/news/section/150"),
    "IR": ("SHANA · Iran Petroleum Ministry news", "https://en.shana.ir/"),
    "LY": ("Central Bank of Libya", "https://cbl.gov.ly/en/"),
    "SD": ("Central Bank of Sudan", "https://cbos.gov.sd/en/news"),
    "SY": ("Central Bank of Syria", "https://cb.gov.sy/en/fx/4"),
    "YE": ("Yemen Central Statistical Organization · Aden", "https://cso-ye.org/en/"),
}
_RSS = {"ir": "rss", "ly": "feed/", "ye": "feed/"}
_PREFIX = {
    "om": "https://www.mof.gov.om/en/",
    "qa": "https://www.mof.gov.qa/en/News/",
    "iq": "https://cbi.iq/news/view/",
    "ir": "https://en.shana.ir/news/",
    "ly": "https://cbl.gov.ly/en/",
    "sd": "https://cbos.gov.sd/en/news/",
    "sy": "https://cb.gov.sy/media/n/",
    "ye": "https://cso-ye.org/en/",
}
SOURCES = {code.lower(): (code, publisher, url + _RSS.get(code.lower(), ""), _PREFIX[code.lower()], "release")
           for code, (publisher, url) in LINKS.items()}


def _rss(key, text):
    if "<!DOCTYPE" in text:
        raise ValueError("Unexpected document type")
    for item in ElementTree.fromstring(text).findall("./channel/item"):
        try:
            dt = parsedate_to_datetime(item.findtext("pubDate") or "")
        except (ValueError, OverflowError):
            continue
        title = html.unescape(item.findtext("title") or "")
        # SHANA also syndicates speeches, overseas developments and greetings.
        # Only show explicitly domestic energy operations as attributed news.
        if key == "ir" and not (
                re.search(r"\b(?:Iran(?:ian)?|NIOC|NIGC)\b", title, re.I)
                and re.search(r"\b(?:suppl\w*|output|capacity|production|imports?|exports?|refiner\w*|"
                              r"stor(?:age|es)|pipelines?|wells?|fields?|flows?|diesel)\b", title, re.I)):
            continue
        if dt.tzinfo:
            yield (title, (item.findtext("link") or "").strip(),
                   dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "")


def _qatar(text):
    # Only parse structured news cards in the server-rendered application state.
    scripts = re.findall(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', text, re.S)
    if len(scripts) != 1:
        return
    queue = [json.loads(scripts[0])]
    while queue:
        node = queue.pop()
        if isinstance(node, list):
            queue.extend(node)
        if not isinstance(node, dict):
            continue
        queue.extend(node.values())
        link, title, stamp = node.get("url"), node.get("title"), node.get("publishedOn")
        if isinstance(link, dict):
            link = link.get("url")
        if not (isinstance(link, str) and re.fullmatch(r"/en/News/[A-Za-z0-9_-]+", link)
                and isinstance(title, str) and isinstance(stamp, str)):
            continue
        try:
            published = datetime.strptime(stamp, "%Y%m%dT%H%M%SZ")
        except ValueError:
            continue
        yield title, "https://www.mof.gov.qa" + link, published.strftime("%Y-%m-%dT%H:%M:%SZ"), ""


def _oman(text):
    for card in text.split('<div class="service-box"')[1:]:
        dates = re.findall(r"<h3>[A-Za-z]+ <span>(\d\d/\d\d/\d{4})</span>", card)
        links = re.findall(r'<a href="/en/([a-z0-9-]+)" class="service-btn"', card)
        titles = re.findall(r'<img class="img-fluid" [^>]*?alt="([^"]+)" title="\1"', card)
        if len(dates) == len(links) == len(titles) == 1 and "location.href='/en/" + links[0] + "'" in card:
            try:
                stamp = datetime.strptime(dates[0], "%d/%m/%Y")
            except ValueError:
                continue
            yield html.unescape(titles[0]), _PREFIX["om"] + links[0], stamp.date().isoformat(), ""


_AUCTIONS = {
    "اعلان مزاد شهادات الايداع الاسلامية وحوالات البنك المركزي":
        "Auction notice for Islamic certificates of deposit and central bank bills",
    "نتائج مزاد شهادات الايداع الاسلامية": "Auction results for Islamic certificates of deposit",
}


def _iraq(text):
    for card in text.split('<div class="news-list-item">')[1:]:
        card = card.split('<div class="share-icons">', 1)[0]
        entries = re.findall(r'<h2><a href="(https://cbi\.iq/news/view/[0-9]+)" title="([^"]+)">\2</a></h2>', card)
        dates = re.findall(r'<div class="date">([A-Za-z]+ [0-9]{1,2}, [0-9]{4})</div>', card)
        if len(entries) == len(dates) == 1:
            url, original = entries[0]
            try:
                stamp = datetime.strptime(dates[0], "%B %d, %Y")
            except ValueError:
                continue
            if original in _AUCTIONS:
                yield _AUCTIONS[original] + " (Arabic)", url, stamp.date().isoformat(), original


def _sudan(text):
    for slug, headline, iso, shown in re.findall(
            r'<div class="title"><a href="/en/news/([a-z0-9-]+)">([^<]+)</a></div>\s*'
            r'<div class="date"><span [^>]*content="(\d{4}-\d\d-\d\d)T00:00:00\+03:00">([^<]+)</span>', text):
        try:
            dt = datetime.strptime(shown, "%d/%m/%Y")
        except ValueError:
            continue
        if dt.date().isoformat() == iso:
            # The listing truncates titles. Preserve the issuer's displayed words.
            yield html.unescape(headline), _PREFIX["sd"] + slug, iso, ""


def _syria(text):
    # The HTML table omits the currency pair. Show the dated PDF, never infer
    # the currency or compare values across the change of denomination.
    tables = re.findall(r'<table class="data" id="list-fx">(.*?)</table>', text, re.S)
    title = "Official Bulletin of Exchange Rates in New and Old Syrian Pounds"
    if len(tables) != 1 or not tables[0].startswith("<caption>" + title) or ">Publication date</th>" not in tables[0]:
        return
    for day, file in re.findall(
            r'<tr data-date="(\d{4}-\d\d-\d\d)"><td class="num">\1</td>'
            r'(?:<td class="num">[0-9.]+</td>){2}<td><a class="filelink" href="/media/n/([a-f0-9]{64}\.pdf)"',
            tables[0]):
        try:
            datetime.fromisoformat(day)
        except ValueError:
            continue
        yield title + " · " + day, _PREFIX["sy"] + file, day, ""


_PARSERS = {"qa": _qatar, "om": _oman, "iq": _iraq, "sd": _sudan, "sy": _syria}


def parse(key, body):
    text = body.decode("utf-8-sig")
    rows = _rss(key, text) if key in _RSS else _PARSERS[key](text)
    prefix = _PREFIX[key]
    path = r"[0-9]+/[A-Za-z0-9_-]+" if key == "ir" else r"[A-Za-z0-9_.-]+/?"
    return [r for r in rows if r[0] and r[1].startswith(prefix)
            and re.fullmatch(path, r[1][len(prefix):]) and not r[1].endswith("/feed/")]


def actionable(key, row):
    if key == "om" and re.fullmatch(r"Oman Launches [0-9]+(?:st|nd|rd|th) Issue of Government Development Bonds",
                                     row["title"], re.I):
        slug = row["title"].lower().replace(" ", "-")
        if row["url"] == _PREFIX["om"] + slug:
            return "credit"
    return ""
