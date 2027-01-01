#!/usr/bin/env python3
"""Measure what the two AI readers settle (docs/SETTLING.md) against days whose events and severities are labelled.

python scripts/measure_settling.py         the recorded answers, at no cost
python scripts/measure_settling.py --ask   ask the readers again, about 30 cents. Do this before changing a model, a question or a limit.
"""
from collections import Counter
import gzip
import json
import os
from pathlib import Path
import sys

import death_tolls
import fetch_feeds as f
import fit_same_event
import settle_severity
import settle_stories
import settled

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/settling-benchmark.json.gz"


def recorded():
    return json.loads(gzip.decompress(FIXTURE.read_bytes()))


def matches(answers_for):
    """{"fit" or "check": (agreement by rules alone, agreement with the readers' answers)}"""
    found = {}
    for day in fit_same_event.days():
        before, after = found.setdefault(day["use"], (Counter(), Counter()))
        before.update(fit_same_event.agreement(day))
        after.update(fit_same_event.agreement(day, answers_for(day)))
    return found


def severity(rows):
    """{"fit" or "check": how many levels are right by rules alone and with the readers, and how many stories reach level 5 wrongly}"""
    found = {}
    for row in rows:
        level = settled.severity(row["rules"], row, death_tolls.deaths(row["reports"][0]["title"]))
        count = found.setdefault(row["use"], Counter(stories=0, rules=0, settled=0, rulesWrongAt5=0, settledWrongAt5=0))
        count["stories"] += 1
        for name, given in (("rules", row["rules"]), ("settled", level)):
            count[name] += given in row["right"]
            count[f"{name}WrongAt5"] += given == 5 and 5 not in row["right"]
    return found


def asked(day, readers):
    """What the site would learn about one edition: new doubts turn up once the first answers are applied."""
    answers = {}
    for _ in range(3):
        rows = fit_same_event.reports(day)
        f.enrich(rows, max(f.to_utc(row["t"]) for row in rows), matches=answers)
        if not (todo := settle_stories.doubts(rows, answers)):
            break
        answers.update(settle_stories.ask(todo, readers))
    return answers


def main():
    store = recorded()
    if "--ask" in sys.argv:
        from second_readers import Readers
        readers = Readers(os.environ["OPENAI_API_KEY"].strip())
        store["matches"] = {day["day"]: asked(day, readers) for day in fit_same_event.days()}
        texts = [settle_stories.told(row["reports"]) for row in store["severity"]]
        for row, one, two in zip(store["severity"], readers.first(texts, [settle_severity.KIND], "severity"),
                                 readers.second(texts, settle_severity.RULE, settled.LEVELS, "severity")):
            row.update(first=(one or {}).get("kind"), second=two)
        print(f"{readers.why.failed} readings failed")
    for use, (before, after) in matches(lambda day: store["matches"][day["day"]]).items():
        print(f"stories, {use} days: rules alone {dict(before)}\n{'':22}with readers {dict(after)}")
    for use, found in severity(store["severity"]).items():
        print(f"severity, {use} days: {dict(found)}")


if __name__ == "__main__":
    main()
