#!/usr/bin/env python3
"""Decide, once the news filter trial has ended, whether two AI readers may bring back reports that the rules drop. docs/FILTER-TRIAL.md.

The readers answer apart about every dropped report that the trial flagged or sampled, by the owner's scope. An examiner, the larger model that
also marks the 50 leading stories each week, then reads what they would bring back, mixed with headlines whose answer is known. The readers are
let in only when the examiner does well on the known ones, agrees with nearly all that they bring back, and it is worth having. Otherwise the
rules stay as they are. The result goes to data/filter-review.json, and the owner's alerts report it.
"""
import json
import os
import random
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import ai_usage
import filter_shadow as trial
import settled
from atomic_io import write_json
from self_check import EXAMINER, Examiner
from settle_filter import RULE, ask, text_of
from second_readers import Readers

KNOWN, AGREED = .8, .9      # the examiner's share of known headlines, and of what the readers bring back
READ = .95                  # the share of the reports that the readers have to answer about; a model may refuse a few
LEAST, A_DAY = 20, 3        # reports brought back in all, and those a day that the wire did not have
BATCH = 30


def ended(state, now):
    return bool(state.get("started")) and now >= min(trial.SUNSET, datetime.fromisoformat(state["started"]) + timedelta(days=trial.DAYS))


def examine(rows, examiner):
    """The examiner's "keep", "leave out" or "unclear" for each report, or None."""
    found = []
    for at in range(0, len(rows), BATCH):
        part = rows[at:at + BATCH]
        said = examiner.ask(RULE, "\n\n".join(f"ITEM {n}\n{text_of(row)}" for n, row in enumerate(part, 1))).get("answers")
        found += [said.get(str(n)) if isinstance(said, dict) else None for n in range(1, len(part) + 1)]
    return found


def review(state, cases, readers, examiner, now):
    rows = {}
    for row in state["flags"] + state["samples"]:
        if row["rule"] != "kept":
            rows.setdefault(trial.key_of(row), row)
    answers = ask(list(rows.items()), readers)
    back = [rows[key] for key, answer in answers.items() if answer["verdict"] == "keep"]
    refused = [rows[key] for key, answer in answers.items() if answer.get("second") not in (None, "keep")]     # by the second reader: closer calls
    mixed = back + refused + cases
    random.Random(len(rows)).shuffle(mixed)
    marks = {id(row): said for row, said in zip(mixed, examine(mixed, examiner))}
    known = sum(marks[id(case)] == ("keep" if case["expect"] == "keep" else "leave out") for case in cases)
    agreed, missing = sum(marks[id(row)] == "keep" for row in back), sum("wire" not in row for row in back)
    days = max(1, (min(now, datetime.fromisoformat(state["started"]) + timedelta(days=trial.DAYS)) - datetime.fromisoformat(state["started"])).total_seconds() / 86400)
    return {"at": now.isoformat(timespec="seconds"), "examiner": EXAMINER, "asked": len(rows), "read": len(answers), "broughtBack": len(back), "agreed": agreed, "notOnTheWire": missing,
            "refused": len(refused), "refusedAlike": sum(marks[id(row)] != "keep" for row in refused),
            "aDay": round(missing / days, 1), "known": [known, len(cases)],
            "on": known >= KNOWN * len(cases) and len(back) >= LEAST and agreed >= AGREED * len(back) and missing >= A_DAY * days}


def main():
    now, key = datetime.now(timezone.utc), os.environ.get("OPENAI_API_KEY", "").strip()
    state = json.loads((trial.DATA / "filter-shadow.json").read_text(encoding="utf-8"))
    if settled.REVIEW.exists() or not ended(state, now):
        return print("No review is due.")
    if not key:
        return print("OPENAI_API_KEY is not set: no review")
    if why := ai_usage.over_limit():
        return print(f"No review today: {why}")
    readers, examiner = Readers(key), Examiner(key)
    result = review(state, json.loads(trial.LABELLED.read_text(encoding="utf-8")), readers, examiner, now)
    print(json.dumps(result))
    if readers.why.failed or readers.late or examiner.failed or result["read"] < READ * result["asked"]:
        sys.exit("Not every report was read, so nothing is decided. The next run tries again.")
    write_json(settled.REVIEW, {"version": 1, "about": "Whether two AI readers may bring back reports that the news filter drops. No person decided it. See docs/FILTER-TRIAL.md.",
                                **result}, indent=1)


if __name__ == "__main__":
    main()
