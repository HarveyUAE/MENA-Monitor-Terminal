"""The accuracy check that a release has to pass: a person marks the leading stories right or wrong.

    python3 scripts/accuracy_check.py sample data/feed.json > check.csv
    python3 scripts/accuracy_check.py score check.csv

Answer yes or no for each story in the last columns, in any spreadsheet:
  severity_right   the severity, 1 to 5, fits what the reports say happened
  label_right      the site's source label fits who reported it
  grouping_right   every grouped report is about the same event
A story is right when all three are. The check passes when 50 stories are marked, at least 90% are right and no story shown
at severity 5 has the wrong severity.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

STORIES = 50
RIGHT = 90  # per cent
CHECKS = ("severity_right", "label_right", "grouping_right")
SITE = "https://harveyuae.github.io/MENA-Monitor-Terminal/#wires/story/"
COLUMNS = ("story", "title", "severity", "evidence", "outlets", "link", *CHECKS, "notes")


def cell(value):
    """A headline must not run as a formula when the file is opened in a spreadsheet."""
    text = " ".join(str(value or "").split())
    return "'" + text if text[:1] in "=+-@" else text


def sample(feeds, limit=STORIES):
    """The highest-ranked stories, each once. With several snapshots, give the newest first."""
    rows, seen = [], set()
    for feed in feeds:
        for event in sorted(feed.get("events", []), key=lambda e: e.get("score", 0), reverse=True):
            story = event.get("eventId") or event.get("key")
            if not story or story in seen:
                continue
            seen.add(story)
            rows.append({"story": cell(story), "title": cell(event.get("title")), "severity": event.get("severity"),
                         "evidence": cell((event.get("evidence") or {}).get("label")),
                         "outlets": cell(", ".join(event.get("sources", []))), "link": SITE + str(story)})
            if len(rows) == limit:
                return rows
    return rows


def score(rows):
    marked, right, wrong, top, seen = 0, 0, dict.fromkeys(CHECKS, 0), [], set()
    for row in rows:
        story = (row.get("story") or "").strip()
        if not story or story in seen:
            raise ValueError(f"Missing or repeated story: {story or 'blank'}")
        seen.add(story)
        answers = {check: (row.get(check) or "").strip().lower() for check in CHECKS}
        if not any(answers.values()):
            continue
        if any(answer not in {"yes", "no"} for answer in answers.values()):
            raise ValueError(f"Story {story} needs yes or no in all three columns")
        marked += 1
        missed = [check for check, answer in answers.items() if answer == "no"]
        right += not missed
        for check in missed:
            wrong[check] += 1
        if "severity_right" in missed and str(row.get("severity")).strip() == "5":
            top.append(story)
    return {"stories": marked, "right": right, "shareRight": right / marked if marked else None,
            "wrong": wrong, "wrongAtSeverity5": top,
            "passed": marked >= STORIES and right * 100 >= marked * RIGHT and not top}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("sample").add_argument("snapshots", nargs="+", type=Path)
    commands.add_parser("score").add_argument("results", type=Path)
    args = parser.parse_args()
    if args.command == "sample":
        writer = csv.DictWriter(sys.stdout, COLUMNS, restval="", lineterminator="\n")
        writer.writeheader()
        writer.writerows(sample([json.loads(path.read_text(encoding="utf-8")) for path in args.snapshots]))
        return 0
    with args.results.open(encoding="utf-8-sig", newline="") as handle:
        result = score(list(csv.DictReader(handle)))
    print(json.dumps(result, indent=2))
    return 0 if result["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
