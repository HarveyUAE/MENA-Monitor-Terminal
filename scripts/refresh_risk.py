"""Refresh country scores and regional levels independently from the news collection clock."""
import json
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

import theatre_levels as levels
from ai_drafts import DraftError, Models, extract_json, iso, now_utc, parse_time, tidy
from atomic_io import write_json
from fetch_feeds import held_news_urls, news_url_allowed, sports_feature, tag_geo
from sync_desk import _parse_ts, record_level_history, stamp_level_changes

DATA = Path(__file__).resolve().parents[1] / "data"
COUNTRIES = set("AE SA QA KW OM BH EG IQ JO IR IL TR LB SD YE SY LY TN DZ MA".split())
DIMS = ("political", "security", "macro", "fx", "energy", "credit")


def source(row):
    return {k: row[k] for k in ("title", "url", "publisher", "publishedAt")}


def country_reports(feed, archive, now, holds):
    groups = {key: [] for key in COUNTRIES}
    seen = {key: set() for key in COUNTRIES}
    for row in feed["items"] + archive["items"]:
        title, url = row["title"], row["url"]
        stamp = parse_time(row.get("publishedAt") or row["t"])
        if not (stamp and now - timedelta(days=7) <= stamp <= now and levels.strong(row)
                and url.startswith("https://") and news_url_allowed(row, holds) and not sports_feature(title)):
            continue
        for key in set(tag_geo(title)[0]) & COUNTRIES:
            story = row.get("eventKey") or row.get("story") or url
            if story in seen[key] or len(groups[key]) >= 12:
                continue
            seen[key].add(story)
            groups[key].append(dict(title=title, url=url, publisher=row["source"], origin=row.get("reportingOrigin") or row["source"], publishedAt=iso(stamp),
                                    note=tidy(row.get("summary"), 400), id=len(groups[key])+1))
    return groups


def country_prompt(cards, reports, anchors):
    data = {c["id"]: {"name": c["name"], "prior": {k: c[k] for k in DIMS},
                      "priorAnalysis": c["why"],
                      "reports": [{k: v for k, v in r.items() if k != "url"} for r in reports[c["id"]]]}
            for c in cards}
    return """Reassess all six dimensions for every economy from the past week's evidence.
Keep prior structural values unless new evidence directly supports a change. Mentions alone, claims,
foreign incidents or lack of reporting do not justify a change. Changes are limited to one point per
dimension per review. Use integer scores from 1 to 10. Explain the main risk or why to hold in one
short sentence, without numbers. Cite relevant local report IDs even for holds when available.
Use changes only for changed dimensions, with a short, specific reason and the local report ID.
For no changes use an empty object. Return exactly this shape for all supplied country codes:
{"countries":{"AE":{"note":"...","refs":[1],"changes":{"energy":{"value":6,"ref":1,"why":"..."}}}}}
Anchors and evidence: """ + json.dumps([anchors, data], ensure_ascii=False)


def update_country(card, opinion, rows, prior_date):
    if not isinstance(opinion, dict) or not isinstance(opinion.get("changes"), dict):
        raise DraftError("Incomplete country response")
    available = {r["id"]: r for r in rows}
    refs = levels.cited(opinion.get("refs"), available)
    note = tidy(opinion.get("note"), 400)
    if not note:
        raise DraftError("Missing country assessment")
    card.setdefault("basisDates", {d: prior_date for d in DIMS})
    changed = []
    for dim, proposal in opinion["changes"].items():
        if dim not in DIMS or not isinstance(proposal, dict):
            continue
        value, ref = proposal.get("value"), proposal.get("ref")
        row = available.get(ref) if type(ref) is int else None
        reason = tidy(proposal.get("why"), 300)
        if not (row and reason and type(value) is int and 1 <= value <= 10
                and abs(value-card[dim]) == 1 and levels.grounded(reason, [row])):
            continue
        card[dim] = value
        card["why"][dim] = reason
        card.setdefault("src", {})[dim] = row["url"]
        card["basisDates"][dim] = row["publishedAt"][:10]
        if row not in refs:
            refs.append(row)
        changed.append(dim)
    card["reviewSources"] = [source(r) for r in refs]
    card["confidence"] = "moderate" if len({r["origin"].casefold() for r in refs}) >= 2 else "low"
    card["note"] = (note if refs and levels.grounded(note, refs) else
                    "Limited new evidence. See the dated basis for each dimension.")
    card["revisedDimensions"] = changed
    return bool(refs)


def countries(old, reports, models, now):
    out = deepcopy(old)
    cards = out["countries"]
    if len(cards) != 20 or {c["id"] for c in cards} != COUNTRIES:
        raise DraftError("Incomplete scorecard baseline")
    used, supported, totals = [], 0, {}
    for start in range(0, len(cards), 5):
        batch = cards[start:start+5]
        text, model = models.complete(country_prompt(batch, reports, out["anchors"]), max_tokens=12000)
        opinions = extract_json(text)["countries"]
        used.append(model)
        for c in batch:
            before = sum(c[d]*out["weights"][d] for d in DIMS)
            supported += update_country(c, opinions.get(c["id"]), reports[c["id"]], old["asOf"])
            after = sum(c[d]*out["weights"][d] for d in DIMS)
            c["trend"] = "up" if after > before else "down" if after < before else "flat"
            totals[c["id"]] = round(after, 2)
    if supported < 15:
        raise DraftError("Insufficient country evidence")
    day = iso(now)[:10]
    out.update(asOf=iso(now), confidence="moderate" if supported == 20 else "low",
               method="Automated review every five days of six weighted dimensions. Each move requires a dated source and is limited to one point. Unchanged inputs retain their original basis dates.",
               review={"by": ", ".join(dict.fromkeys(used)), "date": day, "status": "Automated, no human review"})
    out["history"] = [*old.get("history", [])[-51:], {"d": day, "o": totals}]
    moves = sum(len(c["revisedDimensions"]) for c in cards)
    out["changes"] = [*old.get("changes", [])[-51:], {"d": day, "text":
        f"Reviewed 20 economies. {supported} with cited reports. {moves} dimension changes."}]
    return out


def regional(snapshot, evidence, models, now):
    """Run the published criteria against the live baseline. Never copy shadow levels."""
    old = snapshot["theatres"]
    if set(old) != set(levels.THEATRE_IDS):
        raise DraftError("Incomplete theatre baseline")
    result, used = {}, []
    for start in range(0, len(old), levels.BATCH):
        keys = levels.THEATRE_IDS[start:start+levels.BATCH]
        text, model = models.complete(levels.build_prompt(evidence, keys), max_tokens=24000)
        proposals = levels.read_reply(text, keys)
        used.append(model)
        for key in keys:
            proposal = proposals[key]
            prior = deepcopy(old[key])
            if "lastMet" not in prior:
                prior["lastMet"] = {str(prior["level"]): snapshot["updated"]}
            lookup = {row["id"]: row for row in evidence[key]}
            assessed = levels.decide(prior, proposal, lookup, levels.chokepoint_floor(key, snapshot), now)
            refs = assessed.pop("refs")
            if not refs:
                result[key] = dict(prior, basis="structural", assessedAt=prior.get("assessedAt", snapshot["updated"]))
                continue
            new = assessed["level"]
            line = levels.optional_fields(proposal, lookup)["line"] or refs[0]["title"]
            result[key] = dict(level=new, lastMet=assessed["lastMet"], assessedAt=iso(now),
                               line=line, reasons=assessed["reasons"], refs=[source(r) for r in refs],
                               trend="up" if new > prior["level"] else "down" if new < prior["level"] else "flat")
    if sum(v.get("assessedAt") == iso(now) for v in result.values()) < 12:
        raise DraftError("Insufficient regional evidence")
    return dict(snapshot, theatres=result, levelsAssessedAt=iso(now), levelsModel=", ".join(dict.fromkeys(used)))


def refresh(data, models, now, holds):
    def read(name):
        return json.loads((data / (name + ".json")).read_text())

    doc, feed = read("desk"), read("feed")
    checked = parse_time(feed.get("lastSuccessfulCheck"))
    if feed.get("curatedOnly") or not checked or not now-timedelta(minutes=90) <= checked <= now:
        raise DraftError("Held or stale evidence. Keeping prior release.")
    archive = read("wire-archive")
    snap = levels.snapshot_of(doc)
    score = dict(doc["cols"]["scorecards"])["latest"]
    failed = []
    for kind, baseline, stamp, interval in (
        ("regional", snap, snap.get("levelsAssessedAt") or snap.get("updated"), timedelta(hours=4)),
        ("countries", score, score.get("asOf"), timedelta(days=5)),
    ):
        previous = _parse_ts(stamp)
        if previous and now-interval < previous <= now:
            continue
        try:
            if kind == "regional":
                evidence = levels.gather_evidence(feed, archive, read("situation"), holds, now)
                for key, rows in evidence.items():
                    evidence[key] = [r for r in rows if not sports_feature(r["title"])]
                new = regional(snap, evidence, models, now)
            else:
                new = countries(score, country_reports(feed, archive, now, holds), models, now)
        except (DraftError, KeyError, TypeError, ValueError, AttributeError) as error:
            failed.append(kind)
            print(f"::warning::{kind} review rejected ({type(error).__name__}). Keeping prior release.")
            continue
        prior = deepcopy(doc)
        baseline.update(new)
        if kind == "regional":
            stamp_level_changes(prior, doc)
            record_level_history(doc, path=data / "level-history.json", now=now)
        write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)
        print(f"Published {kind} review at {iso(now)}")
    if failed:
        raise DraftError("Review failed: " + ", ".join(failed))


if __name__ == "__main__":
    refresh(DATA, Models(), now_utc(), held_news_urls())
