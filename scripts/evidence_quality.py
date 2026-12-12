"""Record one fresh production measurement per Dubai day and assemble a deterministic review sample."""
from collections import defaultdict
from datetime import date, timedelta, timezone

from fetch_feeds import to_utc
from news_evidence import citations

DUBAI = timezone(timedelta(hours=4))
RECORD_AFTER_HOUR = 11
TARGET = 0.8


def ranked(feed):
    return sorted(feed.get("events", []), key=lambda event: event.get("score", 0), reverse=True)


def claims_by_event(feed):
    claims = defaultdict(list)
    for row in feed.get("items", []):
        claim = row.get("approvedUpdate")
        key = row.get("eventKey")
        if isinstance(claim, dict) and key and claim.get("sourceVersion") == row.get("sourceVersion"):
            claims[key].append(claim)
    return claims


def coverage(feed):
    top = ranked(feed)[:10]
    claims = claims_by_event(feed)
    return {
        "topEvents": len(top),
        "withUpdate": sum(bool(claims[event["key"]]) for event in top),
        "withReviewedUpdate": sum(any(claim.get("kind") == "reviewed-claim" for claim in claims[event["key"]])
                                  for event in top),
    }


def record_day(ledger, feed):
    rows = dict((ledger or {}).get("days", {}))
    stamp = to_utc(feed.get("checkedAt"))
    if (not stamp or feed.get("checkedAt") != feed.get("lastSuccessfulCheck")
            or feed.get("newsEvidenceSchema") != 2):
        return ledger
    local = stamp.astimezone(DUBAI)
    day = local.date().isoformat()
    if local.hour < RECORD_AFTER_HOUR or not ranked(feed):
        return ledger
    measured = {"checkedAt": feed["checkedAt"], **coverage(feed)}
    existing = rows.get(day)
    if existing and measured["checkedAt"] <= (existing.get("latest") or existing)["checkedAt"]:
        return ledger
    if existing:
        minimum = existing.get("lowest") or {key: existing[key] for key in measured}
        if measured["withUpdate"] < minimum["withUpdate"]:
            minimum = measured
        rows[day] = {**existing, "latest": measured, "lowest": minimum,
                     "observations": existing.get("observations", 1) + 1}
    else:
        rows[day] = {**measured, "latest": measured, "lowest": measured, "observations": 1}
    rows = dict(sorted(rows.items())[-30:])
    last_seven = list(rows.items())[-7:]
    contiguous = (len(last_seven) == 7
        and (local.date() - date.fromisoformat(last_seven[0][0])).days == 6)
    return {"version": 1, "days": rows, "gate": {
        "days": len(last_seven), "complete": contiguous and all(row["topEvents"] == 10 for _, row in last_seven),
        "dailyTarget": TARGET,
        "daysMeetingTarget": sum(row["topEvents"] == 10 and row["withUpdate"] >= 10 * TARGET for _, row in last_seven),
    }}


def audit_sample(feeds, limit=100):
    """Round-robin across theatre and outcome. A fixed rank order breaks ties within a stratum."""
    strata, seen = defaultdict(list), set()
    for feed in feeds:
        claims = claims_by_event(feed)
        sources = {row["approvedUpdate"]["claimId"]: citations(row) for row in feed.get("items", [])
                   if row.get("approvedUpdate")}
        for index, event in enumerate(ranked(feed), 1):
            revision = event.get("evidenceRevision")
            if not revision or revision in seen:
                continue
            seen.add(revision)
            group = claims[event["key"]]
            outcome = "reviewed" if any(r.get("kind") == "reviewed-claim" for r in group) else "excerpt" if group else "headline"
            strata[(event.get("theatre") or "other", outcome)].append({
                "snapshot": feed.get("checkedAt"), "rank": index, "eventId": event.get("eventId"),
                "revision": revision, "theatre": event.get("theatre"), "outcome": outcome,
                "title": event["title"], "links": [r["url"] for r in event.get("timeline", [])[:4]],
                "claims": [{"id": claim["claimId"], "text": claim["text"], "citations": sources.get(claim["claimId"], [])}
                           for claim in group],
            })
    sample = []
    for index in range(max(map(len, strata.values()), default=0)):
        for _, group in sorted(strata.items()):
            if index < len(group):
                sample.append(group[index])
                if len(sample) == limit:
                    return sample
    return sample


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshots", nargs="+", type=Path)
    args = parser.parse_args()
    print(json.dumps(audit_sample([json.loads(path.read_text()) for path in args.snapshots]),
                     ensure_ascii=False, indent=2))
