#!/usr/bin/env python3
"""Daily AI token totals for each script, so that a change in cost can be measured. `python scripts/ai_usage.py` prints them.

ai_drafts.Models calls record() for every billed reply when AI_USAGE_DIR is set, as the workflows do. Each script has its own
file, because the jobs publish separately. Embedding calls, and calls that end without a reply, carry no token count and are
not included. Nothing here may stop a draft.
"""
import json
import os
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import atomic_io

ROOT = Path(__file__).resolve().parents[1]
KEEP_DAYS = 35
# US dollars for a million tokens in and out at Gemini Helium's list price (21 December 2026); Flex is half. A dearer model is
# counted at twice that. It is an estimate to steer by, not the bill, which can be lower while a discount runs.
PRICE = (1.50, 7.50)
DAILY_USD = 10.0       # the repository variable AI_DAILY_USD changes it; 0 turns the limit off
ROUTINE_SHARE = 0.75   # what the frequent small jobs may spend between them, so the deep brief, levels and reviews can still run
ROUTINE = {"story_notes", "note_checks", "note_conflicts", "facts", "ai_drafts"}


def edit(change, now=None):
    """Apply `change(store, now)` to this script's file, when the run keeps one."""
    folder = os.environ.get("AI_USAGE_DIR", "").strip()
    if not folder:
        return
    try:
        path = Path(folder) / f"{Path(sys.argv[0]).stem or 'other'}.json"
        store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"version": 1, "days": {}}
        if change(store, now or datetime.now(timezone.utc)) is not False:
            atomic_io.write_json(path, store, indent=1)
    except Exception as error:   # a lost count must not lose a brief
        print(f"  usage not recorded: {type(error).__name__}", file=sys.stderr)


def out_of_credit(now=None):
    """Note when the account was first refused for lack of credit. The next billed reply clears it; check_staleness.py reads it."""
    def change(store, now):
        replies = [json.loads(path.read_text(encoding="utf-8")).get("lastReply") or "" for path in Path(os.environ["AI_USAGE_DIR"].strip()).glob("*.json")]
        if store.get("refusedSince", "") > max(replies, default=""):   # the same outage: keep its first time
            return False
        store["refusedSince"] = now.isoformat(timespec="seconds")
    edit(change, now)


def record(task, model, tier, usage, now=None):
    def change(store, now):
        if tier != "openrouter":   # the backup answers for another account
            store.pop("refusedSince", None)
            store["lastReply"] = now.isoformat(timespec="seconds")
        row = store["days"].setdefault(now.strftime("%Y-%m-%d"), {}).setdefault(f"{task}|{model}|{tier}", {"calls": 0, "in": 0, "out": 0})
        asked = int((usage or {}).get("prompt_tokens") or 0)
        row["calls"] += 1
        row["in"] += asked
        row["out"] += max(0, int((usage or {}).get("total_tokens") or 0) - asked)   # thinking is billed as output
        oldest = (now - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
        store["days"] = {day: rows for day, rows in store["days"].items() if day >= oldest}
    edit(change, now)


def cost(model, tier, row):
    if tier == "openrouter":   # another account
        return 0.0
    rate = (0.5 if tier == "flex" else 1) * (2 if "pro" in model else 1)
    return rate * (row.get("in", 0) * PRICE[0] + row.get("out", 0) * PRICE[1]) / 1e6


def spent(folder, day, jobs=None):
    """Estimated dollars billed on one UTC day, by every job or by those named. A file that cannot be read counts as nothing."""
    total = 0.0
    for path in Path(folder).glob("*.json"):
        if jobs and path.stem not in jobs:
            continue
        try:
            for name, row in json.loads(path.read_text(encoding="utf-8"))["days"].get(day, {}).items():
                _, model, tier = name.split("|")
                total += cost(model, tier, row)
        except (OSError, ValueError, KeyError, AttributeError, TypeError):
            continue
    return total


def is_routine():
    return Path(sys.argv[0]).stem in ROUTINE


def over_limit(now=None):
    """Why this job may not call Gemini any more today, or an empty string."""
    folder = os.environ.get("AI_USAGE_DIR", "").strip()
    try:
        limit = float(os.environ.get("AI_DAILY_USD", "").strip() or DAILY_USD)
    except ValueError:
        limit = DAILY_USD
    if not folder or not limit > 0:
        return ""
    now = now or datetime.now(timezone.utc)
    day = now.strftime("%Y-%m-%d")
    used, allowed, whose = spent(folder, day), limit, "all jobs"
    if used < allowed and is_routine():
        used, allowed, whose = spent(folder, day, ROUTINE), limit * ROUTINE_SHARE, "the small jobs"
    if used < allowed:
        return ""

    def change(store, now):
        if store.get("limitedOn") == now.strftime("%Y-%m-%d"):
            return False
        store["limitedOn"] = now.strftime("%Y-%m-%d")
    edit(change, now)
    return f"daily AI limit reached: about ${used:.2f} of ${allowed:.2f} for {whose}"


def totals(folder, since):
    out = {}
    for path in sorted(Path(folder).glob("*.json")):
        for day, rows in json.loads(path.read_text(encoding="utf-8"))["days"].items():
            if day >= since:
                for name, row in rows.items():
                    out.setdefault((path.stem, *name.split("|")), Counter()).update(row)
    return out


if __name__ == "__main__":
    week = (datetime.now(timezone.utc) - timedelta(days=6)).strftime("%Y-%m-%d")
    print(f"Since {week}\n{'script':20}{'work':10}{'model':26}{'tier':10}{'calls':>7}{'in':>12}{'out':>12}")
    for (script, task, model, tier), n in sorted(totals(ROOT / "data/ai-usage", week).items(), key=lambda x: -x[1]["out"]):
        print(f"{script:20}{task:10}{model:26}{tier:10}{n['calls']:>7}{n['in']:>12}{n['out']:>12}")
    for back in range(7):
        day = (datetime.now(timezone.utc) - timedelta(days=back)).strftime("%Y-%m-%d")
        print(f"{day}  about ${spent(ROOT / 'data/ai-usage', day):.2f}")
