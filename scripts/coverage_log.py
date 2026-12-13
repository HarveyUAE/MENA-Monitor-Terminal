"""Record changes in publisher breadth separately from claim verification."""
from collections import Counter
from datetime import datetime, timedelta
from digest_quality import independent_sources, family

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
