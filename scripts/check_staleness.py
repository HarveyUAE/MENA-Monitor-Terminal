#!/usr/bin/env python3
"""Fail when a published data file is older than its freshness limit.

feed.json is refreshed every 15 minutes (the page shows "delayed" after 20), so 90 minutes
means several consecutive refreshes were missed. desk.json is edited less often, so it gets 72 hours.
Limits can be overridden with FEED_MAX_MINUTES and DESK_MAX_HOURS.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def newest(doc, keys):
    stamps = [parse_time(doc.get(key)) for key in keys] if isinstance(doc, dict) else []
    stamps = [stamp for stamp in stamps if stamp]
    return max(stamps) if stamps else None


def check(name, path, keys, limit, now):
    """Return a problem description, or None when the file is fresh enough."""
    try:
        doc = json.loads(Path(path).read_text(encoding="utf8"))
    except (OSError, ValueError) as error:
        return f"{name}: cannot read {path} ({error})"
    stamp = newest(doc, keys)
    if not stamp:
        return f"{name}: none of {', '.join(keys)} holds a valid timestamp"
    age = now - stamp
    if age > limit:
        return f"{name}: last updated {stamp.isoformat()} ({int(age.total_seconds() // 60)} minutes ago, limit {int(limit.total_seconds() // 60)})"
    if age < -timedelta(hours=1):
        return f"{name}: timestamp {stamp.isoformat()} is in the future"
    return None


def main(now=None):
    now = now or datetime.now(timezone.utc)
    feed_limit = timedelta(minutes=float(os.environ.get("FEED_MAX_MINUTES", "90")))
    desk_limit = timedelta(hours=float(os.environ.get("DESK_MAX_HOURS", "72")))
    problems = [p for p in (
        check("data/feed.json", ROOT / "data" / "feed.json", ("lastSuccessfulCheck",), feed_limit, now),
        check("data/desk.json", ROOT / "data" / "desk.json", ("asOf", "updated"), desk_limit, now),
    ) if p]
    for problem in problems:
        print(f"::error::Stale data: {problem}")
    if not problems:
        print("data/feed.json and data/desk.json are within their freshness limits.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
