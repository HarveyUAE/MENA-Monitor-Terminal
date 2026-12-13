"""Track scheduled production coverage and assemble a deterministic editorial review sample."""
from collections import defaultdict
from datetime import datetime, time, timedelta, timezone

from fetch_feeds import to_utc
from news_evidence import citations, lead_identity

DUBAI = timezone(timedelta(hours=4))
INTERVAL = timedelta(minutes=15)
OBSERVATIONS_PER_DAY = int(timedelta(days=1) / INTERVAL)
TARGET = 0.8


def ranked(feed):
    return sorted(feed.get("events", []), key=lambda event: event.get("score", 0), reverse=True)


def claims_by_event(feed):
    claims = defaultdict(list)
    titles = {e["key"]: e.get("title") for e in feed.get("events", [])}
    for row in feed.get("items", []):
        claim = row.get("approvedUpdate")
        key = row.get("eventKey")
        if isinstance(claim, dict) and key and claim.get("sourceVersion") == row.get("sourceVersion"):
            if (claim.get("kind") == "publisher-excerpt" and titles.get(key)
                    and lead_identity(row.get("title")) != lead_identity(titles[key])):
                continue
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


def meets_target(reading):
    return bool(reading and reading["topEvents"] == 10
                and reading["withUpdate"] / reading["topEvents"] >= TARGET)


def summarize_day(readings, day, as_of):
    start = datetime.combine(day, time.min, DUBAI)
    elapsed = min(OBSERVATIONS_PER_DAY, max(0, int((as_of - start) // INTERVAL)))
    samples = list(readings.values())
    latest = max(samples, key=lambda row: to_utc(row["checkedAt"]), default=None)
    lowest = min(samples, key=lambda row: row["withUpdate"] / row["topEvents"]
                 if row["topEvents"] else 0, default=None)
    passing = sum(map(meets_target, samples))
    overdue = sum(to_utc(slot) < start + elapsed * INTERVAL for slot in readings)
    return {
        "latest": latest, "lowest": lowest, "sampleCount": len(readings),
        "observationsMeetingTarget": passing, "scheduledObservations": OBSERVATIONS_PER_DAY,
        "missingObservations": elapsed - overdue,
        "pendingObservations": OBSERVATIONS_PER_DAY - elapsed - (len(readings) - overdue),
        "shareMeetingTarget": passing / OBSERVATIONS_PER_DAY,
        "meetsTarget": elapsed == OBSERVATIONS_PER_DAY and meets_target(latest)
        and passing / OBSERVATIONS_PER_DAY >= TARGET,
    }


def score_window(days, as_of):
    today = as_of.astimezone(DUBAI).date()
    if days:
        start = datetime.fromisoformat(min(days)).date()
    else:
        start = today
    end = max(today, start + timedelta(days=7))
    window = [end - timedelta(days=offset) for offset in range(7, 0, -1)]
    report = {
        day.isoformat(): summarize_day(days.get(day.isoformat(), {}).get("readings", {}), day, as_of)
        for day in window
    }
    accrued = sum(day < today for day in window)
    observed = sum(bool(row["sampleCount"]) for row in report.values())
    passing = sum(row["observationsMeetingTarget"] for row in report.values())
    scheduled = len(window) * OBSERVATIONS_PER_DAY
    complete = accrued == 7 and observed == 7
    return {
        "asOf": as_of.isoformat(), "accruedDays": accrued, "pendingDays": 7 - accrued,
        "daysWithObservations": observed, "complete": complete, "dailyTarget": TARGET,
        "scheduledObservations": scheduled, "observationsMeetingTarget": passing,
        "shareMeetingTarget": passing / scheduled,
        "daysMeetingTarget": sum(row["meetsTarget"] for row in report.values()),
        "passed": complete and passing / scheduled >= TARGET,
        "daily": report,
    }


def record_day(ledger, feed):
    ledger = ledger or {}
    stamp = to_utc(feed.get("checkedAt"))
    if not stamp or feed.get("newsEvidenceSchema") != 2:
        return ledger
    version = ledger.get("version")
    rows = dict(ledger.get("days", {})) if version == 2 else {}
    legacy = ledger.get("legacyDays", {}) if version == 2 else ledger.get("days", {})
    previous = to_utc((ledger.get("gate") or {}).get("asOf"))
    as_of = max(stamp, previous) if previous else stamp
    day = stamp.astimezone(DUBAI).date().isoformat()
    readings = dict(rows.get(day, {}).get("readings", {}))
    slot = stamp.replace(minute=(stamp.minute // 15) * 15, second=0, microsecond=0).isoformat()
    if feed["checkedAt"] == feed.get("lastSuccessfulCheck"):
        existing = readings.get(slot)
        if not existing or stamp > to_utc(existing["checkedAt"]):
            readings[slot] = {"checkedAt": feed["checkedAt"], **coverage(feed)}
    # Keep empty days so failed collections count as missing rather than delaying the window.
    rows[day] = {"readings": readings}
    rows = dict(sorted(rows.items())[-30:])
    for key, row in rows.items():
        local_day = datetime.fromisoformat(key).date()
        rows[key] = {**row, **summarize_day(row["readings"], local_day, as_of)}
    return {"version": 2, "days": rows, "legacyDays": legacy, "gate": score_window(rows, as_of)}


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
