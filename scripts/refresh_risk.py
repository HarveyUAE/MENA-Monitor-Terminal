"""Refresh country scores, profiles, regional levels and scenario odds independently from the news collection clock.

All three are written by Gemini (with the open-model fallback in ai_drafts.py); no Claude routine feeds them.
"""
import json
import re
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
PROFILE_INTERVAL = timedelta(days=7)
PROFILE_BATCH = 4
EXPOSURE_WORDS = {"hormuz": ("high", "medium", "low", "none"), "redsea": ("high", "medium", "low", "none"),
                  "oilPrice": ("benefits", "mixed", "hurt")}
SCENARIO_INTERVAL = timedelta(hours=20)
SCENARIO_REVIEW_AGE = timedelta(hours=8)
SCENARIO_METHOD = ("Automated daily review by an AI model of the past week's reports, with the rules applied in code: "
                   "probabilities are whole numbers that add up to 100, no case moves more than 15 points in a review, "
                   "and a move of 5 points or more needs a source graded B3 or better or two independent sources.")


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


def profile_prompt(profiles, reports):
    data = {}
    for key, prof in profiles.items():
        data[key] = {"name": prof.get("name"), "prior": {k: prof.get(k) for k in
                     ("summary", "politics", "exposure", "watch", "keyActors", "whatMoves")},
                     "priorEconomyNote": (prof.get("economy") or {}).get("notes"),
                     "reports": [{k: v for k, v in r.items() if k != "url"} for r in reports.get(key, [])]}
    return """Update each country profile from the past week's reports. Write for investors, risk analysts and
shipping or energy desks. Use only the reports given; keep a prior judgment when the reports do not change it.
Every number you write must appear in the reports you cite. For each country return:
- summary: two or three plain sentences, at most 480 characters, on where the country stands now and why it matters;
- politics: one sentence, at most 200 characters;
- exposure: hormuz and redsea each starting with high, medium, low or none; oilPrice starting with benefits, mixed
  or hurt; then a dash and a short reason, at most 160 characters each;
- watch: three or four short items, at most 110 characters each, to watch in the coming weeks;
- actors: the stance of each prior key actor by its position in the prior list (0 first), at most 150 characters;
- moves: an updated why for each prior "what moves it" row by its position, at most 200 characters;
- economyNote: at most 240 characters on the economy, or empty if the reports say nothing new;
- refs: the report ids you relied on.
Return exactly {"profiles":{"AE":{"summary":"...","politics":"...","exposure":{"hormuz":"...","redsea":"...",
"oilPrice":"..."},"watch":["..."],"actors":{"0":"..."},"moves":{"0":"..."},"economyNote":"","refs":[1]}}}
Profiles and evidence: """ + json.dumps(data, ensure_ascii=False)


def update_profile(prof, opinion, rows, now, model):
    """Apply one country's reply to its profile in place. Returns True when the profile was reviewed.

    A field changes only when it is well formed and every number in it appears in the cited reports; any other
    field keeps its prior text. The profile counts as reviewed only when its summary was rewritten from cited reports.
    """
    if not isinstance(opinion, dict):
        return False
    refs = levels.cited(opinion.get("refs"), {r["id"]: r for r in rows})
    ok = lambda text: bool(text) and levels.grounded(text, refs)
    summary = tidy(opinion.get("summary"), 520)
    if not (refs and ok(summary)):
        return False
    prof["summary"] = summary
    politics = tidy(opinion.get("politics"), 220)
    if ok(politics):
        prof["politics"] = politics
    exposure = opinion.get("exposure") if isinstance(opinion.get("exposure"), dict) else {}
    for key, words in EXPOSURE_WORDS.items():
        text = tidy(exposure.get(key), 180)
        if ok(text) and text.split()[0].strip(":,;—–-").lower() in words:
            prof.setdefault("exposure", {})[key] = text
    watch = [tidy(x, 120) for x in opinion.get("watch") or [] if isinstance(x, str)]
    watch = [x for x in watch if ok(x)][:4]
    if len(watch) >= 2:
        prof["watch"] = watch
    for field, source, limit in (("stance", "actors", 160), ("why", "moves", 220)):
        rows_out = prof.get("keyActors" if source == "actors" else "whatMoves") or []
        given = opinion.get(source) if isinstance(opinion.get(source), dict) else {}
        for index, text in given.items():
            text = tidy(text, limit)
            if str(index).isdigit() and int(index) < len(rows_out) and isinstance(rows_out[int(index)], dict) and ok(text):
                rows_out[int(index)][field] = text
    note = tidy(opinion.get("economyNote"), 260)
    if ok(note):
        prof.setdefault("economy", {})["notes"] = note
    prof["sources"] = [{"t": f"{r['publisher']}: {r['title']}", "url": r["url"]} for r in refs[:6]]
    prof.update(asOf=f"{now.day} {now:%b %Y}", assessedAt=iso(now),
                review={"by": model, "date": iso(now)[:10], "status": "Automated, no human review"})
    return True


def profiles(rows, reports, models, now):
    """Review every country profile with Gemini, in batches. Returns new rows; unreviewed profiles keep their text."""
    out = deepcopy(rows)
    by_id = {key: prof for key, prof in out if isinstance(prof, dict)}
    if not by_id:
        raise DraftError("No country profiles")
    keys = [k for k in by_id if reports.get(k)]
    reviewed = 0
    for start in range(0, len(keys), PROFILE_BATCH):
        batch = {k: by_id[k] for k in keys[start:start+PROFILE_BATCH]}
        text, model = models.complete(profile_prompt(batch, reports), max_tokens=12000)
        replies = extract_json(text).get("profiles") or {}
        for key, prof in batch.items():
            reviewed += update_profile(prof, replies.get(key), reports[key], now, model)
    if reviewed < len(by_id) // 2:
        raise DraftError(f"Only {reviewed} of {len(by_id)} profiles had cited reports")
    return out


def scenario_moves(cases, before, after):
    moved, kept = [], []
    for case in cases:
        cid, name = case["id"], case.get("name") or case["id"]
        if after[cid] == before[cid]:
            kept.append(f"{name} unchanged at {after[cid]}")
        else:
            moved.append(f"{name} {before[cid]}\u2192{after[cid]}")
    if not moved:
        return "No change (" + "/".join(str(after[c["id"]]) for c in cases) + ")."
    return "; ".join(moved + kept) + "."


def scenarios(rows, review, now):
    """Publish the Gemini scenario review (data/scenario-shadow.json) onto the scenario sets.

    Pure: returns a new list of [id, set] rows. A set is updated only when the review is fresh, passed its
    rules and was made against the figures published now; any other set keeps its prior release.
    """
    made = parse_time(review.get("generatedAt")) if isinstance(review, dict) else None
    if review.get("method") != 1 or not made or not timedelta(0) <= now - made <= SCENARIO_REVIEW_AGE:
        raise DraftError("No fresh scenario review")
    out, done, day = deepcopy(rows), 0, iso(now)[:10]
    results = review.get("sets") if isinstance(review.get("sets"), dict) else {}
    for row in out:
        key, scen = row[0], row[1]
        result = results.get(key)
        if not (isinstance(scen, dict) and isinstance(result, dict) and isinstance(result.get("proposed"), dict)):
            continue
        cases = scen.get("cases") or []
        before = {c["id"]: c.get("prob") for c in cases}
        after = result["proposed"]
        if result.get("published") != before or set(after) != set(before) or sum(after.values()) != 100:
            continue
        notes = result.get("cases") or {}
        for case in cases:
            new, old = after[case["id"]], before[case["id"]]
            case["trend"] = "up" if new > old else "down" if new < old else "flat"
            case["prob"] = new
            note = (notes.get(case["id"]) or {}).get("note")
            if note:
                case["lastNote"] = note
        for post in result.get("signposts") or []:
            case = next((c for c in cases if c["id"] == post.get("case")), None)
            signs = (case or {}).get("signposts") or []
            if type(post.get("n")) is int and 1 <= post["n"] <= len(signs) and post.get("proposed"):
                signs[post["n"]-1]["status"] = post["proposed"]
                if post.get("refs"):
                    signs[post["n"]-1]["url"] = post["refs"][0]["url"]
        order = sorted(cases, key=lambda c: (after[c["id"]] == before[c["id"]], -abs(after[c["id"]]-before[c["id"]])))
        reasons = [notes[c["id"]]["note"] for c in order if (notes.get(c["id"]) or {}).get("note")][:2]
        refs = [r["url"] for c in order for r in (notes.get(c["id"]) or {}).get("refs") or []]
        text = " ".join([scenario_moves(cases, before, after), *reasons])
        scen["changes"] = [*[c for c in scen.get("changes") or [] if c.get("d") != day][-59:],
                           {"d": day, "text": text, "src": list(dict.fromkeys(refs))[:4]}]
        scen["history"] = [*[h for h in scen.get("history") or [] if h.get("d") != day][-119:],
                           {"d": day, "p": dict(after)}]
        state = result.get("state") or {}
        if state.get("text"):
            scen["currentState"] = state["text"]
            scen["stateRefs"] = state.get("refs") or []
        rest = [part for part in re.split(r"(?<=\.)\s+", scen.get("method") or "")
                if part and "Claude" not in part and not part.startswith("Automated daily review")]
        scen["method"] = " ".join([SCENARIO_METHOD, *rest])
        scen.update(asOf=f"{now.day} {now:%b %Y}", assessedAt=iso(now),
                    review={"by": str(review.get("model") or "AI model"), "date": day,
                            "status": "Automated, no human review"})
        done += 1
    if not done:
        raise DraftError("No scenario set passed review")
    return out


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
    scen_rows = doc["cols"].get("scenarios") or []
    prof_rows = doc["cols"].get("profiles") or []
    prof_stamps = [_parse_ts(p.get("assessedAt") or p.get("asOf")) for _, p in prof_rows if isinstance(p, dict)]
    prof_stamp = iso(max(prof_stamps)) if prof_stamps and None not in prof_stamps else None
    scen_stamps = [_parse_ts(s.get("assessedAt") or s.get("asOf")) for _, s in scen_rows if isinstance(s, dict)]
    scen_stamp = iso(min(scen_stamps)) if scen_stamps and None not in scen_stamps else None
    failed, model_runs = [], 0
    for kind, baseline, stamp, interval in (
        ("regional", snap, snap.get("levelsAssessedAt") or snap.get("updated"), timedelta(hours=4)),
        ("countries", score, score.get("asOf"), timedelta(days=5)),
        ("scenarios", None, scen_stamp, SCENARIO_INTERVAL),
        ("profiles", None, prof_stamp, PROFILE_INTERVAL),
    ):
        previous = _parse_ts(stamp)
        if previous and now-interval < previous <= now or (kind == "scenarios" and not scen_rows) \
                or (kind == "profiles" and (not prof_rows or model_runs)):
            # Profiles wait for a run with no other model review, so one step stays inside its time limit.
            continue
        try:
            model_runs += kind in ("regional", "countries")
            if kind == "regional":
                evidence = levels.gather_evidence(feed, archive, read("situation"), holds, now)
                for key, rows in evidence.items():
                    evidence[key] = [r for r in rows if not sports_feature(r["title"])]
                new = regional(snap, evidence, models, now)
            elif kind == "countries":
                new = countries(score, country_reports(feed, archive, now, holds), models, now)
            elif kind == "profiles":
                new = profiles(prof_rows, country_reports(feed, archive, now, holds), models, now)
            else:
                path = data / "scenario-shadow.json"
                new = scenarios(scen_rows, json.loads(path.read_text()) if path.exists() else {}, now)
        except DraftError as error:
            if kind == "scenarios":
                # The review runs every six hours; until a usable one exists the prior odds stand.
                print(f"::notice::Scenario odds kept: {error}.")
                continue
            failed.append(kind)
            print(f"::warning::{kind} review rejected ({type(error).__name__}). Keeping prior release.")
            continue
        except (KeyError, TypeError, ValueError, AttributeError) as error:
            failed.append(kind)
            print(f"::warning::{kind} review rejected ({type(error).__name__}). Keeping prior release.")
            continue
        prior = deepcopy(doc)
        if kind in ("scenarios", "profiles"):
            doc["cols"][kind] = new
            write_json(data / "desk.json", doc, separators=(",", ":"), newline=False)
            print(f"Published {kind} review at {iso(now)}")
            continue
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
