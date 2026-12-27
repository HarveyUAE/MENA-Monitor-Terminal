"""Record changes in publisher breadth separately from claim verification."""
import re
from collections import Counter, defaultdict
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


def event_members(feed):
    """Join the current wire by cluster key. eventId survives regrouping and is not membership."""
    groups, legacy = defaultdict(list), {}
    for row in feed.get("items", []):
        if not row.get("url"):
            continue
        if row.get("eventKey"):
            groups[row["eventKey"]].append(row)
        else:
            legacy[row["url"]] = row
    for event in feed.get("events", []):
        # Only unkeyed legacy reports need the display list as a fallback.
        rows = list(groups.get(event.get("key"), ()))
        rows.extend(legacy[url] for url in event.get("items", []) if url in legacy)
        eid = event.get("eventId")
        yield event, [r for r in rows if not eid or not r.get("eventId") or r["eventId"] == eid]


def breadth(reports):
    return classify(sorted(reports, key=lambda x: (x.get("grade") or "Z", x["url"])))


def coverage_log(feed, previous):
    at = feed["checkedAt"]
    cutoff = (datetime.fromisoformat(at.replace("Z", "+00:00")) - timedelta(days=7)).isoformat().replace("+00:00", "Z")
    old = previous.get("publisherCoverage", {})
    if feed.get("moderationRevision") != previous.get("moderationRevision"):
        old = {}
    changes = [x for x in old.get("changes", []) if cutoff <= x["at"] <= at]
    last = {k: v for k, v in old.get("last", {}).items() if cutoff <= v["at"] <= at}
    # Rebase older capped snapshots once so upgrading alone is not a change in reporting.
    if last and not old.get("fullMembership"):
        for event, reports in event_members(previous):
            key = event.get("eventId")
            if (key in last and last[key]["at"] == previous.get("checkedAt")
                    and len(reports) > len(event.get("items", []))):
                last[key] = dict(last[key], label=breadth(reports)["label"])
    counts = Counter()
    stale = feed["coverage"]["servedStale"]
    for event, reports in event_members(feed):
        key = event.get("eventId")
        event["publisherCoverage"] = result = breadth(reports)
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
            "changes": changes, "last": last, "fullMembership": True}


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
    counts = {}
    for event, reports in event_members(feed):
        if event.get("eventId"):
            count = max(1, len(event["publisherCoverage"]["families"]))
            for row in reports:
                counts[row.get("sourceId")] = count
    for row in feed["items"]:
        key = row.get("sourceId")
        name = (row.get("source") or "").removesuffix(" (via Google News)")
        profile = PROFILES.get(ALIASES.get(name, name))
        if not key or not profile:
            continue
        count = counts.get(key, 1)
        tier, risk = profile
        scores[key] = dict(score=credibility(tier, risk, count), tier=tier, risk=risk, families=count)
    return scores


def story_history(feed, archive, now, holds):
    """Select dated reporting milestones without carrying old claims into the live feed."""
    from fetch_feeds import canonical_url, to_utc, title_key, news_url_allowed
    from fetch_feeds import GENERIC_TOKENS, INCIDENT_COMMON
    from news_evidence import alignment_terms

    if (holds or feed.get("curatedOnly") or archive.get("curatedOnly") or archive.get("version") != 1
            or archive.get("moderationRevision", "") != feed.get("moderationRevision", "")):
        return {}
    live = {canonical_url(x["url"]): x for x in feed["items"]}
    by_id = defaultdict(dict)
    for row in archive.get("items", []):
        url = canonical_url(row.get("url"))
        if url and url not in live and row.get("eventId"):
            by_id[row["eventId"]][url] = row
    result = {}
    # Numbers are compared only for a specific reporting interval. A different
    # interval may reflect different definitions, dates or sources.
    interval = re.compile(r"\b(?:visit\w*|first time)\b.{0,50}?\b(?:in|after|for) (\d{1,3}) years\b", re.I)
    for event, members in event_members(feed):
        eid = event.get("eventId")
        if not eid or not event.get("digestEligible", True):
            continue
        current = [x for x in members if x.get("eventId") == eid and x.get("sourceId")]
        if not current:
            continue
        anchor = alignment_terms(event["title"])
        rows = []
        for row in [*current, *by_id[eid].values()]:
            date = to_utc(row.get("t"))
            title = row.get("title", "")
            if (not date or not now - timedelta(days=7) <= date <= now or not row.get("source")
                    or not title_key(title) or not news_url_allowed(row, holds)
                    or conflict(event["title"], title) or len(anchor & alignment_terms(title)) < 2):
                continue
            if canonical_url(row["url"]) not in live:
                detail = (anchor & alignment_terms(title)) - GENERIC_TOKENS - INCIDENT_COMMON
                if len(detail - {"palestine", "strike", "kill", "war", "force", "new", "for"}) < 2:
                    continue
            rows.append(row)
        rows.sort(key=lambda x: (x["t"], "via Google News" in x["source"]))
        distinct = {}
        for row in rows:
            distinct.setdefault(title_key(row["title"]), row)
        rows = list(distinct.values())
        if len(rows) < 2:
            continue
        numbers = {}
        for i, row in enumerate(rows):
            match = interval.search(row["title"])
            if match:
                numbers.setdefault(match[1], i)
        compare = list(numbers.values())[:2] if len(numbers) > 1 else []
        chosen = {0, len(rows)-1, *compare}
        # Prefer distinct reporting days before filling remaining slots by recency.
        days = {rows[i]["t"][:10] for i in chosen}
        for i in reversed(range(len(rows))):
            if len(chosen) < 5 and rows[i]["t"][:10] not in days:
                chosen.add(i)
                days.add(rows[i]["t"][:10])
        for i in reversed(range(len(rows))):
            if len(chosen) < 5:
                chosen.add(i)
        selected = []
        for i in sorted(chosen):
            row = rows[i]
            if canonical_url(row["url"]) in live:
                ref = {"sourceId": row["sourceId"]}
            else:
                ref = {k: row[k] for k in ("url", "title", "source", "t")}
            if i in compare:
                ref["years"] = interval.search(row["title"])[1]
            selected.append(ref)
        result[eid] = {"distinct": len(rows), "reports": selected}
    return result
