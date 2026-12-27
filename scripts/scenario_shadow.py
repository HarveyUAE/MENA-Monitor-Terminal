#!/usr/bin/env python3
"""Scenario review: a Gemini model re-weighs each published scenario set and code applies the rules.

The result goes to data/scenario-shadow.json. scripts/refresh_risk.py publishes a fresh, rule-passing
result onto the scenario sets once a day; nothing here writes the published scenarios directly.

Rules enforced in code:
  - the case probabilities are whole numbers that add up to 100;
  - no case moves more than MAX_STEP points from the published figure in one review;
  - a case that moves MATERIAL points or more needs cited reports from this week that pass the
    evidence rule (one source graded B3 or better, or two independent sources; partisan or state
    media alone do not count);
  - a signpost changes status only with cited reports that pass the same rule;
  - numbers in a note must appear in the reports it cites;
  - the "where we are now" line needs cited reports that pass the evidence rule, and is dropped otherwise.
A set that breaks a rule is shown as not reviewed this run, with the reason.
"""
import argparse
import json
import re
import sys
from copy import deepcopy
from datetime import timedelta
from pathlib import Path

from ai_drafts import DraftError, Models, NoReply, extract_json, iso, load_json, now_utc, parse_time, tidy, write_json
from fetch_feeds import held_news_urls, mentions_held
from theatre_levels import ESTIMATE_RULE, MODEL_TIMEOUT, cited, evidence_ok, gather_evidence, grounded, is_estimate

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "scenario-shadow.json"
METHOD = 1
MIN_INTERVAL = timedelta(hours=17)   # once a day; the later scheduled runs are second chances
MAX_STEP = 15
MATERIAL = 5
PER_SET = 24
STATUSES = ("seen", "watch", "absent")
# Theatres whose reports bear on each scenario set; an unknown set reads the Gulf theatres.
SET_THEATRES = {
    "iran": ("iran", "hormuz", "gulf"),
    "redsea": ("redsea", "gulf"),
}
DEFAULT_THEATRES = ("gulf", "hormuz", "redsea")


def resolution_rules(scenario, sets=None):
    """Freeze the rules that govern the question, excluding adjudication and its evidence."""
    resolution = scenario.get("resolution") or {}
    rules = {k: resolution[k] for k in ("date", "criteria", "precedence", "condition") if k in resolution}
    if resolution and "condition" not in rules and re.search(r"\bconditional on the Iran set.s current base case", scenario.get("method") or "", re.I):
        rules["condition"] = {"set": "iran", "outcome": "base"}
    if "condition" in rules:
        condition = rules["condition"]
        parent = (sets or {}).get(condition.get("set")) if isinstance(condition, dict) else None
        definition = (parent or {}).get("resolution") or {}
        if (not parent or not definition.get("date") or definition["date"] != rules.get("date")
                or not (definition.get("criteria") or {}).get(condition.get("outcome"))
                or not definition.get("precedence") or definition.get("condition")):
            raise DraftError("Missing or incompatible parent forecast definition")
        rules["parent"] = {k: definition[k] for k in ("date", "criteria", "precedence")}
    return deepcopy(rules)


def signpost_direction(post):
    direction = post.get("direction")
    return direction if direction in ("supports", "weakens") else "unclear"


def published_sets(desk):
    try:
        rows = (desk.get("cols") or {}).get("scenarios") or []
        return {key: value for key, value in rows if isinstance(value, dict) and value.get("cases")}
    except (TypeError, ValueError):
        return {}


def evidence_for(key, buckets):
    picked, seen = [], set()
    for theatre in SET_THEATRES.get(key, DEFAULT_THEATRES):
        for row in buckets.get(theatre, []):
            if row["id"] not in seen:
                seen.add(row["id"])
                picked.append(row)
    picked.sort(key=lambda r: r["publishedAt"], reverse=True)
    # The trackers' figures are few and must not push out a report, nor be pushed out by the newest ones.
    return [r for r in picked if is_estimate(r)] + [r for r in picked if not is_estimate(r)][:PER_SET]


def signposts_of(scenario):
    out = []
    for case in scenario["cases"]:
        for n, post in enumerate(case.get("signposts") or [], 1):
            out.append({"case": case["id"], "n": n, "text": tidy(post.get("text"), 240),
                        "published": post.get("status"), "direction": signpost_direction(post)})
    return out


def review_ref(row):
    """Keep the source fields needed to repeat evidence checks at publication."""
    return {key: row[key] for key in ("title", "url", "publisher", "publishedAt", "grade", "origin", "label")
            if key in row}


def review(scenario, proposal, rows_by_id, sets=None):
    """Apply the rules to one set's proposal. Pure: no I/O and no model."""
    proposal = proposal if isinstance(proposal, dict) else {}
    published = {case["id"]: case.get("prob") for case in scenario["cases"]}
    raw = proposal.get("cases") if isinstance(proposal.get("cases"), dict) else {}
    result = {"rules": resolution_rules(scenario, sets), "published": published, "proposed": None, "reasons": [], "cases": {}, "signposts": []}

    probs, reasons = {}, []
    for cid, before in published.items():
        entry = raw.get(cid) if isinstance(raw.get(cid), dict) else {}
        prob = entry.get("prob")
        if type(prob) is not int or not 0 <= prob <= 100:
            reasons.append(f"no probability for {cid}")
            continue
        probs[cid] = prob
        rows = cited(entry.get("refs"), rows_by_id)
        note = tidy(entry.get("note"), 280)
        if type(before) is int and abs(prob - before) > MAX_STEP:
            reasons.append(f"{cid} moved {prob - before:+d} points, more than {MAX_STEP} in one review")
        elif type(before) is int and abs(prob - before) >= MATERIAL and not evidence_ok(rows):
            reasons.append(f"{cid} moved {prob - before:+d} points without reports that pass the evidence rule")
        elif type(before) is int and prob != before and all(is_estimate(r) for r in rows):
            # Even small adjustments must cite reporting.
            reasons.append(f"{cid} moved {prob - before:+d} points without a report")
        result["cases"][cid] = {"prob": prob, "note": note if note and rows and grounded(note, rows) else "",
                                "refs": [review_ref(r) for r in rows]}
    if not reasons and sum(probs.values()) != 100:
        reasons.append(f"probabilities add up to {sum(probs.values())}, not 100")
    if reasons:
        result["reasons"] = reasons
        result["cases"] = {}
        return result
    result["proposed"] = probs

    state = proposal.get("state") if isinstance(proposal.get("state"), dict) else {}
    text, rows = tidy(state.get("text"), 500), cited(state.get("refs"), rows_by_id)
    if text and rows and evidence_ok(rows) and grounded(text, rows):
        result["state"] = {"text": text, "refs": [review_ref(r) for r in rows[:3]]}

    asked = proposal.get("signposts") if isinstance(proposal.get("signposts"), list) else []
    answers = {}
    for answer in asked:
        if isinstance(answer, dict) and isinstance(answer.get("case"), str) and type(answer.get("n")) is int:
            key = answer["case"], answer["n"]
            answers[key] = answer if key not in answers else {}
    for post in signposts_of(scenario):
        answer = answers.get((post["case"], post["n"]), {})
        status, rows = answer.get("status"), cited(answer.get("refs"), rows_by_id)
        if status in STATUSES and (status != post["published"] or (answer.get("direction") in ("supports", "weakens", "unclear")
                                       and signpost_direction(answer) != post["direction"])) and evidence_ok(rows):
            result["signposts"].append({**post, "priorDirection": post["direction"], "proposed": status,
                                        "direction": signpost_direction(answer),
                                        "refs": [review_ref(r) for r in rows[:3]]})
    return result


def build_prompt(key, scenario, rows, sets=None):
    cases = [{"id": c["id"], "name": c.get("name"), "threshold": tidy(c.get("threshold"), 300),
              "published": c.get("prob")} for c in scenario["cases"]]
    posts = [{k: p[k] for k in ("case", "n", "text", "published", "direction")} for p in signposts_of(scenario)]
    reports = [{k: r[k] for k in ("id", "publisher", "publishedAt", "grade", "label", "title", "note")} for r in rows]
    return (
        f"Review the scenario set '{tidy(scenario.get('title'), 160)}'.\n"
        f"Question: {tidy(scenario.get('question'), 300)}\n"
        f"Frozen resolution rules: {json.dumps(resolution_rules(scenario, sets), ensure_ascii=False)}\n"
        "Apply the exact criteria, date and precedence over any shorthand. When a condition is specified, "
        "assume that outcome for its parent set. Do not blend in other parent outcomes.\n"
        f"Cases with their published probabilities: {json.dumps(cases, ensure_ascii=False)}\n"
        f"Signposts with their published status (seen, watch or absent): {json.dumps(posts, ensure_ascii=False)}\n"
        f"Reports from the last seven days: {json.dumps(reports, ensure_ascii=False)}\n\n"
        "Using only these reports, give each case a probability as a whole number; the probabilities "
        f"must add up to 100. Move a case by {MATERIAL} points or more only when the reports you cite "
        "support it: one source graded B3 or better, or two independent sources. Partisan or state media "
        f"alone do not count. {ESTIMATE_RULE} No case may move more than {MAX_STEP} points. Any change must cite at least one report that is not an estimate. If the reports change nothing, "
        "keep the published figures. For each case give refs (report ids) and a note of at most 240 "
        "characters on what moved it, with no numbers that are not in the cited reports. List only the "
        "signposts whose status or direction the reports change, with refs and direction (supports, weakens or unclear for this case). Also give state: one or two plain sentences, at "
        "most 400 characters, on where things stand now, with refs, and no numbers that are not in those reports.\n"
        'Reply as {"cases":{"<id>":{"prob":50,"refs":[1],"note":"..."}},'
        '"signposts":[{"case":"<id>","n":1,"status":"seen","direction":"supports","refs":[1]}],'
        '"state":{"text":"...","refs":[1]}}'
    )


def run(models, now, data_dir=ROOT / "data", force=False, dry_run=False, holds=frozenset()):
    data_dir = Path(data_dir)
    path = data_dir / OUTPUT
    current = load_json(path, {})
    made = parse_time(current.get("generatedAt")) if current.get("method") == METHOD else None
    if not force and made and now - made < MIN_INTERVAL:
        return "fresh"
    sets = published_sets(load_json(data_dir / "desk.json", {}))
    if not sets:
        return "no published scenarios"
    buckets = gather_evidence(load_json(data_dir / "feed.json", {}), load_json(data_dir / "wire-archive.json", {}),
                              load_json(data_dir / "situation.json", {}), holds, now, load_json(data_dir / "portwatch.json", {}))

    results, used = {}, []
    summary = {"agree": 0, "differ": 0, "unreviewed": 0}
    for key, scenario in sets.items():
        try:
            resolution_rules(scenario, sets)
        except DraftError as exc:
            results[key] = {"proposed": None, "reasons": [str(exc)]}
            summary["unreviewed"] += 1
            continue
        rows = evidence_for(key, buckets)
        rows_by_id = {row["id"]: row for row in rows}
        if not any(not is_estimate(row) for row in rows):
            result = review(scenario, {}, rows_by_id, sets)
            result["reasons"] = ["no recent reports"]
        else:
            proposal, unanswered = {}, None
            try:
                text, model = models.complete(build_prompt(key, scenario, rows, sets), max_tokens=16000, task="judgment")
                used.append(model)
                proposal = extract_json(text)
            except NoReply as error:   # keep the sets already reviewed; this one keeps its published odds
                unanswered = error
            except DraftError:
                pass
            result = review(scenario, proposal, rows_by_id, sets)
            if unanswered:
                result["reasons"] = ["no reply from the model"]
                print(f"::warning::{key}: no reply. {str(unanswered)[:200]}")
        result["title"] = tidy(scenario.get("title"), 160)
        result["names"] = {case["id"]: tidy(case.get("name"), 80) for case in scenario["cases"]}
        results[key] = result
        if result["proposed"] is None:
            summary["unreviewed"] += 1
        elif any(type(result["published"].get(c)) is int and abs(p - result["published"][c]) >= MATERIAL
                 for c, p in result["proposed"].items()):
            summary["differ"] += 1
            print(f"::notice::{key}: automated {result['proposed']} vs published {result['published']}")
        else:
            summary["agree"] += 1
    if not used and any(r["reasons"] == ["no reply from the model"] for r in results.values()):
        raise DraftError("no model answered")
    output = {"version": 1, "method": METHOD, "mode": "shadow", "generatedAt": iso(now),
              "model": ", ".join(dict.fromkeys(used)), "summary": summary, "sets": results}
    if dry_run:
        print(json.dumps(output, ensure_ascii=False, indent=1))
        return "dry run"
    write_json(path, output)
    return "written"


def withdraw_held(data_dir, holds):
    """Remove a published review whose references include a URL held after it was written."""
    path = Path(data_dir) / OUTPUT
    if holds and path.exists() and mentions_held(load_json(path, {}), holds):
        write_json(path, {})
        return True
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if not args.dry_run and withdraw_held(ROOT / "data", held_news_urls()):
        print(f"Withdrew data/{OUTPUT}: it cites a held URL.")
    models = Models()
    models.timeout = MODEL_TIMEOUT
    if not models.available:
        print("No GEMINI_API_KEY, OPENAI_API_KEY or OPENROUTER_API_KEY set; skipping the shadow scenario review.")
        return 0
    import facts
    models.background = facts.block(facts.load(ROOT / "data", now_utc()))
    try:
        status = run(models, now_utc(), force=args.force, dry_run=args.dry_run, holds=held_news_urls())
    except DraftError as error:
        print(f"::warning::Shadow scenario review failed; keeping the previous result. {error}")
        return 0
    print(f"Shadow scenario review: {status}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
