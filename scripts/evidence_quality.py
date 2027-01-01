"""Which leading stories carry an approved update."""
from collections import defaultdict

from news_evidence import lead_identity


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
