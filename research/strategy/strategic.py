"""Offline analyst review. Reads a desk snapshot and curated records, emits JSON to stdout."""
import argparse
import json
import re
import unicodedata
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlsplit


def require(condition, message="invalid review record"):
    if not condition:
        raise ValueError(message)


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "duplicate field")
    return dict(pairs)


def read(path):
    return json.loads(Path(path).read_text(encoding="utf8"), object_pairs_hook=unique)


def instant(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(parsed.tzinfo is not None, "timezone required")
    return parsed.astimezone(timezone.utc)


def clean(value):
    require(isinstance(value, str) and 0 < len(value.strip()) <= 1000)
    require(all(unicodedata.category(c) not in ("Cc", "Cs") for c in value))
    return unicodedata.normalize("NFKC", value).casefold().strip()


def link(value):
    clean(value)
    u = urlsplit(value)
    require(u.scheme == "https" and u.hostname and u.netloc == u.hostname
            and not re.search(r"[\\\s]", value))
    host = u.hostname.rstrip(".").removeprefix("www.")
    require(re.fullmatch("[a-z0-9.-]+", host))
    if host.endswith((".x.com", ".twitter.com")):
        return "x.com"
    return "x.com" if host in ("twitter.com", "mobile.twitter.com", "mobile.x.com") else host


def identity(value):
    return link(value), urlsplit(value).path.rstrip("/").casefold()


def matches(text, term):
    return re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) is not None


def score(rows, now, roster):
    """Diagnostic on externally frozen, reviewed binary questions. Never rank analysts."""
    counts = Counter()
    groups = defaultdict(list)
    for r in rows:
        key = clean(r["event"])
        require(re.fullmatch("[a-z0-9-]+", key))
        groups[key].append(r)
    resolved_rows = [r for r in rows if r.get("status") == "resolved"]
    sources = Counter(identity(r["source"]) for r in resolved_rows)
    origins = Counter(clean(r["origin"]) for r in resolved_rows)
    criteria = Counter(clean(r["criterion"]) for r in resolved_rows)
    losses = []
    for group in groups.values():
        if len(group) != 1:
            counts["duplicate_or_conflicting_rows"] += len(group)
            continue
        r = group[0]
        if r.get("status") != "resolved":
            counts["unresolved_or_excluded"] += 1
            continue
        person = roster.get(r.get("analyst"))
        if (not person or r.get("access") != "publisher"
                or link(r["source"]) == "teapaw.org"
                or link(r["source"]) != link(person["profile"])
                or (r["analyst"] == "political0s" and not re.fullmatch(
                    r"https://x.com/political0s/status/[0-9]+", r["source"]))):
            counts["unverified_origin"] += 1
            continue
        if (sources[identity(r["source"])] > 1 or origins[clean(r["origin"])] > 1
                or criteria[clean(r["criterion"])] > 1):
            counts["possible_alias"] += 1
            continue
        for k in ("criterion", "baselineSource", "reviewer", "origin"):
            clean(r[k])
        pub, seen, frozen, start, end, resolved = map(instant, (
            r[k] for k in ("published", "seen", "frozen", "start", "end", "resolved")))
        if not (pub <= seen <= frozen < start < end <= resolved <= now
                and pub >= seen - timedelta(hours=24)
                and r.get("prospective") is True and r.get("edited") is False
                and r.get("explicit") is True and r.get("independent") is True
                and link(r["source"]) != link(r["outcomeSource"])):
            counts["ineligible"] += 1
            continue
        p, b, y = r["probability"], r["baseline"], r["outcome"]
        require(all(type(x) in (float, int) and 0 <= x <= 1 for x in (p, b)))
        require(type(y) is int and y in (0, 1))
        losses.append(((p-y)**2, (b-y)**2))
    return dict(events=len(groups), rows=len(rows), excludedRows=dict(counts),
                eligible=len(losses), pairedBrier=[sum(x)/len(losses) for x in zip(*losses)]
                if losses else None)


def build(book, feed, now, forecasts=()):
    updated = instant(feed["updated"])
    require(updated <= now, "future snapshot")
    roster = book["analysts"]
    cards, seen, urls = [], set(), set()
    for person in roster.values():
        require(person["language"] in ("ar", "en", "fa", "he", "tr"))
        clean(person["name"])
        link(person["profile"])
    for c in book["reviews"]:
        require(set(c) == set("analyst url date terms origin access claim hypothesis assumption alternative watch weakener".split()))
        require(identity(c["url"]) not in urls, "duplicate document")
        urls.add(identity(c["url"]))
        a = roster[c["analyst"]]
        require(link(c["url"]) in [h.removeprefix("www.") for h in a["hosts"]])
        require(c["access"] == ("secondary" if link(c["url"]) == "teapaw.org" else "publisher"))
        published = date.fromisoformat(c["date"])
        require(published <= now.date())
        for k in ("claim", "hypothesis", "assumption", "alternative", "watch", "weakener"):
            clean(c[k])
        require(clean(c["hypothesis"]) != clean(c["alternative"]))
        origin = clean(c["origin"])
        require(origin not in seen, "combine repeated origin")
        seen.add(origin)
        require(isinstance(c["terms"], list))
        terms = [clean(x) for x in c["terms"]]
        require(len(set(terms)) >= 2)
        hits = {}
        for item in feed["items"]:
            if not item.get("eventKey") or not item.get("firstSeenAt") or not item.get("publishedAt"):
                continue
            t, first = instant(item["publishedAt"]), instant(item["firstSeenAt"])
            if not (published <= t.date() <= now.date() and max(t, first) <= updated):
                continue
            body = unicodedata.normalize("NFKC", " ".join(
                str(item.get(k) or "") for k in ("title", "summary"))).casefold()
            if any(matches(body, term) for term in terms):
                hits[item["eventKey"]] = max(first, hits.get(item["eventKey"], first))
        cards.append(dict(c, retrospective=True, within90Days=(now.date()-published).days < 90,
                          language=a["language"], review="pending", verified=False,
                          relatedEventKeys=sorted(hits, key=hits.get, reverse=True)[:10]))
    # Mentions are discovery leads, never proof of authorship.
    mentions = {key: sorted({item["eventKey"] for item in feed["items"]
                             if item.get("eventKey") and item.get("firstSeenAt")
                             and item.get("publishedAt")
                             and max(instant(item["firstSeenAt"]), instant(item["publishedAt"])) <= updated
                             and matches(unicodedata.normalize("NFKC", str(item.get("title")) + " "
                                                               + str(item.get("summary"))).casefold(),
                                         clean(person["name"]))})[:20]
                for key, person in roster.items()}
    return dict(mentionLeads=mentions, mode="research-only", asOf=now.isoformat(), feedUpdated=feed["updated"],
                feedCoverage=feed.get("coverage", {}).get("state", "unknown"),
                analysts=roster, reviews=cards, diagnostic=score(forecasts, now, roster))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--feed", default=Path(__file__).resolve().parents[2]/"data/feed.json")
    parser.add_argument("--book", default=Path(__file__).with_name("pilot.json"))
    parser.add_argument("--forecasts")
    args = parser.parse_args()
    print(json.dumps(build(read(args.book), read(args.feed), datetime.now(timezone.utc),
                           read(args.forecasts) if args.forecasts else []), allow_nan=False))
