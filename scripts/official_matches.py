"""Match official statements to feed events by headline and time. Used by the shadow job only; publishes nothing.

The records come from the same public Google News `site:` searches the headline collector already relies on, so this
costs nothing and needs no key. A match means a government body or state agency published a statement about the same
event. It is not independent confirmation, and a state agency stays a state source.
"""
import re
import unicodedata
from datetime import timedelta, timezone

import fetch_feeds
from digest_quality import conflict
from news_evidence import alignment_terms

TOPICS = ("(Houthi+OR+Iran+OR+Iranian+OR+coalition+OR+attack+OR+condemns+OR+ceasefire+OR+oil+OR+OPEC+OR+sanctions"
          "+OR+cabinet+OR+Yemen+OR+Sudan+OR+Gaza+OR+Syria+OR+Lebanon)")
# host: (search, kind). Kinds follow the site's own rule: national news agencies are state media, not official records.
SOURCES = {
    "spa.gov.sa": (f"site:spa.gov.sa+{TOPICS}+when:3d", "state"),
    "wam.ae": (f"site:wam.ae+{TOPICS}+when:3d", "state"),
    "kuna.net.kw": (f"site:kuna.net.kw+{TOPICS}+when:3d", "state"),
    "mofa.gov.ae": (f"site:mofa.gov.ae+{TOPICS}+when:3d", "official"),
    "mofa.gov.qa": ("site:mofa.gov.qa+when:3d", "official"),
    "centcom.mil": ("site:centcom.mil+when:3d", "official"),
}
MIN_SHARE, MIN_TERMS = 0.7, 5
BEFORE, AFTER = timedelta(hours=36), timedelta(hours=24)


def english(title):
    """The wire publishes English headlines only; a translation is the same record, not another one."""
    return isinstance(title, str) and bool(title.strip()) and all(
        "LATIN" in unicodedata.name(ch, "") for ch in title if ch.isalpha())


def leading_term(title):
    """The first meaningful word: normally who is speaking or acting."""
    for word in re.findall(r"[A-Za-z0-9]+", title):
        found = alignment_terms(word)
        if found:
            return found
    return set()


def match(event, title, when):
    """Share of the record's words found in one of the event's own headlines, or None when it is a different story."""
    if not english(title) or when is None:
        return None
    if when.hour == when.minute == when.second == 0:
        when += timedelta(hours=12)  # a date without a time: use midday
    if not event["first"] - BEFORE <= when <= event["last"] + AFTER:
        return None
    wanted, best = alignment_terms(title), None
    for headline in event["headlines"]:
        have = alignment_terms(headline)
        shared = wanted & have
        share = len(shared) / max(1, len(wanted))
        # The same sentence about another speaker ("X condemns ...") is another statement.
        if (len(shared) < MIN_TERMS or share < MIN_SHARE or not leading_term(title) <= have
                or conflict(headline, title)):
            continue
        best = max(best or 0, round(share, 2))
    return best


def read_source(host):
    """Return [(title, published, url)] for one source. Raises OSError or ValueError when it cannot be read."""
    rows = []
    for entry in fetch_feeds.parse(fetch_feeds.fetch(fetch_feeds.G + SOURCES[host][0], timeout=20)):
        title, published = fetch_feeds.clean(entry.get("title"), 300), fetch_feeds.to_utc(entry.get("date"))
        source = entry.get("src") or ""
        if source and title.endswith(" - " + source):
            title = title[:-len(source) - 3]
        if english(title) and published and str(entry.get("link", "")).startswith("https://"):
            rows.append((title, published, entry["link"]))
    return rows


def collect(read=read_source):
    """Read every source. Returns (records, failed hosts)."""
    records, failed = [], []
    for host, (_search, kind) in SOURCES.items():
        try:
            records += [{"host": host, "kind": kind, "title": t, "published": p, "url": u} for t, p, u in read(host)]
        except Exception:  # any unreadable source makes the baseline incomplete; never report raw errors
            failed.append(host)
    return records, failed


def attach(events, records):
    """Return {eventId: matches}, best first, one per source."""
    out = {}
    for event in events:
        best = {}
        for record in records:
            share = match(event, record["title"], record["published"])
            if share and share > best.get(record["host"], {"share": 0})["share"]:
                best[record["host"]] = {
                    "host": record["host"], "kind": record["kind"], "title": record["title"], "url": record["url"],
                    "publishedAt": record["published"].astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "share": share}
        if best:
            out[event["eventId"]] = sorted(best.values(), key=lambda row: (-row["share"], row["host"]))
    return out
