"""Measure source coverage separately from accuracy against a captured feed snapshot."""
import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

from news_evidence import extract_update
from evidence_quality import coverage


def measure(feed):
    rows = feed.get("items", [])
    events = sorted(feed.get("events", []), key=lambda row: row.get("score", 0), reverse=True)
    candidates = defaultdict(list)
    reasons = Counter()
    for row in rows:
        excerpt, reason = extract_update(row)
        if excerpt:
            candidates[row.get("eventKey")].append(row)
        else:
            reasons[reason] += 1
    top = events[:10]
    return {
        "asOf": feed.get("checkedAt"),
        "reports": len(rows),
        "reportsWithoutDescription": sum(not row.get("summary") for row in rows),
        "candidateExcerpts": sum(map(len, candidates.values())),
        "topEvents": len(top),
        "topEventsWithCandidateExcerpt": sum(bool(candidates[row["key"]]) for row in top),
        "topEventsWithPublishedUpdate": coverage(feed)["withUpdate"],
        "topEventsWithReviewedUpdate": coverage(feed)["withReviewedUpdate"],
        "eventsWithCandidateExcerpt": sum(bool(candidates[row["key"]]) for row in events),
        "rankedEvents": len(events),
        "withheldByReason": dict(sorted(reasons.items())),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("snapshot", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(json.loads(args.snapshot.read_text())), indent=2))
