"""The publisher's own date for reports that reach the wire through Google News.

Google News gives a page a new date when it indexes it again. On 26 December 2026 that made a DW report of 1 September about US
strikes in Iran look new, and it led the next morning's brief. So a Google row is dated by the publisher: from the article's
address, or from the page itself. A report that turns out to be older takes its real date, and the ordinary age limits drop it.
Many publishers refuse automatic readers. Their rows stay on the wire, but a serious report that nobody else carries and whose date
nobody confirms is marked `undated` and is not evidence for the brief, the risk levels or the scenarios.
"""
import hashlib
import html
import json
import re
import time
from datetime import date, datetime, timedelta, timezone

from google_links import UA, article_id, resolve
from safe_http import fetch_bytes

SLACK = timedelta(hours=36)     # time zones, and a page that was updated the day after
# A dated folder, or a date that ends the address. One inside a headline can be the day of what the article is about.
IN_URL = re.compile(r"/(20\d\d)[/-](\d{1,2})[/-](\d{1,2})/|-(20\d\d)-(\d\d)-(\d\d)/?(?:[?#]|$)")
REFUSED = {400, 401, 403, 404, 405, 406, 410, 451}   # asking again would not help
META = re.compile(r"""<meta[^>]+(?:property|name)=["'](?:article:published_time|parsely-pub-date)["'][^>]*>""", re.I)
CONTENT = re.compile(r"""content=["']([^"']+)["']""", re.I)
LD = re.compile(r"""<script[^>]+application/ld\+json[^>]*>(.*?)</script>""", re.I | re.S)


def key(url):
    """A short name for a Google article. Its own id has 200 characters or more, and every visitor downloads the list."""
    gid = article_id(url)
    return hashlib.sha256(gid.encode()).hexdigest()[:12] if gid else ""


def stamp(value):
    """A UTC time. A day without a time counts as its end, so that it never makes a report older than it is."""
    text = str(value or "").strip()
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            day = date.fromisoformat(text)
            return datetime(day.year, day.month, day.day, 23, 59, 59, tzinfo=timezone.utc) if day.year >= 2000 else None
        when = datetime.fromisoformat(re.sub(r"([+-]\d\d)(\d\d)$", r"\1:\2", text.replace("Z", "+00:00")))
        when = (when if when.tzinfo else when.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    return when if when.year >= 2000 else None   # 1970 is an empty field, not a date


def from_url(url):
    m = IN_URL.search(str(url or ""))
    return stamp("{}-{:0>2}-{:0>2}".format(*(g for g in m.groups() if g))) if m else None


def words(text):
    return set(re.findall(r"\w{3,}", html.unescape(str(text or "")).lower()))


def from_page(page, title):
    """The date the page gives this article. A list of other articles on the page also carries dates, so the headline has to match."""
    for tag in META.findall(page):
        if (m := CONTENT.search(tag)) and (when := stamp(m[1])):
            return when
    wanted = words(title)

    def walk(node):
        if isinstance(node, dict):
            head = words(node.get("headline") or node.get("name"))
            if node.get("datePublished") and wanted and len(wanted & head) >= 0.6 * len(wanted):
                yield stamp(node["datePublished"])
            for child in node.values():
                yield from walk(child)
        elif isinstance(node, list):
            for child in node:
                yield from walk(child)

    for block in LD.findall(page):
        try:
            found = [when for when in walk(json.loads(html.unescape(block) if "&quot;" in block else block)) if when]
        except (ValueError, RecursionError):
            continue
        if found:
            return min(found)
    return None


def serious(row):
    return row.get("tag") == "Conflict" or int(row.get("severity") or 0) >= 3


def moved(row):
    """Google gave it a later date than the day the wire first carried it, so it is the likeliest to be old."""
    return str(row.get("t") or "") > str(row.get("firstSeenAt") or "9")


def look_up(rows, links, known, fetch=fetch_bytes, budget=25, seconds=40, clock=time.monotonic):
    """(links, {key: date, or "" where the publisher does not say}). Each article is asked about once while it is on offer."""
    known, start, asked, out = known if isinstance(known, dict) else {}, clock(), 0, {}
    rows = sorted((row for row in rows if article_id(row.get("url"))), key=lambda row: (not serious(row), not moved(row)))   # those that matter most first
    fresh = [row for row in rows if key(row["url"]) not in known]
    links = {**(links or {}), **resolve(fresh, links, fetch=fetch, budget=budget, seconds=seconds / 2)}
    for row in rows:
        name = key(row["url"])
        if name in out:
            continue
        if name in known:
            out[name] = known[name]
            continue
        url = links.get(article_id(row["url"]))
        when = from_url(url)
        if url and not when:
            if asked >= budget or clock() - start > seconds:
                continue   # the next run asks
            asked += 1
            try:
                when = from_page(fetch(url, headers={"User-Agent": UA}, timeout=6).decode("utf-8", "replace"), row.get("title"))
            except Exception as error:   # whatever one page does, the others are still dated
                if getattr(error, "code", None) not in REFUSED:
                    continue   # a slow or broken answer: the next run asks again
                when = None
        if url:
            out[name] = when.strftime("%Y-%m-%dT%H:%M:%SZ") if when else ""
    return links, out


def redate(rows, dates):
    """The rows, with the publisher's date on each that Google dated later."""
    out = []
    for row in rows:
        real, shown = stamp((dates or {}).get(key(row.get("url")))), stamp(row.get("publishedAt") or row.get("t"))
        if real and shown and shown - real > SLACK:
            text = real.strftime("%Y-%m-%dT%H:%M:%SZ")
            row = {**row, "t": text, **({"publishedAt": text} if "publishedAt" in row else {})}
        out.append(row)
    return out


def mark_undated(clusters, dates, family):
    """Flag a serious Google row whose date nobody confirms and that no second newsroom carries."""
    for rows in clusters:
        alone = len({family(row) for row in rows}) < 2
        for row in rows:
            row.pop("undated", None)
            name = key(row.get("url"))
            if name and alone and not (dates or {}).get(name) and serious(row):
                row["undated"] = True
