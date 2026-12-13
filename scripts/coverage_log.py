"""Record changes in publisher breadth separately from claim verification."""
import re
from collections import Counter
from datetime import datetime, timedelta
from digest_quality import independent_sources, family, conflict, digest_eligible
from news_evidence import terms

LABELS = ("Multiple families", "Single family", "Aggregators only", "Insufficient evidence")


def classify(rows):
    known = [dict(x, title=x.get("title") or "") for x in rows if family(x)]
    names = independent_sources(known)
    # Google News is a delivery channel, not a publisher tier.
    if len(names) < 2:
        label = LABELS[1] if names else LABELS[3]
    elif all(x.get("label") == "aggregator" and not x.get("reportingOrigin")
             and not x.get("source", "").endswith(" (via Google News)") for x in known):
        label = LABELS[2]
    else:
        label = LABELS[0]
    return {"label": label, "families": names}


def comparison(reports, families):
    """Return references only. The browser resolves the same current revision."""
    eligible = [r for r in reports if r.get("sourceId") and r.get("sourceVersion")
                and r.get("title") and r.get("t") and family(r) in families and digest_eligible(r)
                and not re.search(r"\blive\b|\band other\b|\broundup\b|;", r["title"], re.I)]
    eligible.sort(key=lambda r: (r["t"], r["sourceId"]))
    for first in eligible:
        base = terms(first["title"])
        for last in reversed(eligible):
            if first["t"] >= last["t"]:
                break
            if family(first) == family(last) or conflict(first["title"], last["title"]):
                continue
            other = terms(last["title"])
            # Suppress retitles and copies with only small changes.
            if len(base & other) < max(3, .4 * min(len(base), len(other))) or len(other - base) < 3 or len(base - other) < 2:
                continue
            return [{"sourceId": r["sourceId"], "version": r["sourceVersion"], "family": family(r)}
                    for r in (first, last)]
    return []


def coverage_log(feed, previous):
    at = feed["checkedAt"]
    cutoff = (datetime.fromisoformat(at.replace("Z", "+00:00")) - timedelta(days=7)).isoformat().replace("+00:00", "Z")
    old = previous.get("publisherCoverage", {})
    if feed.get("moderationRevision") != previous.get("moderationRevision"):
        old = {}
    changes = [x for x in old.get("changes", []) if cutoff <= x["at"] <= at]
    last = {k: v for k, v in old.get("last", {}).items() if cutoff <= v["at"] <= at}
    rows = {x["url"]: x for x in feed["items"] if x.get("url")}
    counts = Counter()
    stale = feed["coverage"]["servedStale"]
    for event in feed["events"]:
        key = event.get("eventId")
        reports = [rows[u] for u in event.get("items", []) if u in rows]
        reports.sort(key=lambda x: (x.get("grade") or "Z", x["url"]))
        event["publisherCoverage"] = result = classify(reports)
        if result["label"] == LABELS[0]:
            result["comparison"] = comparison(reports, result["families"])
        label = result["label"]
        counts[label] += 1
        if not key or stale:
            continue
        before = last.get(key, {}).get("label")
        if before and before != label:
            changes.insert(0, {"at": at, "eventId": key, "from": before, "to": label})
        last[key] = {"at": at, "label": label}
    return {"asOf": old.get("asOf") if stale else at, "counts": {k: counts[k] for k in LABELS},
            "changes": changes, "last": last}


# Exact publisher matches in World Monitor's public RSS tier and provenance
# tables at 4c15ee7. Only include publishers with both inputs. A delivery
# channel never substitutes for the named outlet.
PROFILES = {
    "Reuters": (1, "low"), "AP News": (1, "low"), "AFP": (1, "low"),
    "BBC News": (2, "low"), "Financial Times": (2, "low"),
    "Al Jazeera": (2, "medium"), "France 24": (2, "medium"),
    "Daily Sabah": (2, "medium"), "Egypt Independent": (2, "medium"),
    "Libya Herald": (2, "medium"), "Yemen Online": (2, "medium"),
    "Mehr News": (3, "high"),
}
ALIASES = {"Al Jazeera English": "Al Jazeera", "Associated Press": "AP News",
           "Reuters World": "Reuters", "Reuters Business": "Reuters"}


def credibility(tier, risk, families):
    # Work in tenths to match JavaScript's upward rounding of positive halves.
    points = (125 - 25 * tier) * 3 + {"low": 100, "medium": 50, "high": 12, "unknown": 35}[risk] * 5
    points += 40 * min(5, max(0, families))
    return min(40 if risk == "high" else 100, (points + 5) // 10)


def source_scores(feed):
    scores = {}
    events = {e["eventId"]: e for e in feed["events"] if e.get("eventId")}
    for row in feed["items"]:
        key = row.get("sourceId")
        name = (row.get("source") or "").removesuffix(" (via Google News)")
        profile = PROFILES.get(ALIASES.get(name, name))
        if not key or not profile:
            continue
        event = events.get(row.get("eventId"))
        count = 1
        if event and row.get("url") in event.get("items", []):
            count = max(1, len(event["publisherCoverage"]["families"]))
        tier, risk = profile
        scores[key] = dict(score=credibility(tier, risk, count), tier=tier, risk=risk, families=count)
    return scores
