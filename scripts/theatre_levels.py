#!/usr/bin/env python3
"""Shadow theatre-level check: a model proposes a level and code applies the published rules.

Nothing here changes the published levels. The result goes to data/theatre-levels.json so the two
can be compared on the Methodology page before any switch is made.

Rules enforced in code (the same ones the Methodology page states):
  - highest criterion met;
  - evidence: one source graded B3 or better, or two independent sources; partisan or state media
    alone cannot raise a level;
  - chokepoint floor: Conditional 3, Restricted 4, Closed 5;
  - a level comes down only after its criterion has not been met for 14 days.
"""
import argparse
import json
import re
import sys
from datetime import timedelta
from pathlib import Path

from ai_drafts import (NUMBERS, DraftError, Models, extract_json, iso, load_json, now_utc, parse_time,
                       tidy, write_json)
from fetch_feeds import THEATRES, held_news_urls, mentions_held, moderation_url, news_url_allowed

ROOT = Path(__file__).resolve().parents[1]
THEATRE_IDS = tuple(sorted(key for key, _ in THEATRES))
# Must match LVDEF[1..5] in index.html (a test checks this).
CRITERIA = (
    "No material incidents; shocks are absorbed without policy change.",
    "Rising tension, hostile rhetoric or isolated incidents. Visible stress, but buffers are intact "
    "and trade, energy and markets are not yet affected.",
    "Repeated incidents or a live political or security crisis. Buffers are being drawn down and "
    "policy is reacting, but effects on trade, energy or capital flows stay contained.",
    "Sustained armed violence, or state action (strikes, blockade, seizures or sanctions) that "
    "disrupts trade, energy flows or payments, with a real risk of spread or loss of control of a "
    "key variable.",
    "Open war or sustained cross-border strikes on a state's territory, a chokepoint closed or under "
    "regular attack, or mass-casualty fighting.",
)
CHOKE = {"hormuz": ("hormuz",), "redsea": ("babelmandeb", "suez")}
LADDER_FLOOR = {"Open": 0, "Conditional": 3, "Restricted": 4, "Closed": 5}
HOLD = timedelta(days=14)
EVIDENCE_WINDOW = timedelta(days=7)
PER_THEATRE = 14
MIN_INTERVAL = timedelta(hours=5, minutes=30)
HISTORY_LIMIT = 300
BATCH = 8  # theatres per model call, to keep each reply within the time limit
MODEL_TIMEOUT = 200
# Bump when the way levels are derived changes, so earlier state is not carried into the new comparison.
METHOD = 2
HISTORY_WINDOW = timedelta(days=120)
WEAK_LABELS = {"partisan", "state"}
CHANNELS = {"energy", "shipping", "trade", "capital", "security"}
GRADE_RANK = {"A": 0, "B": 1, "C": 2}


def strong(row):
    return bool(re.match(r"^[AB][1-3]$", row.get("grade") or "")) and row.get("label") not in WEAK_LABELS


def evidence_ok(rows):
    if any(strong(row) for row in rows):
        return True
    independent = {row["origin"].casefold() for row in rows if row.get("label") not in WEAK_LABELS}
    return len(independent) >= 2


def gather_evidence(feed, archive, situation, holds, now):
    """Return {theatre: [rows]} with ids unique across theatres."""
    candidates = []
    for row in list(feed.get("items", [])) + list(archive.get("items", [])):
        candidates.append({
            "title": row.get("title"), "url": row.get("url"), "publisher": row.get("source"),
            "publishedAt": row.get("publishedAt") or row.get("t"), "origin": row.get("reportingOrigin"),
            "grade": row.get("grade"), "label": row.get("label"), "story": row.get("story"),
            "note": row.get("summary"), "theatre": row.get("theatre"),
        })
    for event in situation.get("events", []):
        reports = event.get("reports", [])
        # Withhold a cluster if any of its reports is under review.
        if any(not news_url_allowed(row, holds) for row in reports):
            continue
        scope = event.get("scope")
        for row in reports:
            candidates.append({
                "title": row.get("title"), "url": row.get("url"), "publisher": row.get("publisher"),
                "publishedAt": row.get("publishedAt"), "origin": row.get("origin"),
                "grade": "A2" if row.get("kind") == "official" else "", "label": row.get("kind"),
                "story": event.get("id"), "note": row.get("excerpt"),
                "theatre": scope if scope in ("hormuz", "redsea") else None,
            })

    buckets, seen = {key: [] for key in THEATRE_IDS}, set()
    for row in candidates:
        link = moderation_url(row["url"])
        published = parse_time(row["publishedAt"])
        publisher = re.sub(r"\s+", " ", str(row["publisher"] or "")).strip()
        title = re.sub(r"\s+", " ", str(row["title"] or "")).strip()[:300]
        if not link or link in seen or not title or not publisher or not published:
            continue
        if not news_url_allowed(row, holds) or not now - EVIDENCE_WINDOW <= published <= now + timedelta(minutes=5):
            continue
        seen.add(link)
        note = re.sub(r"\s+", " ", str(row["note"] or "")).strip()[:200]
        clean = {"title": title, "url": link, "publisher": publisher, "publishedAt": iso(published),
                 "origin": row["origin"] or publisher.split(" (via ", 1)[0], "grade": row["grade"] or "",
                 "label": row["label"] or "", "story": row["story"], "note": note}
        matched = {key for key, rx in THEATRES if re.search(rx, f"{title} {note}", re.I)}
        # The collector files unmatched items under "gulf", so trust that tag only when nothing else matches.
        tag = row["theatre"]
        if tag in buckets and (tag != "gulf" or not matched):
            matched.add(tag)
        for key in matched:
            buckets[key].append(clean)

    number = 0
    for key in THEATRE_IDS:
        ranked = sorted(buckets[key], key=lambda r: r["publishedAt"], reverse=True)
        ranked.sort(key=lambda r: (not strong(r), GRADE_RANK.get(r["grade"][:1], 3)))
        picked, stories = [], {}
        for row in ranked:
            story = row["story"]
            if story and stories.get(story, 0) >= 2:
                continue
            if story:
                stories[story] = stories.get(story, 0) + 1
            number += 1
            picked.append({**row, "id": number})
            if len(picked) == PER_THEATRE:
                break
        buckets[key] = picked
    return buckets


def chokepoint_floor(theatre, snapshot):
    points = snapshot.get("chokepoints") or {}
    return max((LADDER_FLOOR.get((points.get(c) or {}).get("ladder"), 0) for c in CHOKE.get(theatre, ())), default=0)


def cited(refs, rows_by_id):
    if not isinstance(refs, list):
        return []
    return [rows_by_id[r] for r in dict.fromkeys(x for x in refs if type(x) is int) if r in rows_by_id]


def decide(prior, proposal, rows_by_id, floor, now):
    """Apply the published rules to one proposal. Pure: no I/O and no model."""
    proposal = proposal if isinstance(proposal, dict) else {}
    last_met = dict(prior.get("lastMet") or {})
    rows, claim, reasons = cited(proposal.get("refs"), rows_by_id), None, []
    level = proposal.get("level")
    if type(level) is int and 1 <= level <= 5:
        if not tidy(proposal.get("criterion")):
            reasons.append("no criterion stated, proposal ignored")
        elif not evidence_ok(rows):
            reasons.append(f"evidence rule failed for proposed level {level}")
        else:
            claim = level
            met = max(row["publishedAt"] for row in rows)
            for step in range(1, claim + 1):
                last_met[str(step)] = max(last_met.get(str(step), ""), met)
    else:
        reasons.append("no assessment this run")

    held = 0
    for step, stamp in last_met.items():
        when = parse_time(stamp)
        if when and now - when < HOLD:
            held = max(held, int(step))
    new = max(claim or 0, held, floor) or None  # None: nothing to rate it on, which is not "calm"
    old = prior.get("level")
    if claim and new == claim:
        reasons.insert(0, f"criterion {claim} met")
    if held == new and held > (claim or 0):
        until = parse_time(last_met[str(held)]) + HOLD
        reasons.insert(0, f"held at {held}: criterion last met {last_met[str(held)][:10]}, hold until {iso(until)[:10]}")
    if floor == new and floor > (claim or 0):
        reasons.insert(0, f"chokepoint floor {floor}")
    since = prior.get("since") if new == old and prior.get("since") else iso(now)
    return {"level": new, "since": since, "lastMet": last_met, "reasons": reasons,
            "criterion": tidy(proposal.get("criterion")) if claim else "",
            "refs": rows if claim else []}


def make_delta(prior, result):
    """One short sentence on what changed since the previous run. Deterministic: built from the level change,
    the first new cited report and whether the stated criterion changed. No model is involved."""
    old, new = prior.get("level"), result["level"]
    if new is None:
        return "No assessment this run." if old is None else f"No assessment this run; was level {old}."
    if old is None:
        move = f"First assessment: level {new}."
    elif new > old:
        move = f"Raised from {old} to {new}."
    elif new < old:
        move = f"Lowered from {old} to {new}."
    else:
        move = f"Unchanged at level {new}."
    if result["reasons"] and result["reasons"][0].startswith("held at"):
        move = move[:-1] + ", held by the 14-day rule."
    known = {ref.get("url") for ref in prior.get("refs") or []}
    fresh = [ref for ref in result["refs"] if ref.get("url") not in known]
    parts = [move]
    if fresh:
        top = fresh[0]
        parts.append(f"New: {tidy(top.get('publisher'), 40)}, {tidy(top.get('title'), 80)}"
                     + (f" (+{len(fresh) - 1} more)." if len(fresh) > 1 else "."))
    elif old is not None and new == old and result.get("criterion") and result["criterion"] != (prior.get("criterion") or ""):
        parts.append("Basis reworded; no new reports cited.")
    elif old is not None and new == old:
        parts.append("No new reports cited.")
    return " ".join(parts)


def grounded(text, rows):
    """Every number in the text must appear in the cited reports."""
    known = {n.replace(",", "") for row in rows for n in NUMBERS.findall(row["title"] + " " + row["note"])}
    return all(n.replace(",", "") in known for n in NUMBERS.findall(text))


def optional_fields(proposal, rows_by_id):
    proposal = proposal if isinstance(proposal, dict) else {}
    trend, flag = proposal.get("trend"), proposal.get("flag")
    out = {"trend": trend if trend in ("up", "down", "flat") else None,
           "flag": flag if flag in ("alert", "opp") else None, "line": "", "gulf": None}
    rows = cited(proposal.get("refs"), rows_by_id)
    line = tidy(proposal.get("line"), 300)
    if line and rows and grounded(line, rows):
        out["line"] = line
    gulf = proposal.get("gulf")
    if isinstance(gulf, dict) and gulf.get("channel") in CHANNELS:
        text, support = tidy(gulf.get("text"), 220), cited(gulf.get("refs"), rows_by_id)
        if text and support and grounded(text, support):
            out["gulf"] = {"channel": gulf["channel"], "text": text}
    return out


def build_prompt(evidence, keys=THEATRE_IDS):
    table = "\n".join(f"{n}. {text}" for n, text in enumerate(CRITERIA, 1))
    blocks = []
    for key in keys:
        rows = [{k: row[k] for k in ("id", "publisher", "publishedAt", "grade", "label", "title", "note")}
                for row in evidence[key]]
        body = json.dumps(rows, ensure_ascii=False) if rows else 'No reports this week: reply {"level": null}.'
        blocks.append(f"## {key}\n{body}")
    return (
        "Rate each theatre from 1 to 5 against these criteria, using only its numbered reports.\n"
        f"{table}\n"
        "Rules: take the highest level whose criterion is met by the reports you cite. A criterion needs "
        "at least one source graded B3 or better, or two independent sources; partisan or state media "
        "alone cannot raise a level.\n"
        "For each theatre give: level; criterion (one sentence on how the cited reports meet it); refs "
        "(report ids from that theatre only); trend (up, down or flat); flag (alert, opp or null); line "
        "(at most 280 characters, what is happening now, attributed); gulf (channel: energy, shipping, "
        "trade, capital or security; text: at most 200 characters on how it could affect the Gulf, "
        "written conditionally; refs). Use no numbers that are not in the cited reports.\n"
        'Reply as {"theatres":{"<id>":{"level":3,"criterion":"...","refs":[1],"trend":"flat","flag":null,'
        '"line":"...","gulf":{"channel":"energy","text":"...","refs":[1]}}}}\n\n' + "\n\n".join(blocks)
    )


def snapshot_of(desk):
    try:
        return dict((desk.get("cols") or {}).get("snapshot") or [])["latest"]
    except (KeyError, TypeError, ValueError):
        return {}


def read_reply(text, keys):
    """Accept the theatres with or without the wrapper, and describe the reply if neither fits."""
    try:
        data = extract_json(text)
    except DraftError:
        data = {}
    reply = data.get("theatres", data)
    if isinstance(reply, dict) and any(key in reply for key in keys):
        return reply
    flat = re.sub(r"\s+", " ", text).replace("::", ": :")
    raise DraftError(f"Reply had no theatre assessments ({len(text)} characters; starts: {flat[:200]!r}; "
                     f"ends: {flat[-200:]!r})")


def run(models, now, data_dir=ROOT / "data", force=False, dry_run=False, holds=frozenset()):
    data_dir = Path(data_dir)
    path = data_dir / "theatre-levels.json"
    current = load_json(path, {})
    current = current if current.get("version") == 1 and current.get("method") == METHOD else {}
    made = parse_time(current.get("generatedAt"))
    if not force and made and now - made < MIN_INTERVAL:
        return "fresh"
    snapshot = snapshot_of(load_json(data_dir / "desk.json", {}))
    published = snapshot.get("theatres") or {}
    if not published:
        return "no published snapshot"
    evidence = gather_evidence(load_json(data_dir / "feed.json", {}), load_json(data_dir / "wire-archive.json", {}),
                               load_json(data_dir / "situation.json", {}), holds, now)
    if not any(evidence.values()):
        return "no recent reports"

    # The check is independent: neither the published level nor an earlier automated one is shown to
    # the model, and the hold builds only from this check's own history.
    stored = current.get("theatres", {})
    prior = {key: stored.get(key, {"level": None, "since": None, "lastMet": {}}) for key in THEATRE_IDS}

    # All or nothing: a failed batch keeps the previous result rather than letting its theatres decay.
    proposals, used = {}, []
    for start in range(0, len(THEATRE_IDS), BATCH):
        keys = THEATRE_IDS[start:start + BATCH]
        text, model = models.complete(build_prompt(evidence, keys), max_tokens=24000)
        reply = read_reply(text, keys)
        proposals.update({key: reply[key] for key in keys if key in reply})
        used.append(model)
    model = ", ".join(dict.fromkeys(used))

    theatres, history = {}, list(current.get("history", []))
    summary = {"agree": 0, "higher": 0, "lower": 0, "unassessed": 0}
    for key in THEATRE_IDS:
        rows_by_id = {row["id"]: row for row in evidence[key]}
        floor = chokepoint_floor(key, snapshot)
        result = decide(prior[key], proposals.get(key), rows_by_id, floor, now)
        level = (published.get(key) or {}).get("level")
        delta = make_delta(prior[key], result)
        result["refs"] = [{k: row[k] for k in ("title", "url", "publisher", "publishedAt", "grade")}
                          for row in result["refs"][:5]]
        theatres[key] = {**result, "delta": delta, **optional_fields(proposals.get(key), rows_by_id),
                         "published": level, "floor": floor}
        if prior[key].get("level") and result["level"] and prior[key]["level"] != result["level"]:
            history.insert(0, {"theatre": key, "from": prior[key]["level"], "to": result["level"],
                               "at": iso(now), "reasons": result["reasons"]})
        if result["level"] is None:
            summary["unassessed"] += 1
        elif type(level) is int:
            kind = "agree" if result["level"] == level else "higher" if result["level"] > level else "lower"
            summary[kind] += 1
            if kind != "agree":
                print(f"::notice::{key}: automated {result['level']} vs published {level}")
    history = [row for row in history
               if (parse_time(row.get("at")) or now) >= now - HISTORY_WINDOW][:HISTORY_LIMIT]
    output = {"version": 1, "method": METHOD, "mode": "shadow", "generatedAt": iso(now), "model": model,
              "summary": summary, "theatres": theatres, "history": history}
    if dry_run:
        print(json.dumps(output, ensure_ascii=False, indent=1))
        return "dry run"
    write_json(path, output)
    return "written"


def withdraw_held(data_dir, holds):
    """Remove a published level check whose references include a URL held after it was written."""
    path = Path(data_dir) / "theatre-levels.json"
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
        print("Withdrew data/theatre-levels.json: it cites a held URL.")
    models = Models()
    models.timeout = MODEL_TIMEOUT
    if not models.available:
        print("No GEMINI_API_KEY or OPENROUTER_API_KEY set; skipping the shadow level check.")
        return 0
    try:
        status = run(models, now_utc(), force=args.force, dry_run=args.dry_run, holds=held_news_urls())
    except DraftError as error:
        print(f"::warning::Shadow level check failed; keeping the previous result. {error}")
        return 0
    print(f"Shadow theatre levels: {status}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
