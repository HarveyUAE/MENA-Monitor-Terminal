"""Offline source accounting. No audit data is fed back to the news engine."""
from bisect import bisect_left
from collections import Counter, defaultdict
from datetime import timedelta
from hashlib import sha256
import math
from statistics import median

import fetch_feeds as wire
from digest_quality import FAMILIES, family, independent_reports

WINDOW = timedelta(hours=18)
MAX_GAP = timedelta(minutes=45)
GOOGLE = " (via Google News)"
# Only configured names are emitted verbatim in the workflow. Publisher labels
# on individual incoming articles can contain arbitrary third-party text.
KNOWN = (wire.TRUSTED_OUTLETS | {f[0] for f in wire.FEEDS} | set(FAMILIES.values())
         | set(wire.RELIABLE) | set(wire.SRC_ALIAS.values()))


def token(value):
    return sha256(value.encode()).hexdigest()[:16]


def publisher(row):
    return wire.norm_src(row.get("source", "").removesuffix(GOOGLE))


def public(name, local):
    return name if local or name in KNOWN else "Other-" + token(name)


def fresh(feed, now):
    at = wire.to_utc(feed.get("lastSuccessfulCheck"))
    quality = feed.get("coverage") or {}
    return (at and at <= now and quality.get("state") == "fresh" and not quality.get("servedStale")
            and not quality.get("providerDegraded") and not feed.get("curatedOnly")
            and not feed.get("heldTitleKeys") and not feed.get("moderationRevision") and bool(feed.get("items")))


def distribution(minutes):
    """Nearest-rank p90. Always show the sample and avoid tail estimates below ten."""
    ordered = sorted(minutes)
    return dict(timed=len(ordered), median=round(median(ordered), 1) if ordered else None,
                p90=round(ordered[math.ceil(.9 * len(ordered)) - 1], 1) if len(ordered) >= 10 else None,
                over45=sum(x > 45 for x in ordered))


def timing_exclusion(row, clocks, active):
    first, published = row["first"], row["published"]
    pos = bisect_left(clocks, first)
    start = bisect_left(clocks, published)
    if row.get("revisedClock"):
        return "changed-publication"
    if row.get("retitled"):
        return "retitled-url"
    if pos and row.get("arrival") and row["arrival"] <= clocks[pos-1]:
        return "prior-arrival"
    if not start or not pos or first < published:
        return "no-baseline"
    if any(b-a > MAX_GAP for a, b in zip(clocks[start-1:pos], clocks[start:pos+1])):
        return "gap"
    # A newly configured or newly activated backup can import hours of
    # earlier reporting. Do not time that backlog as ordinary delivery.
    if row.get("backup"):
        route = row["backup"], row.get("area")
        if any(route not in active[t] for t in clocks[start-1:pos+1]):
            return "backup-catch-up"
    if row.get("route") == "direct" and row.get("publisher"):
        if row["publisher"] not in active[clocks[start-1]]:
            return "pre-monitoring"


def arrivals(rows, now, local):
    """One observation per URL and exact wording, even after re-entry or re-ranking."""
    observed = defaultdict(list)
    routes = defaultdict(list)
    wording = {}
    for row in rows:
        key = row["title"].casefold()
        wording[key] = min(row["first"], wording.get(key, row["first"]))
    exclusions = Counter()
    delays = []
    for row in rows:
        first, published = row["first"], row["published"]
        if first < now - WINDOW or not row.get("publisher"):
            continue
        observed[row["publisher"]].append(row)
        reason = row.get("timingExclusion")
        if reason:
            exclusions[reason] += 1
        else:
            lag = (first - published).total_seconds() / 60
            delays.append((row, lag))
    timed = defaultdict(list)
    late = []
    for row, lag in sorted(delays, key=lambda pair: -pair[1]):
        timed[row["publisher"]].append(lag)
        routes[row["route"]].append(lag)
        if lag > 45:
            entry = dict(publisher=public(row["publisher"], local), route=row["route"],
                         minutes=round(lag, 1), first=wire.iso(row["first"]), published=wire.iso(row["published"]),
                         earlierWording=wording[row["title"].casefold()] < row["first"],
                         version=token(row["url"] + "\n" + row["title"]))
            if local:
                entry.update(title=row["title"], url=row["url"])
            late.append(entry)
    publishers = []
    for name, versions in sorted(observed.items()):
        publishers.append(dict(publisher=public(name, local), versions=len(versions),
                               routes=dict(Counter(x["route"] for x in versions)), **distribution(timed[name])))
    report = dict(versions=sum(map(len, observed.values())), exclusions=dict(exclusions),
                **distribution([t for _, t in delays]), publishers=publishers, late=late,
                routes={route:distribution(times) for route, times in sorted(routes.items())})

    return report, {(r["url"], r["title"], r["publisher"]):r for r, _ in delays}


def first_support(rows, timed, local):
    """Bound this to today's retained evidence, without following changing event IDs."""
    versions = [timed.get((wire.canonical_url(r["url"]), r["title"], publisher(r))) for r in rows]
    if not all(versions):
        return None
    published = min(x["published"] for x in versions)
    seen = min(x["first"] for x in versions)
    names = sorted({public(x["publisher"], local) for x in versions if x["first"] == seen})
    return dict(published=wire.iso(published), first=wire.iso(seen), publishers=names,
                minutes=(seen - published).total_seconds() / 60)


def evaluate(event, reports):
    """Require complete version-bound membership and reproduce the published count."""
    proof = event.get("evidence") or {}
    if not event.get("digestEligible") or event.get("offTheatre"):
        return "outside", []
    if (proof.get("contest") or proof.get("withheld") or proof.get("status") == "disputed"
            or any(x.get("contested") for x in reports)):
        return "contested-or-withheld", []
    if not proof.get("contestChecked") or not proof.get("provenance") or not event.get("eventId") or not reports:
        return "unverified", []
    pairs = [(x.get("sourceId"), x.get("sourceVersion")) for x in reports]
    if (not all(a and b for a, b in pairs) or len({a for a, _ in pairs}) != len(pairs)
            or sorted(pairs) != sorted(map(tuple, event.get("evidenceSources", [])))
            or any(x.get("eventId") != event["eventId"] for x in reports)):
        return "unverified", []
    if proof.get("official") or any(r.get("evidenceRole") == "official" for r in reports):
        return "official", []
    eligible = sorted((r for r in reports if not r.get("claimRole") and wire.independent_report(r)),
                      key=wire.grade_rank)
    if (any(not publisher(r) or r.get("evidenceRole") not in {"counted", "shared"} for r in eligible)
            or len(independent_reports(eligible)) != proof.get("independentCount")):
        return "unverified", []
    if not eligible:
        return "no-eligible-report", []
    return "assessed", eligible


def dependence(feed, top, local, timed):
    """Hold each ranked claim fixed. Removing a host differs from removing a newsroom."""
    at = feed["lastSuccessfulCheck"]
    above = (top.get("rows") if top.get("lastSuccessfulCheck") == at and top.get("contestChecked") else None)
    ids = {(r.get("id"), r.get("title")) for r in (above or [])}
    groups = defaultdict(list)
    for row in feed["items"]:
        groups[row.get("eventKey")].append(row)
    events = feed.get("events", [])
    event_ids = Counter(e.get("eventId") for e in events)
    keys = Counter(e.get("key") for e in events)
    scope = Counter()
    delays = []
    metrics = {kind: defaultdict(Counter) for kind in ("publisher", "origin")}
    details = []
    for event in events:
        eid, key = event.get("eventId"), event.get("key")
        if not key or keys[key] != 1 or event_ids[eid] != 1:
            scope["unverified"] += 1
            continue
        state, rows = evaluate(event, groups[key])
        scope[state] += 1
        if state != "assessed":
            continue
        count = event["evidence"]["independentCount"]
        on_top = (eid, event["title"]) in ids if above is not None else None
        important = bool(on_top or event.get("severity", 0) >= 3)
        detail = dict(event=token(eid), severity=event.get("severity"), top=on_top, priority=important,
                      status=event["evidence"]["status"], families=count)
        if important and (support := first_support(rows, timed, local)):
            delays.append(support["minutes"])
            support["minutes"] = round(support["minutes"], 1)
            detail["firstSupport"] = support
        if local:
            detail.update(title=event["title"], eventId=eid, links=[r["url"] for r in rows])
        for kind, identify in (("publisher", publisher), ("origin", family)):
            changes = {}
            for name in sorted({identify(r) for r in rows}):
                remaining = [r for r in rows if identify(r) != name]
                after = len(independent_reports(remaining))
                label = public(name, local)
                changes[label] = after
                stats = metrics[kind][label]
                stats["present"] += 1
                if after < count:
                    stats["reduced"] += 1
                    stats["sole"] += after == 0
                    stats["belowTwo"] += count >= 2 and after < 2
                    stats["priority"] += important
                    stats["top"] += bool(on_top)
                elif after > count:
                    # Removing a bridging copy can alter the greedy comparison order.
                    stats["increased"] += 1
            detail[kind] = changes
        details.append(detail)
    priority = sum(row["priority"] for row in details)
    return dict(scope=dict(scope), events=len(events), topChecked=above is not None,
                firstSupport=dict(priority=priority, excluded=priority-len(delays), **distribution(delays)),
                details=details, **{kind: [dict(name=name, **values) for name, values in
                    sorted(stats.items(), key=lambda pair: (-pair[1]["priority"], -pair[1]["reduced"], pair[0]))]
                    for kind, stats in metrics.items()})


def audit(feed, top, indexed, now, local=False):
    clocks, rows, _ = indexed
    at = wire.to_utc(feed.get("lastSuccessfulCheck"))
    if not fresh(feed, now) or now - at > MAX_GAP or not clocks or clocks[-1] != at:
        return dict(status="unavailable")
    traffic, timed = arrivals(rows, now, local)
    return dict(status="ok", edition=wire.iso(at), historyFrom=wire.iso(clocks[0]),
                arrivals=traffic, dependence=dependence(feed, top, local, timed))


def show(value):
    return "–" if value is None else str(value)


def summary(report):
    if report["status"] != "ok":
        return ["### Source audit unavailable", "Latest wire is stale, degraded or missing from history.", ""]
    d, a = report["dependence"], report["arrivals"]
    lines = ["### Ranked claims and their sources", "",
             f"Edition {report['edition']} · {d['events']} indexed events · "
             + " · ".join(f"{n} {k}" for k, n in sorted(d["scope"].items())),
             "For each eligible claim, remove one publisher or reporting origin and recount independent families.",
             "Sole means none remain. Below two means at least two fell to one or zero. These columns can overlap.",
             "Priority counts reductions for severity 3+ or a matching Top Development. A reduction does not imply exclusive reporting.",
             "The full lists and hashed examples are in the job log. The tables show the first 15 by priority.", ""]
    support = d["firstSupport"]
    lines += [f"Priority claims · {support['timed']}/{support['priority']} timed · median {show(support['median'])} min · "
              f"p90 {show(support['p90'])} min · {support['over45']} over 45 min.",
              "From earliest publication to first wire appearance among surviving eligible reports only. "
              "Every supporting headline must have reliable timing. Earlier displaced reports may be absent.", ""]
    if not d["topChecked"]:
        lines += ["Top snapshot unavailable. Priority uses severity only.", ""]
    for kind in ("publisher", "origin"):
        lines += [f"| {kind.title()} | Present | Reduced | Sole | Below two | Priority | Top reductions |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for s in d[kind][:15]:
            lines.append(f"| {s['name']} | {s['present']} | {s.get('reduced',0)} | {s.get('sole',0)} | "
                         f"{s.get('belowTwo',0)} | {s.get('priority',0)} | {s.get('top',0) if d['topChecked'] else '–'} |")
        lines.append("")
    lines += ["### Publication to first observed wire edition", "",
              f"History starts {report['historyFrom']}. Of {a['versions']} article versions first observed in 18 hours, "
              f"{a['timed']} timed · median {show(a['median'])} min · p90 {show(a['p90'])} min · {a['over45']} over 45 min.",
              "Counts are article versions, including later copies. First public availability and first incident detection can differ.",
              "Timing exclusions · " + (", ".join(f"{k} {v}" for k, v in sorted(a["exclusions"].items())) or "none"),
              "A p90 needs ten observations. Publishers are ordered by volume over 45 minutes, with up to 15 shown.", ""]
    for label, stats in (("Route", [dict(publisher=k, **v) for k, v in a["routes"].items()]),
                         ("Publisher", sorted(a["publishers"], key=lambda x: -x["over45"])[:15])):
        lines += [f"| {label} | Timed | Median min | p90 min | Over 45 min |", "|---|---:|---:|---:|---:|"]
        for s in stats:
            lines.append(f"| {s['publisher']} | {s['timed']} | {show(s['median'])} | {show(s['p90'])} | {s['over45']} |")
        lines.append("")
    return lines
