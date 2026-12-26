"""Offline, read-only disagreement diagnostics. Neither classifier is ground truth."""
from collections import Counter, defaultdict
from datetime import datetime
from math import isfinite

CHANGES = {"change", "denial", "correction"}
RELATIONS = CHANGES | {"new", "repeat", "reaction", "unclear"}
LIMIT = 2


def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.timestamp() if dt.tzinfo else None
    except ValueError:
        return None


def changed(mark):
    return mark.get("kind") in {"development", "number-change", "correction"} or (
        mark.get("kind") in {"confirmation", "official"} and bool(mark.get("delta")))


def compare(feed, results):
    """Compare validated sourceId decisions to the published timeline (which may be capped).

    Exclude ambiguous groups from both rankings. Keep the collector's ordering for the
    baseline and vary just the capped freshness factor in fetch_feeds.build_events.
    """
    events = feed.get("events", [])
    rows = {r["sourceId"]: r for r in feed.get("items", []) if r.get("sourceId")}
    groups = defaultdict(list)
    for row in feed.get("items", []):
        groups[row.get("eventKey")].append(row)
    decisions = {sid: results[sid] for sid in rows if results.get(sid, {}).get("relation") in RELATIONS}
    flags = {name: {"count": 0, "examples": []} for name in (
        "overmerges", "splits", "repeats", "missedChanges", "repeatedMilestones", "reviewDisagreements")}

    def flag(name, sid):
        bucket = flags[name]
        bucket["count"] += 1
        if len(bucket["examples"]) < LIMIT:
            bucket["examples"].append(sid)

    # Parent links can cross the ranked/unranked boundary. Disqualify both sides
    # before ranking so that event order cannot determine eligibility.
    ambiguous = set()
    reviewed = 0
    for sid, decision in decisions.items():
        key = rows[sid].get("eventKey")
        relation = decision["relation"]
        if relation == "repeat":
            flag("repeats", sid)
        if decision.get("review") in RELATIONS:
            reviewed += 1
            if (decision["review"] != relation or
                    decision.get("reviewParent", decision.get("parent")) != decision.get("parent")):
                flag("reviewDisagreements", sid)
                ambiguous.add(key)
        parent = rows.get(decision.get("parent"))
        if relation == "unclear" or (relation != "new" and not parent):
            ambiguous.add(key)
        elif parent and key and parent.get("eventKey") and key != parent["eventKey"]:
            if relation in CHANGES or relation == "repeat":
                flag("splits", sid)
                ambiguous.update((key, parent["eventKey"]))

    ranked, excluded = [], Counter()
    timeline_checked = omitted_changes = 0
    for event in events:
        key = event["key"]
        members = groups[key]
        marks = {m["url"]: m for m in event.get("timeline", []) if m.get("url") and m.get("kind")}
        first = next((r.get("sourceId") for r in members
                      if marks.get(r.get("url"), {}).get("kind") == "first"), None)
        facts = []
        for row in members:
            sid = row.get("sourceId")
            relation = decisions.get(sid, {}).get("relation")
            if not relation:
                continue
            if relation == "new" or relation in CHANGES:
                facts.append(timestamp(row.get("t")))
            if not marks:
                continue
            mark = marks.get(row.get("url"))
            if not mark:
                omitted_changes += relation in CHANGES
                continue
            timeline_checked += 1
            if relation == "new" and sid != first and decisions.get(first, {}).get("relation") == "new":
                flag("overmerges", sid)
                ambiguous.add(key)
            if relation in CHANGES and not changed(mark) and mark.get("kind") != "first":
                flag("missedChanges", sid)
            if relation == "repeat" and changed(mark):
                flag("repeatedMilestones", sid)

        if not event.get("digestEligible", True):
            continue
        ids = {r.get("sourceId") for r in members}
        last, previous = timestamp(event.get("last")), timestamp(event.get("newFactAt"))
        score = event.get("score")
        if not ids or len(ids) != len(members) or len(ids) != event.get("size", len(ids)) or not ids <= decisions.keys():
            excluded["partial"] += 1
        elif key in ambiguous or sum(decisions[s]["relation"] == "new" for s in ids) != 1:
            excluded["ambiguous"] += 1
        elif (None in [last, previous, *facts] or max(previous, *facts) > last
              or not isinstance(score, (int, float)) or not isfinite(score)):
            excluded["missingMetadata"] += 1
        else:
            old = min(12, (last - previous) / 3600)
            new = min(12, (last - max(facts)) / 3600)
            ranked.append({"eventId": event.get("eventId") or key, "score": score,
                           "alternateScore": score * 2 ** ((old - new) / 48),
                           "collectorGapHours": round(old, 2), "alternateGapHours": round(new, 2)})

    alternate = sorted(ranked, key=lambda r: -r["alternateScore"])
    examples = sorted(ranked, key=lambda r: -abs(r["alternateScore"] - r["score"]))
    return {
        "coverage": {"reports": len(rows), "evaluated": len(decisions), "timelineChecked": timeline_checked,
                     "changesOutsideTimeline": omitted_changes},
        "relations": dict(Counter(d["relation"] for d in decisions.values())),
        "statuses": dict(Counter(d["status"] for d in decisions.values()
                                 if d.get("status") in {"reported", "attributed", "disputed", "unknown"})),
        "review": {"compared": reviewed, "agreed": reviewed - flags["reviewDisagreements"]["count"]},
        "flags": flags,
        "ranking": {
            "method": "collectorScore * 2^((collectorGapHours - alternateGapHours)/48), gaps capped at 12h",
            "eligible": len(ranked) + sum(excluded.values()), "compared": len(ranked), "excluded": dict(excluded),
            "baseline": [r["eventId"] for r in ranked[:5]], "alternate": [r["eventId"] for r in alternate[:5]],
            "adjustments": [dict(r, alternateScore=round(r["alternateScore"], 4)) for r in examples[:LIMIT]
                            if r["score"] != r["alternateScore"]],
        },
    }
