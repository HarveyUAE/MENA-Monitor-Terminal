#!/usr/bin/env python3
"""Index publication metadata from primary research publishers' public pages and RSS."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.request import Request
from xml.etree import ElementTree

from fetch_feeds import held_news_urls, news_url_allowed
from google_links import article_id, resolve
from safe_http import open_url, read_capped


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "research.json"
MAX_BYTES = 2_000_000
PER_SOURCE = 16
MAX_AGE = timedelta(days=90)
USER_AGENT = "MENA Monitor Research/1.0 (+https://harveyuae.github.io/MENA-Monitor-Terminal/)"
VOID = set("area base br col embed hr img input link meta param source track wbr".split())
REGION = re.compile(
    r"\b(?:middle east(?:ern)?|north africa(?:n)?|maghreb|mena|gulf|gcc|hormuz|suez|red sea|"
    r"bab (?:el|al) mand(?:eb|ab)|iran\w*|tehran|netanyahu|israel\w*|palestin\w*|gaza|west bank|"
    r"hezbollah|hamas|leban\w*|beirut|iraq\w*|baghdad|syria\w*|damascus|saudi\w*|riyadh|"
    r"emirat\w*|uae|dubai|abu dhabi|qatar\w*|doha|bahrain\w*|oman\w*|kuwait\w*|yemen\w*|"
    r"houthi\w*|egypt\w*|cairo|morocc\w*|libya\w*|haftar|algeri\w*|tunisi\w*|sudan\w*|"
    r"turke?y|turkish|jordan\w*)\b",
    re.I,
)
TOPICS = {
    "Energy and shipping": r"\b(?:energy|oil|gas|lng|hormuz|suez|red sea|shipping|tanker\w*|maritime|pipeline\w*)\b",
    "Economic policy": r"\b(?:econom\w*|financ\w*|investment|trade|industr\w*|employment|market\w*|fiscal|debt|currenc\w*)\b",
    "Security and conflict": r"\b(?:war|security|defen[cs]e|conflict|militar\w*|missile\w*|blockade|nuclear|arm\w*|militia\w*)\b",
    "Diplomacy and sanctions": r"\b(?:diploma\w*|sanction\w*|negotiation\w*|agreement|peace|talks|mediat\w*|summit|allian\w*)\b",
    "Governance and society": r"\b(?:election\w*|democra\w*|governance|statehood|institution\w*|refugee\w*|migrat\w*|climate|water)\b",
}


@dataclass(frozen=True)
class Publisher:
    name: str
    url: str
    description: str
    adapter: str = ""
    feed: str = ""
    label: str = "analysis"  # "advocacy" for outlets that campaign for a policy line


PUBLISHERS = (
    Publisher("Foreign Affairs", "https://www.foreignaffairs.com/regions/middle-east",
              "Essays on regional power, diplomacy and political economy. Some articles require a subscription.",
              "rss", "https://www.foreignaffairs.com/rss.xml"),
    Publisher("Council on Foreign Relations", "https://www.cfr.org/regions/middle-east-and-north-africa",
              "Analysis, backgrounders and policy perspectives on MENA and U.S. foreign policy.", "cfr"),
    Publisher("Middle East Institute", "https://mei.edu/research-commentary-publications/",
              "Regional policy analysis with dedicated coverage of the Gulf, Iran and North Africa.", "mei"),
    Publisher("Middle East Council on Global Affairs", "https://mecouncil.org/publications/",
              "Doha-based policy research on governance, regional security and economic development.", "doha"),
    Publisher("Chatham House", "https://www.chathamhouse.org/regions/middle-east-and-north-africa",
              "Research and expert commentary on MENA politics, economics and security.",
              # The site answers 403 to collectors, so its publications are found through Google News.
              "google", "https://news.google.com/rss/search?q=site:chathamhouse.org+when:30d&hl=en-US&gl=US&ceid=US:en"),
    Publisher("RUSI", "https://www.rusi.org/explore-our-research/regions-and-country-groups/middle-east-and-north-africa",
              "Defence and security analysis, including maritime risks and regional deterrence.",
              "rss", "https://www.rusi.org/rss/latest-commentary.xml"),
    Publisher("Carnegie Middle East Center", "https://carnegieendowment.org/middle-east",
              "Beirut-based field research and commentary on conflict, institutions and political economy."),
    Publisher("International Crisis Group", "https://www.crisisgroup.org/middle-east-north-africa",
              "Conflict analysis and recommendations grounded in regional field research.",
              "rss", "https://www.crisisgroup.org/rss.xml"),
    Publisher("Arab Gulf States Institute", "https://agsi.org/",
              "Specialist Gulf analysis on energy, political economy and regional security."),
    Publisher("European Council on Foreign Relations", "https://ecfr.eu/",
              "European policy analysis on regional diplomacy, security and political economy.",
              "rss", "https://ecfr.eu/feed/"),
    Publisher("Stimson Center", "https://www.stimson.org/",
              "Policy research on conflict, regional security and governance.",
              "rss", "https://www.stimson.org/feed/"),
    Publisher("World Politics Review", "https://www.worldpoliticsreview.com/",
              "Independent analysis of international politics and geopolitical risk.",
              "rss", "https://www.worldpoliticsreview.com/feed/"),
    Publisher("Geopolitical Monitor", "https://www.geopoliticalmonitor.com/",
              "Independent geopolitical analysis and regional commentary.",
              "rss", "https://www.geopoliticalmonitor.com/feed/"),
    Publisher("Responsible Statecraft", "https://responsiblestatecraft.org/",
              "Foreign-policy commentary and analysis from the Quincy Institute.",
              "rss", "https://responsiblestatecraft.org/feeds/feed.rss", label="advocacy"),
    Publisher("War on the Rocks", "https://warontherocks.com/",
              "Specialist analysis of strategy, defence and foreign policy.",
              "rss", "https://warontherocks.com/feed/"),
    Publisher("The Diplomat", "https://thediplomat.com/",
              "Political and economic analysis across Asia, including MENA-linked developments.",
              "rss", "https://thediplomat.com/feed/"),
)


def clean(value):
    return " ".join(unescape(value or "").split())


@dataclass
class Node:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)

    def has_class(self, name):
        return name in self.attrs.get("class", "").split()

    def elements(self, tag=None):
        for child in self.children:
            if isinstance(child, Node):
                if tag is None or child.tag == tag:
                    yield child
                yield from child.elements(tag)

    def text(self):
        return "".join(child.text() if isinstance(child, Node) else child for child in self.children)


class Document(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.root = Node("")
        self.stack = [self.root]
        self.feed(body.decode("utf-8", "replace"))
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_data(self, value):
        if self.stack[-1].tag not in ("script", "style"):
            self.stack[-1].children.append(value)


def selector(node, tag=None, cls=None):
    return next((child for child in node.elements(tag) if not cls or child.has_class(cls)), None)


def field_text(node, tag=None, cls=None):
    field = selector(node, tag, cls)
    return clean(field.text()) if field else ""


def byline(text):
    """The names in an author line, once each. A site may put a login name ("hschaub") or a script's error there."""
    names = [name.strip() for name in str(text or "").split(",")]
    return ", ".join(dict.fromkeys(name for name in names if name and name != "[object Object]" and not re.fullmatch(r"[a-z0-9._-]+", name)))


def html_card(title, anchor, date, kind="Analysis", author=""):
    url = anchor.attrs.get("href", "") if anchor else ""
    stamp = date.attrs.get("datetime") or date.text() if date else ""
    return title, url, clean(stamp), kind, author


def html_records(body, adapter):
    root = Document(body).root
    main = selector(root, "main") or selector(root, "body") or root
    if adapter == "cfr":
        for card in main.elements("article"):
            heading = selector(card, "h3")
            anchor = selector(heading, "a") if heading else None
            path = urlsplit(anchor.attrs.get("href", "")).path if anchor else ""
            if not path.startswith(("/articles/", "/reports/", "/backgrounders/")):
                continue
            title = clean(heading.text())
            if REGION.search(title + " " + path.replace("-", " ")):
                yield html_card(title, anchor, selector(card, "time"),
                                "Research report" if path.startswith("/reports/") else "Analysis")
    elif adapter == "mei":
        for card in main.elements("article"):
            if card.attrs.get("data-pattern") == "article-card":
                yield html_card(field_text(card, "h3"), selector(card, "a", "overlink"),
                                selector(card, "p", "meta-list__item--date"),
                                field_text(card, "span", "tag__text"),
                                field_text(card, "p", "meta-list__item--byline"))
    elif adapter == "doha":
        for card in main.elements("div"):
            if card.has_class("post-type-item"):
                yield html_card(field_text(card, "span", "author"), selector(card, "a", "learn-more"),
                                selector(card, "span", "date"), field_text(card, "span", "category"))


def rss_records(body):
    root = ElementTree.fromstring(body)
    entries = root.findall("./channel/item")
    if not entries:
        raise ValueError("empty publisher feed")
    for item in entries:
        title = clean(item.findtext("title"))
        url = clean(item.findtext("link"))
        path = urlsplit(url).path
        if not path.startswith(("/es/", "/zh/")) and REGION.search(title + " " + path.replace("-", " ")):
            yield title, url, clean(item.findtext("pubDate")), "Analysis", clean(
                item.findtext("{http://purl.org/dc/elements/1.1/}creator")
            )


def google_records(body, publisher, known, now, find=resolve, holds=frozenset()):
    """Records for a publisher read through Google News, and the link addresses to remember for the next run.
    A row counts only when its link resolves to a dated publication page on the publisher's own site."""
    entries = ElementTree.fromstring(body).findall("./channel/item")
    if not entries:
        raise ValueError("empty Google News feed")
    suffix = " - " + publisher.name
    known = known if isinstance(known, dict) else {}
    oldest = (now - MAX_AGE).isoformat()
    rows = []
    for item in entries:
        title, url = clean(item.findtext("title")), clean(item.findtext("link"))
        # "Report | Summary" is a chapter page. Skipping it and old pages here saves their lookups for publications.
        if (title.endswith(suffix) and " | " not in title and article_id(url)
                and REGION.search(title.removesuffix(suffix))
                and news_url_allowed({"url": url, "title": title.removesuffix(suffix)}, holds)):
            _, stamp = date_stamp(clean(item.findtext("pubDate")))
            if stamp > oldest:
                rows.append((stamp, title.removesuffix(suffix), url))
    rows = sorted(rows, reverse=True)[:PER_SOURCE]
    links = find([{"url": url} for _, _, url in rows], known, budget=PER_SOURCE, seconds=40)
    records = []
    for stamp, title, url in rows:
        link = publisher_url(publisher.url, links.get(article_id(url)))
        if re.fullmatch(r"/\d{4}/\d{2}/[^/]+/?", urlsplit(link).path):  # not a chapter of a report
            records.append((title, link, stamp, "Analysis", ""))
    new = {article_id(url) for _, _, url in rows} - set(known)
    # One link that never resolves is ordinary. Several, with none resolved, means lookups are being refused.
    if rows and not links or len(new) > 1 and not new & set(links):
        raise ValueError("no new Google News link could be resolved")
    return records, links


def date_stamp(value):
    """Return the publisher's calendar day and a timestamp only when one is provided."""
    if not value:
        return "", ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        try:
            return datetime.fromisoformat(value).date().isoformat(), ""
        except ValueError:
            return "", ""
    try:
        when = datetime.fromisoformat(value)
    except ValueError:
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            for pattern in ("%B %d, %Y", "%d %B %Y"):
                try:
                    return datetime.strptime(value, pattern).date().isoformat(), ""
                except ValueError:
                    pass
            return "", ""
    timestamp = when.astimezone(timezone.utc).isoformat().replace("+00:00", "Z") if when.tzinfo else ""
    return when.date().isoformat(), timestamp


def publisher_url(base, link):
    if not link:
        return ""
    try:
        target = urlsplit(urljoin(base, link))
        allowed_host = urlsplit(base).hostname
        if target.scheme == "https" and target.hostname == allowed_host and not (target.username or target.password):
            return urlunsplit((target.scheme, target.netloc, target.path, "", ""))
    except ValueError:
        pass
    return ""


def publication(publisher, raw):
    title, link, date, kind, author = raw
    author = byline(author)
    url = publisher_url(publisher.url, link)
    day, timestamp = date_stamp(date)
    if not url or not day or not title or len(title) > 350:
        return None
    topics = [name for name, pattern in TOPICS.items() if re.search(pattern, title + " " + urlsplit(url).path.replace("-", " "), re.I)]
    return {
        "title": title, "org": publisher.name, "url": url, "date": day,
        **({"publishedAt": timestamp} if timestamp else {}),
        "kind": kind or "Analysis", "label": publisher.label, "topics": topics, "summary": "",
        **({"author": author} if author else {}),
    }


def fetch(url):
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html, application/rss+xml, application/xml"})
    with open_url(request, timeout=12) as response:
        if not publisher_url(url, response.geturl()):
            raise ValueError("unexpected publisher redirect")
        return read_capped(response, MAX_BYTES)


def collect_publisher(publisher, previous_items, previous_source, now, read=fetch, holds=frozenset(), find=resolve):
    state = {"name": publisher.name, "url": publisher.url, "description": publisher.description}
    if not publisher.adapter:
        return {**state, "status": "directory", "count": 0}, []
    published = []
    successful = False
    links = previous_source.get("links")
    try:
        body = read(publisher.feed or publisher.url)
        if publisher.adapter == "google":
            records, links = google_records(body, publisher, links, now, find, holds)
        else:
            records = rss_records(body) if publisher.adapter == "rss" else html_records(body, publisher.adapter)
        published = [row for raw in records if (row := publication(publisher, raw))]
        if publisher.adapter not in ("rss", "google") and not published:
            raise ValueError("no dated items matched publisher page")
        successful = True
    except (OSError, ValueError, ElementTree.ParseError) as exc:
        print(f"{publisher.name}: {type(exc).__name__}: {exc}")
    # A publisher's own record has a truer date and kind than Google's, so a stored one is kept.
    rows = published + previous_items if publisher.adapter == "google" else previous_items + published
    if publisher.adapter == "google" and links:
        # This file is public: a held address must not appear in it anywhere.
        # After a failed check only links to stored articles are kept, because the title of any other is not known here.
        dropped = {row["url"] for row in rows if not news_url_allowed(row, holds)}
        stored = {row["url"] for row in previous_items}
        state["links"] = {key: url for key, url in links.items() if news_url_allowed({"url": url}, holds)
                          and (page := publisher_url(publisher.url, url)) not in dropped and (successful or page in stored)}
    by_url = {item["url"].rstrip("/"): item for item in rows if news_url_allowed(item, holds)}
    window_start = (now - MAX_AGE).date().isoformat()
    window_end = now.date().isoformat()
    items = sorted(
        (row for row in by_url.values() if window_start <= row["date"] <= window_end),
        key=lambda row: (row["date"], row.get("publishedAt", ""), row["title"]),
        reverse=True,
    )[:PER_SOURCE]
    checked = now.isoformat().replace("+00:00", "Z")
    status = "checked" if successful else "retained" if items else "unavailable"
    state.update(status=status, count=len(items), lastSuccessfulCheck=checked if successful else previous_source.get("lastSuccessfulCheck"))
    return state, items


def update(path, now=None, holds=None):
    now = now or datetime.now(timezone.utc).replace(microsecond=0)
    holds = held_news_urls() if holds is None else holds
    try:
        previous = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = {}
    previous_items = previous.get("items", [])
    previous_sources = {source["name"]: source for source in previous.get("sources", [])}

    def collect(publisher):
        rows = [{key: value for key, value in {**row, "author": byline(row.get("author"))}.items() if value or key != "author"}
                for row in previous_items if row["org"] == publisher.name]
        return collect_publisher(publisher, rows, previous_sources.get(publisher.name, {}), now, holds=holds)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(collect, PUBLISHERS))
    sources = [state for state, _ in results]
    items = sorted(
        (row for _, rows in results for row in rows),
        key=lambda row: (row["date"], row.get("publishedAt", ""), row["title"]),
        reverse=True,
    )
    checked = now.isoformat().replace("+00:00", "Z")
    snapshot = {
        "version": 1, "updated": checked if items != previous_items else previous.get("updated"),
        "checkedAt": checked, "sources": sources, "items": items,
    }
    staging = path.with_suffix(".tmp")
    staging.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    staging.replace(path)
    print(f"{sum(source['status'] == 'checked' for source in sources)} publisher checks succeeded. {len(items)} linked research publications.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=OUT)
    update(parser.parse_args().output)
