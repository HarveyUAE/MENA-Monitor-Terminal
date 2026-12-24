#!/usr/bin/env python3
"""Decide which theatres have news worth a review, and record what that would have skipped. Silent: it steers nothing.

refresh_risk.py reviews all eleven theatres every four hours, and most reviews move no level. This works out, without a
model, a mode for each theatre from the evidence a review would read (theatre_levels.gather_evidence):
  - urgent: a fact about it was reversed or corrected, or CRISIS_STORIES grave new stories came within CRISIS_WINDOW;
  - news: at least one useful new story;
  - quiet: nothing new. The text stands, but never longer than MAX_AGE.
Reviews run in SLOTS (Dubai hours, none between 22:00 and 04:00, the last before the morning brief) and take only the
theatres that are not quiet. An urgent theatre does not wait for a slot, at any hour. Reviewing each theatre as its news came
in was tried on six days of snapshots and needed three times the calls of the fixed clock, because it gave up batching.
"New" means not among the reports at the last review, so a late report counts when it arrives.

data/ai-modes.json holds the state and two logs: `planned`, the reviews these rules would have run, and `actual`, each
published review with the theatres whose level moved. A move is `missed` when the rules saw nothing new in that theatre and
had not reviewed it since the published review before, and `later` when a review of it was still waiting for its slot.

`python scripts/ai_modes.py report` sums it up; `replay --since ...` runs it over past snapshots.
"""
import argparse
import hashlib
import json
import subprocess
from datetime import timedelta
from pathlib import Path

import atomic_io
import facts
import theatre_levels as levels
from ai_drafts import iso, load_json, now_utc, parse_time
from fetch_feeds import event_tokens, held_news_urls

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = "ai-modes.json"
VERSION = 1
GRAVE, USEFUL = 4, 2
SLOTS = (4, 10, 14, 18, 22)
DUBAI = timedelta(hours=4)
URGENT_WAIT = timedelta(hours=2)   # between two reviews of one theatre
MAX_AGE = timedelta(hours=24)
CRISIS_STORIES, CRISIS_WINDOW = 4, timedelta(hours=6)
KEEP = timedelta(days=30)


def mark(url):
    return hashlib.sha256(str(url).encode()).hexdigest()[:10]


def stories(rows):
    """Distinct developments: rows of one story, or in much the same words, are one."""
    out = []
    for row in rows:
        words = event_tokens(row["title"])
        if not any(row["story"] and row["story"] == other["story"] or len(words & seen) >= max(2, .5 * len(words)) for other, seen in out):
            out.append((row, words))
    return [row for row, _ in out]


def read(key, rows, state, store, now):
    """(mode, why) for one theatre since its last planned review."""
    seen, last = set(state["seen"]), parse_time(state["reviewedAt"])
    old = [event_tokens(r["title"]) for r in rows if mark(r["url"]) in seen]
    fresh = [r for r in rows if mark(r["url"]) not in seen and levels.evidence_ok([r])]
    # Another outlet's account of a story the last review read is not new.
    fresh = [r for r in stories(fresh) if not any(len(event_tokens(r["title"]) & o) >= max(2, .5 * len(event_tokens(r["title"]))) for o in old)]
    grave = [r for r in fresh if r["severity"] >= GRAVE]
    turned = [f for f in store.get("facts") or [] if f.get("theatre") == key and f.get("status") == "corrected"
              and (parse_time(f.get("since")) or last) > last]
    turned += [c for c in store.get("conflicts") or [] if c.get("where") == f"theatre:{key}" and c.get("kind") == "reversed"
               and (parse_time(c.get("since")) or last) > last]
    if sum(now - parse_time(r["publishedAt"]) <= CRISIS_WINDOW for r in grave) >= CRISIS_STORIES:
        return "urgent", grave[0]["title"]
    if turned:
        return "urgent", turned[0]["now"]
    useful = [r for r in fresh if r["severity"] >= USEFUL]
    return ("news", useful[0]["title"]) if useful else ("quiet", "")


def slot(now):
    """The start of the slot `now` falls in, as a UTC stamp."""
    local = now + DUBAI
    day = local.replace(hour=0, minute=0, second=0, microsecond=0)
    starts = [day + timedelta(days=d, hours=h) for d in (-1, 0) for h in SLOTS]
    return iso(max(s for s in starts if s <= local) - DUBAI)


def due(mode, age, opening):
    return mode == "urgent" and age >= URGENT_WAIT or opening and (mode != "quiet" or age >= MAX_AGE - timedelta(hours=1))


def update(store, evidence, fact_store, snapshot, now):
    """The next state. Pure: no files and no model."""
    if store.get("version") != VERSION:
        store = {"theatres": {}, "planned": [], "actual": []}
    theatres, planned, actual = dict(store["theatres"]), list(store["planned"]), list(store["actual"])
    ran, current = {}, slot(now)
    opening = store.get("slot", current) != current
    for key in levels.THEATRE_IDS:
        rows, state = evidence.get(key) or [], theatres.get(key)
        if not state:
            theatres[key] = {"mode": "quiet", "why": "", "reviewedAt": iso(now), "seen": sorted(mark(r["url"]) for r in rows)}
            continue
        mode, why = read(key, rows, state, fact_store, now)
        state = {**state, "mode": mode, "why": why[:160]}
        if rows and due(mode, now - parse_time(state["reviewedAt"]), opening):
            ran[key] = mode
            state.update(reviewedAt=iso(now), seen=sorted(mark(r["url"]) for r in rows))
        theatres[key] = state
    if ran:
        planned.append({"at": iso(now), "theatres": ran})
    reviewed, found = snapshot.get("levelsAssessedAt"), {k: v.get("level") for k, v in (snapshot.get("theatres") or {}).items()}
    if reviewed and (not actual or reviewed > actual[-1]["at"]):
        entry = {"at": reviewed, "levels": found}
        if actual:
            before = actual[-1]
            moved = [k for k in found if k in before["levels"] and found[k] != before["levels"][k]]
            covered = {k for p in planned if before["at"] < p["at"] <= max(reviewed, iso(now)) for k in p["theatres"]}
            open_moves = [k for k in moved if k in theatres and k not in covered]
            entry.update(moved=moved, missed=[k for k in open_moves if theatres[k]["mode"] == "quiet"],
                         later=[k for k in open_moves if theatres[k]["mode"] != "quiet"])
        actual.append(entry)
    recent = lambda rows: [r for r in rows if now - parse_time(r["at"]) <= KEEP]
    return {"version": VERSION, "mode": "silent", "updatedAt": iso(now), "startedAt": store.get("startedAt") or iso(now),
            "slot": current, "theatres": theatres, "planned": recent(planned), "actual": recent(actual)}


def summary(store):
    days = max((parse_time(store["updatedAt"]) - parse_time(store["startedAt"])).total_seconds() / 86400, .01)
    real = store["actual"][1:]
    plans, checks = len(store["planned"]), sum(len(p["theatres"]) for p in store["planned"])
    count = len(levels.THEATRE_IDS)
    calls = lambda n: -(-n // levels.BATCH)
    lines = [f"{days:.1f} days",
             f"now:   {len(real)} reviews, {len(real) * count} theatre checks, {len(real) * calls(count)} calls",
             f"rules: {plans} reviews, {checks} theatre checks, {sum(calls(len(p['theatres'])) for p in store['planned'])} calls",
             f"level moves: {sum(len(r['moved']) for r in real)}, missed by the rules: "
             + (", ".join(f"{k} {r['at'][:16]}" for r in real for k in r["missed"]) or "none")
             + f", caught at a later slot: {sum(len(r['later']) for r in real)}"]
    each = {k: [p["theatres"][k] for p in store["planned"] if k in p["theatres"]] for k in levels.THEATRE_IDS}
    lines += [f"  {k:8} {len(v):3} planned  " + ", ".join(f"{m} {v.count(m)}" for m in ("urgent", "news", "quiet") if m in v)
              for k, v in each.items()]
    return "\n".join(lines)


def replay(ref, since, until, every):
    def show(commit, name):
        try:
            return json.loads(subprocess.run(["git", "show", f"{commit}:data/{name}.json"], cwd=ROOT, capture_output=True, text=True,
                                             check=True).stdout)
        except (subprocess.CalledProcessError, ValueError):
            return {}
    log = subprocess.run(["git", "log", "--reverse", "--format=%H %cI", f"--since={since}", f"--until={until}", ref, "--", "data/feed.json"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout.splitlines()
    for line in log[::every]:
        commit, stamp = line.split(" ")
        now, desk, known = parse_time(stamp), show(commit, "desk"), show(commit, "facts")
        made = parse_time(known.get("generatedAt"))
        yield (levels.gather_evidence(show(commit, "feed"), show(commit, "wire-archive"), show(commit, "situation"), frozenset(), now),
               known if made and now - made <= facts.FRESH else {}, levels.snapshot_of(desk), now)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("what", nargs="?", choices=("run", "report", "replay"), default="run")
    parser.add_argument("--data", default=str(ROOT / "data"))
    parser.add_argument("--ref", default="origin/main")
    parser.add_argument("--since")
    parser.add_argument("--until", default="now")
    parser.add_argument("--every", type=int, default=2)
    args = parser.parse_args()
    data = Path(args.data)
    if args.what == "report":
        print(summary(load_json(data / OUTPUT, {})))
    elif args.what == "replay":
        store = {}
        for step in replay(args.ref, args.since, args.until, args.every):
            store = update(store, *step)
        print(summary(store))
    else:
        now = now_utc()
        evidence = levels.gather_evidence(load_json(data / "feed.json", {}), load_json(data / "wire-archive.json", {}),
                                          load_json(data / "situation.json", {}), held_news_urls(), now)
        store = update(load_json(data / OUTPUT, {}), evidence, facts.load(data, now), levels.snapshot_of(load_json(data / "desk.json", {})), now)
        atomic_io.write_json(data / OUTPUT, store, separators=(",", ":"))
        print("Modes: " + ", ".join(f"{k} {v['mode']}" for k, v in store["theatres"].items()))


if __name__ == "__main__":
    main()
