"""Offline reconciliation, not a second confirmation or a newsroom latency estimate.

UKMTO has two collection paths. Compare the latest UUID per numbered notice.
NGA independently names some ships. A literal mention is only a review hint.
"""
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median
from urllib.parse import unquote

from fetch_feeds import Holds, moderation_url, news_url_allowed

BASE = "https://www.ukmto.org/recent-incidents"
NGA = "https://msi.nga.mil/NavWarnings"
UUID = re.compile(re.escape(BASE) + r"(?:#|\?incident=)([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12})", re.I)
NOTICE = re.compile(r"ukmto:(\d{1,3})(?:-(\d{2}))?:(\d{4})")
WARNING = re.compile(r"(?:HYDROPAC|HYDROLANT|NAVAREA (?:IV|XII)) \d{1,6}/\d{4}")
SHIP = re.compile(r"\b(?:M/V|M/T|MV|MT|VESSEL|TANKER)\s+([A-Z0-9][A-Z0-9 '-]{1,49}?) "
                  r"(?:SUFFERED|WAS|HAS|IS|REPORTED|UNDERWAY|ON FIRE)\b")
WEEK = timedelta(days=7)
FRESH = timedelta(minutes=90)
GRACE = timedelta(minutes=45)
LIMIT = 40


def _time(value):
    if not isinstance(value, str) or "T" not in value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError, OverflowError):
        return None


def _fresh(value, now, limit=FRESH):
    stamp = _time(value)
    return bool(stamp and now-limit <= stamp <= now)


def _unavailable(reason):
    return dict(status="unavailable", reason=reason)


def _bounded(rows):
    return dict(details=rows[:LIMIT], omitted=max(0, len(rows)-LIMIT))


def _uuid(row):
    match = UUID.fullmatch(str(row.get("url", "")))
    return match[1].lower() if match else ""


def _allowed(row, holds):
    if row.get("curated") or not news_url_allowed(row, holds):
        return False
    key = _uuid(row)
    if key:
        return not any(u in holds for u in (BASE, BASE+"#"+key, BASE+"?incident="+key))
    return True


def member(event, item):
    """Current evidenceSources is complete. The list of URLs is only a preview."""
    if not event.get("key") or item.get("eventKey") != event["key"] or item.get("eventId") != event.get("eventId"):
        return False
    if "evidenceSources" in event:
        pair = (item.get("sourceId"), item.get("sourceVersion"))
        return all(pair) and any(tuple(source) == pair for source in event["evidenceSources"])
    return bool(item.get("url") and item["url"] in (event.get("items") or []))


def _rank(feed, item):
    if item.get("claimRole") or item.get("digestEligible") is False:
        return None
    positions = [index for index, event in enumerate(feed["events"], 1)
                 if member(event, item)
                 and not event.get("claimRole") and event.get("digestEligible") is not False]
    return positions[0] if len(positions) == 1 else None


def _batches(rows):
    # Initial imports can assign one observation clock to many historical issues.
    buckets = defaultdict(set)
    for row in rows:
        if _uuid(row):
            buckets[row.get("firstSeenAt")].add(_uuid(row))
    return {stamp for stamp, keys in buckets.items() if len(keys) >= 3}


def _minutes(row, published, checked, batches):
    seen = _time(row.get("firstSeenAt"))
    if (not seen or not published <= seen <= checked or row.get("firstSeenAt") in batches
            or row.get("backfill") or row.get("backfilled") or row.get("precision") == "day"
            or ("t" in row and _time(row["t"]) != published)):
        return None
    return (seen-published).total_seconds()/60


def _stats(values):
    valid = [v for v in values if v is not None]
    return dict(samples=len(valid), excluded=len(values)-len(valid),
                medianMinutes=round(median(valid), 1) if valid else None,
                maxMinutes=round(max(valid), 1) if valid else None)


def _ukmto(feed, situation, now, holds):
    source = situation.get("sources", {}).get("ukmto", {})
    health = [v for v in feed.get("health", {}).values() if v.get("name") == "UKMTO"]
    if (situation.get("curatedOnly") or not _fresh(situation.get("checkedAt"), now)
            or source.get("status") != "ok" or source.get("url", BASE) != BASE or not _fresh(source.get("checkedAt"), now)
            or not _fresh(source.get("lastSuccessAt"), now) or len(health) != 1
            or health[0].get("status") not in ("ok", "unchanged") or health[0].get("fails")
            or not _fresh(health[0].get("lastOk"), now)):
        return _unavailable("ukmto-check")
    checked = _time(source["lastSuccessAt"])
    wire_check = _time(health[0]["lastOk"])
    if (checked > _time(source["checkedAt"]) or _time(source["checkedAt"]) > _time(situation["checkedAt"])
            or wire_check > _time(feed["checkedAt"])):
        return _unavailable("ukmto-clock")

    reports = [row for event in situation["events"] for row in event["reports"]
               if row.get("source") == "ukmto" and row.get("notice")]
    groups, blocked, wire = defaultdict(dict), set(), defaultdict(list)
    for row in feed["items"]:
        key = _uuid(row)
        if key and not _allowed(row, holds):
            blocked.add(key)
        elif key and row.get("source") == "UKMTO" and row.get("label") == "official":
            wire[key].append(row)
    owners = {}
    for row in reports:
        notice, key = row["notice"], _uuid(row)
        published = _time(row.get("publishedAt"))
        m = NOTICE.fullmatch(notice)
        if (not key or str(row.get("recordId")).lower() != "ukmto:"+key or not m or not published
                or not 1 <= int(m[1]) <= 999 or (m[2] and m[2] != m[3][-2:])
                or published > checked or published.year != int(m[3]) or row.get("kind") != "official"
                or row.get("publisher") != "UKMTO"):
            return _unavailable("ukmto-record")
        notice = f"ukmto:{int(m[1])}:{m[3]}"
        if owners.setdefault(key, notice) != notice:
            return _unavailable("ukmto-record")
        if published < now-WEEK:
            continue
        if not _allowed(row, holds):
            blocked.add(key)
        group = groups[notice]
        if key in group and group[key] != row:
            return _unavailable("ukmto-conflict")
        group[key] = row

    wire_batches, monitor_batches = _batches(feed["items"]), _batches(reports)
    details, monitor_lags, wire_lags = [], [], []
    for notice, group in groups.items():
        if not blocked.isdisjoint(group):
            continue
        latest = max(_time(r["publishedAt"]) for r in group.values())
        keys = [k for k, r in group.items() if _time(r["publishedAt"]) == latest]
        if len(keys) != 1:
            return _unavailable("ukmto-conflict")
        key = keys[0]
        record = group[key]
        candidates = wire[key]
        amendment = len(group) > 1 or bool(re.match(r"UPDATE \d+", record.get("excerpt") or "", re.I))
        state = "missing" if wire_check >= latest+GRACE else "pending"
        rank = lag = None
        monitor = _minutes(record, latest, checked, monitor_batches)
        if candidates:
            if len(candidates) != 1:
                return _unavailable("ukmto-conflict")
            item = candidates[0]
            if _time(item.get("publishedAt")) != latest or latest > wire_check:
                monitor = None
            else:
                lag = _minutes(item, latest, wire_check, wire_batches)
            state, rank = "matched", _rank(feed, item)
            wire_lags.append(lag)
        monitor_lags.append(monitor)
        details.append((latest, dict(notice=notice, amendment=amendment, state=state, rank=rank,
                                     wireMinutes=round(lag, 1) if lag is not None else None,
                                     monitorMinutes=round(monitor, 1) if monitor is not None else None)))
    rows = [r for _, r in sorted(details, key=lambda pair: pair[0], reverse=True)]
    counts = {state: sum(r["state"] == state for r in rows) for state in ("matched", "pending", "missing")}
    return dict(status="ok", notices=len(rows), ranked=sum(r["rank"] is not None for r in rows),
                amendments=sum(r["amendment"] for r in rows), **counts, **_bounded(rows),
                lag=dict(wire=_stats(wire_lags), monitor=_stats(monitor_lags)))


def _nga(feed, official, now, holds):
    warnings = official.get("warnings", {})
    if (official.get("curatedOnly") or warnings.get("curatedOnly") or warnings.get("ok") is not True or warnings.get("url") != NGA or NGA in holds
            or not _fresh(warnings.get("checkedAt"), now, timedelta(hours=9))
            # NGA dates its lists once a day, about 15:30 UTC, so nine hours here refused a good list most of the day.
            or not _fresh(warnings.get("asOf"), now, timedelta(hours=33))):
        return _unavailable("nga-check")
    checked = _time(warnings["checkedAt"])
    records = {}
    hidden = {unquote(u[len(NGA)+1:]).upper() for u in holds if u.startswith(NGA+"#")}
    for warning in warnings["items"]:
        if warning.get("kind") != "threat":
            continue
        code = warning["id"]
        issued = _time(warning.get("issuedAt"))
        if (not WARNING.fullmatch(code) or not issued or issued > checked
                or int(code[-4:]) != issued.year):
            return _unavailable("nga-record")
        until = _time(warning.get("until"))
        if issued < now-WEEK or (warning.get("until") and (not until or until <= now)):
            continue
        if not _allowed(dict(warning, url=warning.get("url", NGA)), holds):
            hidden.add(code)
            continue
        if records.setdefault(code, warning) != warning:
            return _unavailable("nga-conflict")
    for code in hidden:
        records.pop(code, None)
    reports = [r for r in feed["items"] if r.get("url") and _allowed(r, holds) and not r.get("claimRole")
               and _fresh(r.get("publishedAt"), now, WEEK)]
    details = []
    for code, r in sorted(records.items(), key=lambda pair: pair[1]["issuedAt"], reverse=True):
        names = SHIP.findall(" ".join(r["text"].upper().split()))
        if len(names) != 1 or names[0] in {"VESSEL", "TANKER", "SHIP", "UNKNOWN", "CARGO"}:
            continue
        pattern = re.compile(r"(?<!\w)" + re.escape(names[0]) + r"(?!\w)", re.I)
        if any(pattern.search(i.get("title") or "") for i in reports):
            state = "headline"
        elif any(pattern.search(i.get(k) or "") for i in reports for k in ("summary", "snippet")):
            state = "textOnly"
        else:
            state = "unmatched"
        details.append(dict(id=code, state=state))
    counts = {state: sum(r["state"] == state for r in details) for state in ("headline", "textOnly", "unmatched")}
    return dict(status="ok", threats=len(records), named=len(details), **counts, **_bounded(details))


def assess(feed, situation, official, now, holds=frozenset()):
    """Compare only usable current snapshots. Never echo publisher text or URLs."""
    if not isinstance(feed, dict) or not isinstance(feed.get("coverage"), dict):
        return {k: _unavailable("invalid-input") for k in ("ukmto", "nga")}
    coverage = feed["coverage"]
    if (feed.get("curatedOnly") or coverage.get("state") != "fresh" or coverage.get("servedStale")
            or coverage.get("providerDegraded") or not _fresh(feed.get("checkedAt"), now)
            or not _fresh(feed.get("lastSuccessfulCheck"), now)
            or _time(feed["lastSuccessfulCheck"]) > _time(feed["checkedAt"])):
        return {k: _unavailable("wire-check") for k in ("ukmto", "nga")}
    if not isinstance(feed.get("heldTitleKeys", []), list) or not all(
            isinstance(key, str) for key in feed.get("heldTitleKeys", [])):
        return {k: _unavailable("invalid-input") for k in ("ukmto", "nga")}
    titles = set(feed.get("heldTitleKeys", [])) | set(getattr(holds, "titles", ()))
    policy = Holds([moderation_url(url) for url in holds], titles)
    for url in holds:
        if key := _uuid({"url": url}):
            policy.add(BASE+"#"+key)
    results = {}
    for key, check, source in (("ukmto", _ukmto, situation), ("nga", _nga, official)):
        try:
            results[key] = check(feed, source, now, policy)
        except (KeyError, TypeError, AttributeError, ValueError):
            results[key] = _unavailable("invalid-input")
    return results
