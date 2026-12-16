"""Recompute how many stored headlines non_regional_reason() would drop.

Usage: python scripts/measure_non_regional.py [--list]
Runs over data/feed.json items and data/wire-archive.json items and prints drop counts. With --list it prints each
dropped headline so a person can look for false positives."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_feeds  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent


def measure(path):
    items = json.loads((ROOT / path).read_text(encoding="utf-8"))
    items = items["items"] if isinstance(items, dict) else items
    dropped = []
    for it in items:
        reason = fetch_feeds.non_regional_reason(it.get("title", ""))
        if reason:
            dropped.append((reason, it.get("title", "")))
    return len(items), dropped


if __name__ == "__main__":
    for path in ("data/feed.json", "data/wire-archive.json"):
        total, dropped = measure(path)
        print(f"{path}: dropped {len(dropped)} of {total}")
        if "--list" in sys.argv:
            for reason, title in sorted(set(dropped)):
                print(f"  [{reason}] {title}")
