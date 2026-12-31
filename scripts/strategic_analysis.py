"""Editorial watch questions, maritime comparisons and narrow primary-record grouping."""
from datetime import date, datetime, timedelta
import re

JMIC = "https://www.ukmto.org/-/media/ukmto/products/update-127-jmic-advisory-31-dec.pdf?rev=b0f6f546dbb547918393696e5a1ca8dc"
MONTHS = "january february march april may june july august september october november december".split()
TOTAL = re.compile(
    r"(?:(?:jmic|joint maritime information cent(?:er|re)) (?:counts|reports|says) )?"
    r"(?:at least )?([1-9]\d{0,2}) (?:ships|vessels) (?:hit|struck) in (?:the )?(?:strait of )?hormuz "
    r"(?:attacks )?(?:in|since) ([a-z]+)(?: began)?(?:: jmic|, jmic says)?[.]?")


def bulletin(row):
    """Same monthly figure, geography, publication date and named authority only."""
    title = " ".join(row.get("title", "").lower().split())
    match = TOTAL.fullmatch(title)
    if not match or row.get("theatre") != "hormuz":
        return None
    try:
        day = date.fromisoformat(row["t"][:10])
        month = MONTHS.index(match[2]) + 1
    except (KeyError, TypeError, ValueError):
        return None
    if day.month != month:
        return None
    named = "jmic" in title or "joint maritime information" in title or title.endswith(", jmic says")
    # Exact reviewed headline without a credit. Match the figure, never infer its byline.
    related = (day.isoformat() == "2026-12-31" and title ==
               "at least 22 vessels hit in strait of hormuz attacks since december began"
               and row.get("source") == "Middle East Eye")
    if not named and not related:
        return None
    return f"hormuz-{day}-{match[1]}", named


def partition(items):
    groups, rest = {}, []
    for row in items:
        result = bulletin(row)
        if result and not row.get("development"):
            groups.setdefault(result[0], []).append((row, result[1]))
        else:
            rest.append(row)
    merged = []
    for key, pairs in groups.items():
        if not any(named for _, named in pairs):
            rest.extend(r for r, _ in pairs)
            continue
        members = []
        for row, named in pairs:
            row["bulletinKey"] = key
            row["bulletinCredit"] = "JMIC" if named else "unresolved"
            members.append(row)
        merged.append(dict(members=members, identity=None, theatre="hormuz",
                           toks=set().union(*(r["_toks"] for r in members)),
                           countries={k for r in members for k in r.get("countries", [])}))
    return rest, merged


def comparable_days(daily, oil, end):
    """No unseen week or duplicated direction may manufacture a divergence."""
    days = {(end - timedelta(days=i)).isoformat() for i in range(14)}
    directions = [(r["day"], r["direction"]) for r in daily if r["day"] in days]
    if len(set(directions)) != len(directions):
        return False
    if any((d, k) not in directions for d in days for k in ("inbound", "outbound")):
        return False
    observed = [r["day"] for r in oil["days"] if r["day"] in days]
    if len(observed) != len(set(observed)):
        return False
    for start in (0, 7):
        week = {(end - timedelta(days=i)).isoformat() for i in range(start, start + 7)}
        # Require at least three explicitly observed oil days per window.
        if len(week.intersection(observed)) < 3:
            return False
        outbound = sum(r["count"] for r in daily if r["day"] in week and r["direction"] == "outbound")
        tankers = sum(r["crude"]["ships"] + r["petrochem"]["ships"]
                      for r in oil["days"] if r["day"] in week)
        if tankers > outbound:
            return False
    return True


def compare(crossings, current, previous):
    end = date.fromisoformat(current["through"])
    if (crossings["through"] != end.isoformat() or
            previous["through"] != (end - timedelta(days=7)).isoformat()):
        return None
    def week(n, oil):
        b, t = oil["current"], oil["tankers"]
        if (any(type(v) is not int or v < 0 for v in (n, b, t))
                or t > n or bool(b) != bool(t)):
            raise ValueError("inconsistent vessel totals")
        return [n, t, b, round(7*b/t) if t else None]
    a, b = week(crossings["prior"], previous), week(crossings["current"], current)
    rows = [dict(before=x, after=y, change=round(100*(y/x-1), 1) if x and y is not None else None)
            for x, y in zip(a, b)]
    gap = None
    if a[0] and a[2]:
        gap = round(100*(b[0]/a[0] - b[2]/a[2]), 1)
    return dict(through=end.isoformat(), prior=previous["through"], rows=rows, gap=gap)


# Each test has a possible contrary observation. A matching headline is only a reading lead.
CASES = {
    "hormuz": [
        ("Fleet disruption", "Persistent repair delays could restrict lift even as traffic recovers.",
         "Check downtime and loaded volumes. A rapid return to service weakens this case.", "tanker|repair|cargo"),
        ("Different vessel mix", "More small product carriers could explain the same gap.",
         "Compare vessel classes. Falling capacity within each class would challenge this.", "product carrier|crude tanker|oil tanker|VLCC"),
        ("Tracking gaps", "Delayed vessel signals could distort weekly counts.",
         "Recheck revised departures against port records. Stable revisions weaken this case.", r"tracking|AIS\b|transponder")],
    "iran": [
        ("Pressure leads to talks", "Economic strain could encourage concessions.",
         "Look for implemented commitments. Talks alone are insufficient.", "negotiat|concession|diploma"),
        ("Pressure hardens resistance", "Economic costs could reinforce opposition to a deal.",
         "Look for rejected offers. Verified implementation would weaken this view.", "sanction|reject|enrichment"),
        ("Prolonged attrition", "Both sides could absorb costs while keeping channels open.",
         "Track persistent restrictions alongside diplomacy. A durable agreement would challenge this.", "blockade|mediat|ceasefire")],
    "sudan": [
        ("Regional competition", "Nile disputes and port access may shape external involvement.",
         "Look for documented shifts in support after regional agreements. Timing alone is weak evidence.", "nile|ethiopia|port sudan"),
        ("Domestic dynamics", "Local alliances and resources could explain changes in fighting.",
         "Compare changes in territorial control with local deals and external support.", "darfur|khartoum|rsf")],
}
LINKS = [
    ("iran", "hormuz", "Could a breakdown in talks affect transit?", "Compare dated policy changes with departures."),
    ("hormuz", "gulf", "Can alternative routes absorb lost exports?", "Check Fujairah loadings separately from Hormuz."),
    ("iraq", "hormuz", "Could delays at Basra affect Gulf shipments?", "Check loading delays before inferring a transit problem."),
    ("nile", "sudan", "Could water diplomacy affect regional backing?", "Look for changes in documented agreements."),
    ("sudan", "redsea", "Could fighting interrupt Port Sudan operations?", "Check port notices and confirmed closures."),
    ("redsea", "gulf", "Could diversions increase Gulf shipping costs?", "Compare freight quotes and voyage durations."),
]
POSTS = {
    "hormuz": [("political0s", "2138579609016750502"), ("HamidRezaAz", "2136186843624329503")],
    "iran": [("HamidRezaAz", "2138616904201695500"), ("RZimmt", "2138706027994386664")],
    "sudan": [("political0s", "2137974248769761379")],
}


def desk(feed, now):
    checked = datetime.fromisoformat(feed["updated"].replace("Z", "+00:00"))
    fresh = timedelta() <= now - checked <= timedelta(hours=3) and not feed.get("coverage", {}).get("servedStale")
    recent, credits = {}, {}
    for r in feed["items"] if fresh else []:
        try:
            stamp = datetime.fromisoformat(r["t"].replace("Z", "+00:00"))
            if max(stamp, datetime.fromisoformat((r.get("firstSeenAt") or r["t"]).replace("Z", "+00:00"))) > checked:
                continue
            age = now - stamp
        except (KeyError, ValueError, AttributeError, TypeError):
            continue
        if not timedelta() <= age <= timedelta(hours=72) or not r.get("eventKey"):
            continue
        recent.setdefault(r.get("theatre"), []).append(r)
        if (hit := bulletin(r)) and hit[0] == "hormuz-2026-12-31-22":
            credits[r["source"].split(" (via")[0]] = hit[1]
    def count(key, pattern):
        return len({r["eventKey"] for r in recent.get(key, [])
                    if re.search(r"\b(?:" + pattern + ")", r["title"], re.I)}) if fresh else None
    topics = {
        ("iran","hormuz"): "hormuz|tanker|shipping|transit|blockade",
        ("hormuz","gulf"): "fujairah|pipeline|bypass|oil export",
        ("iraq","hormuz"): "basra|iraqi oil|iraq.{0,30}tanker",
        ("nile","sudan"): "nile|ethiopia|gerd|renaissance dam",
        ("sudan","redsea"): "port sudan|sudanese port",
        ("redsea","gulf"): "freight|rerout|diversion|suez|bab el",
    }
    profiles = {}
    for key in sorted({k for a, b, *_ in LINKS for k in (a, b)}):
        profiles[key] = dict(
            cases=[dict(name=n, idea=i, test=t, leads=count(key, p)) for n,i,t,p in CASES.get(key, [])],
            links=[dict(to=b if a == key else a, question=q, watch=w, incoming=b == key,
                        leads=count(b if a == key else a, topics[a,b])) for a,b,q,w in LINKS if key in (a,b)],
            posts=POSTS.get(key, []))
    return dict(version=1, updated=feed["updated"], built=now.isoformat(), fresh=fresh,
                partial=feed.get("coverage", {}).get("state") != "fresh" or any(
                    feed.get("coverage", {}).get(k) for k in ("partialSources", "providerDegraded")), profiles=profiles,
                record=dict(url=JMIC, credits=credits))
