"""Financial issuer intake and published citations, one aggregate snapshot per UTC day."""
from datetime import datetime, timedelta, timezone
import json

from ai_drafts import iso, parse_time
from atomic_io import write_json
import financial_records as finance
from fetch_feeds import held_news_urls
from refresh_risk import COUNTRIES, DIMS, DRAFT_AGE

PATH = finance.PATH.with_name("issuer-coverage.json")


def cited(card, dim, assessed, holds):
    entry = (card.get("dimensionEvidence") or {}).get(dim)
    if not isinstance(entry, dict):
        return None
    if entry.get("status") != "cited":
        return False if entry.get("status") in {"uncited", "carried", "withdrawn"} else None
    ref = entry.get("lastSource") or {}
    key = ref.get("issuerId")
    if not key:
        return False
    spec = finance.SOURCES.get(key)
    title = ref.get("title") or ""
    date = ref.get("publishedAt") or ""
    reviewed = parse_time(entry.get("reviewedOn"))
    published = parse_time(date)
    if (not spec or spec.kind == "company" or spec.country != card["id"] or ref.get("publisher") != spec.publisher
            or ref.get("issuerDimension") != dim or ref.get("url") != (card.get("src") or {}).get(dim)
            or not title.startswith(finance.COUNTRY[spec.country] + " · ")
            or entry.get("supportedOn") != date[:10] or not reviewed or not published
            or not assessed - timedelta(days=7) <= published <= assessed
            or not max(iso(assessed - DRAFT_AGE)[:10], date[:10]) <= entry.get("reviewedOn") <= iso(assessed)[:10]):
        return False
    row = finance.normalize(key, title.split(" · ", 1)[1], ref.get("url"), date, ref.get("excerpt", ""), assessed)
    return bool(row and finance.allowed(row, holds) and finance.issuer_dimension(key, row) == dim)


def build(doc, score, previous, now, holds):
    assessed = parse_time(score.get("asOf"))
    cards = score.get("countries") or []
    if (not assessed or assessed > now or len(cards) != len(COUNTRIES)
            or {c["id"] for c in cards} != COUNTRIES):
        raise ValueError("Invalid country assessment")
    cells = {}
    for card in cards:
        code = card["id"]
        cells[code] = dict(eligible=[], cited=[], unknown=[], checked=0, registered=0)
        for dim in DIMS:
            state = cited(card, dim, assessed, holds)
            if state is None:
                cells[code]["unknown"].append(dim)
            elif state:
                cells[code]["cited"].append(dim)
    expiries = []
    for key, spec in finance.SOURCES.items():
        if spec.kind == "company":
            continue
        cell = cells[spec.country]
        cell["registered"] += 1
        success = finance.fresh_check(doc, key, now)
        if success:
            cell["checked"] += 1
            expiries.append(success + timedelta(hours=24))
    for report in finance.reports(doc, now, holds):
        cell = cells[report["country"]]
        if report["dimension"] not in cell["eligible"]:
            cell["eligible"].append(report["dimension"])
        expiries.append(parse_time(report["publishedAt"]) + timedelta(days=7))
    day = iso(now)[:10]
    history = {}
    for point in previous.get("history", []):
        if (isinstance(point, dict) and set(point) == {"day", "eligible", "cited", "unknown", "checked", "registered"}
                and isinstance(point["day"], str) and iso(now - timedelta(days=29))[:10] <= point["day"] < day
                and all(type(v) is int and 0 <= v <= 120 for k, v in point.items() if k != "day")):
            history[point["day"]] = point
    counts = {k: sum(len(c[k]) for c in cells.values()) for k in ("eligible", "cited", "unknown")}
    counts.update({k: sum(c[k] for c in cells.values()) for k in ("checked", "registered")})
    if not counts["checked"]:
        raise ValueError("No fresh issuer checks")
    history[day] = dict(counts, day=day)
    return dict(version=1, assessedAt=score["asOf"], asOf=iso(now), validUntil=iso(min(expiries)),
                cells=cells, history=[history[k] for k in sorted(history)])


if __name__ == "__main__":
    now = datetime.now(timezone.utc)
    score = dict(json.loads(PATH.with_name("desk.json").read_text())["cols"]["scorecards"])["latest"]
    try:
        previous = json.loads(PATH.read_text())
    except (OSError, ValueError):
        previous = {}
    try:
        result = build(finance.read(finance.PATH), score, previous, now, held_news_urls())
    except ValueError:
        # Keep only historical aggregates. No current counts on an outage or hold error.
        print("::warning::Financial issuer coverage is unavailable")
        result = dict(version=1, history=previous.get("history", []))
    write_json(PATH, result, separators=(",", ":"))
