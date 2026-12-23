#!/usr/bin/env python3
"""Observe official records and Pages independently, then review the pilot locally."""
import argparse
import csv
import json
import sys
import time
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path

from event_monitor import OFAC_LIST, ofac_rows, ukmto_rows
from fetch_feeds import fetch, to_utc

PAGES = "https://harveyuae.github.io/MENA-Monitor-Terminal/data/situation.json"
SOURCES = ("ukmto", "ofac")
DEADLINE = timedelta(minutes=10)


def utcnow():
    return datetime.now(timezone.utc)


def official_records(rows):
    return {
        row["recordId"]: {key: row[key] for key in
                          ("url", "title", "publishedAt", "precision", "source")}
        for row in rows
        if row.get("kind") == "official" and row.get("source") in SOURCES and row.get("recordId")
    }


def ukmto_records():
    records = official_records(ukmto_rows())
    if not records:
        raise ValueError("No in-scope UKMTO records in the incident index")
    return {"records": records}


def pages_records():
    snapshot = json.loads(fetch(f"{PAGES}?pilot={time.time_ns()}", timeout=12))
    if (snapshot.get("version") != 1 or not to_utc(snapshot.get("checkedAt"))
            or not isinstance(snapshot.get("events"), list) or not isinstance(snapshot.get("sources"), dict)
            or not all(key in snapshot["sources"] for key in SOURCES)):
        raise ValueError("Unrecognized Pages snapshot")
    rows = [row for event in snapshot["events"] for row in event["reports"]]
    return {"records": official_records(rows), "snapshotCheckedAt": snapshot["checkedAt"],
            "curatedOnly": snapshot.get("curatedOnly")}


def observe_endpoint(reader):
    started = utcnow()
    try:
        result = reader()
    except (OSError, ValueError, KeyError, AttributeError, TypeError, EOFError, HTTPException, zlib.error) as error:
        result = {"error": f"{type(error).__name__}: {error}"}
    return {"start": started.isoformat(), "end": utcnow().isoformat(), **result}


def observe(journal, every):
    readers = {
        "ukmto": ukmto_records,
        "ofac": lambda: {"records": official_records(ofac_rows(fetch(OFAC_LIST, timeout=25).decode("utf-8")))},
        "pages": pages_records,
    }
    with journal.open("a", encoding="utf-8") as output, ThreadPoolExecutor(max_workers=3) as executor:
        while True:
            started = time.monotonic()
            observed = dict(zip(readers, executor.map(observe_endpoint, readers.values())))
            print(json.dumps(observed, ensure_ascii=False), file=output, flush=True)
            print(" ".join(f"{key}={check.get('error', len(check.get('records', {})))}"
                           for key, check in observed.items()), file=sys.stderr)
            if not every:
                return
            time.sleep(max(0, 60 * every - (time.monotonic() - started)))


def start(check):
    return to_utc(check["start"])


def end(check):
    return to_utc(check["end"])


def complete(checks, until, max_gap):
    # The first attempt is the baseline. Each successive successful response
    # must finish within max_gap of the previous successful request's start.
    if not checks or "records" not in checks[0]:
        return False
    previous = checks[0]
    for check in checks[1:]:
        if start(previous) >= until:
            return True
        if "records" not in check:
            continue
        if start(check) < end(previous) or end(check) - start(previous) > max_gap:
            return False
        previous = check
    return start(previous) >= until


def timing(record_id, before_source, first_source, pages, max_gap):
    """Return a conservative deadline outcome using request-time bounds."""
    source_lower, source_upper = start(before_source), end(first_source)
    first_pages = next((poll for poll in pages if record_id in poll["records"]), None)
    page_upper = end(first_pages) if first_pages else None
    absent = [poll for poll in pages if record_id not in poll["records"]
              and (not first_pages or end(poll) <= start(first_pages))]
    before_pages = absent[-1] if absent else None
    page_lower = start(before_pages) if before_pages else None

    if source_upper - source_lower > max_gap:
        status = "uncertain"
    elif page_upper is not None and page_upper - source_lower <= DEADLINE:
        status = "within_10m"
    elif page_lower is not None and page_lower - source_upper > DEADLINE:
        status = "observed_late" if first_pages else "absent_after_deadline"
    else:
        status = "uncertain"
    return {
        "outcome": status,
        "lastSourceAbsenceRequestAt": before_source["start"],
        "sourceObservedAt": first_source["end"],
        "lastPagesAbsenceRequestAt": before_pages["start"] if before_pages else None,
        "pagesObservedAt": first_pages["end"] if first_pages else None,
    }


def report(batches, days, max_gap):
    if not batches:
        return {"result": "unknown", "reason": "No observations"}
    until = min(start(check) for check in batches[0].values()) + timedelta(days=days)
    tail = until + DEADLINE
    channels = {key: [batch[key] for batch in batches] for key in (*SOURCES, "pages")}
    coverage = {
        key: {"bounded": complete(checks, tail, max_gap),
              "failures": sum("error" in check for check in checks if start(check) <= tail)}
        for key, checks in channels.items()
    }
    pages = []
    for check in channels["pages"]:
        if "records" in check:
            pages.append(check)
            if start(check) >= tail:
                break
    outcomes = []
    baseline = {}
    for key in SOURCES:
        reads = [check for check in channels[key] if "records" in check]
        if not reads:
            continue
        clock = "Action date" if key == "ofac" else "Notice record created"
        source_baseline = set(reads[0]["records"])
        pages_baseline = {rid for rid, row in pages[0]["records"].items() if row["source"] == key} if pages else set()
        baseline[key] = {"sourceRecords": len(source_baseline),
                         "additionalPagesRecords": len(pages_baseline - source_baseline)}
        seen = source_baseline | pages_baseline
        for previous, current in zip(reads, reads[1:]):
            if end(current) > until:
                break
            for rid, row in current["records"].items():
                if rid not in seen:
                    outcomes.append({"recordId": rid, **row, "clockLabel": clock,
                                     **timing(rid, previous, current, pages, max_gap)})
            seen.update(current["records"])

    counts = {
        key: dict(Counter(row["outcome"] for row in outcomes if row["source"] == key))
        for key in SOURCES
    }
    total = len(outcomes)
    passed = sum(row["outcome"] == "within_10m" for row in outcomes)
    unknown = sum(row["outcome"] == "uncertain" for row in outcomes)
    result = "unknown"
    if total > unknown and all(item["bounded"] for item in coverage.values()):
        if passed * 100 >= total * 95:
            result = "met"
        elif (passed + unknown) * 100 < total * 95:
            result = "missed"
    return {
        "result": result, "target": "95% within 10 minutes", "sourceCohortEndsAt": until.isoformat(),
        "coverage": coverage, "baselineExcludedBySource": baseline, "countsBySource": counts,
        "cohortSize": total, "classifiedRecords": total - unknown,
        "within10mClassified": passed,
        "within10mCountBounds": [passed, passed + unknown],
        "records": outcomes,
    }


def duplicate_report(rows):
    """Review group labels on rendered slots, with one label per development."""
    valid = rows and all(
        row.get("slot") == str(slot) and (row.get("group") or "").strip() and (row.get("url") or "").strip()
        for slot, row in enumerate(rows, 1)
    )
    if not valid:
        return {"result": "unknown", "slots": len(rows),
                "reason": "Supply consecutive rendered slots with group labels"}
    duplicates = len(rows) - len({row["group"].strip() for row in rows})
    return {"result": "met" if duplicates * 100 < len(rows) * 5 else "missed",
            "target": "Fewer than 5% duplicate slots",
            "slots": len(rows), "duplicateSlots": duplicates}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    log = commands.add_parser("observe", help="Append an independent poll to a local journal")
    log.add_argument("journal", type=Path)
    log.add_argument("--every", type=int, default=0, metavar="MINUTES")
    score = commands.add_parser("report", help="Evaluate prospectively observed timing")
    score.add_argument("journal", type=Path)
    score.add_argument("--days", type=int, default=7)
    score.add_argument("--max-gap-minutes", type=int, default=7)
    duplicates = commands.add_parser("duplicates", help="Evaluate one CSV sample of rendered slots")
    duplicates.add_argument("sample", type=Path)
    args = parser.parse_args()

    if args.command == "observe":
        if args.every < 0:
            parser.error("--every must be nonnegative")
        try:
            observe(args.journal, args.every)
        except KeyboardInterrupt:
            pass
        return

    if args.command == "report":
        if args.days < 1 or not 1 <= args.max_gap_minutes < 10:
            parser.error("Use a positive window and a maximum gap shorter than 10 minutes")
        with args.journal.open(encoding="utf-8") as source:
            result = report([json.loads(line) for line in source], args.days,
                            timedelta(minutes=args.max_gap_minutes))
    else:
        with args.sample.open(encoding="utf-8-sig", newline="") as source:
            result = duplicate_report(list(csv.DictReader(source)))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
