#!/usr/bin/env python3
"""Run hormuz_memory.py over the snapshots in git history and score it against scripts/fixtures/hormuz_labels.json.

    git fetch --depth=2000 origin main
    python scripts/hormuz_replay.py --ref origin/main --since 2026-12-18T23:00:00Z --until 2026-12-24T15:00:00Z

A development counts as found when an entry logged from an hour before to a day after its first report matches its pattern.
"""
import argparse
import json
import re
import subprocess
from collections import Counter
from datetime import timedelta
from pathlib import Path

import hormuz_memory as memory
from ai_drafts import parse_time

ROOT = Path(__file__).resolve().parents[1]
FILES = ("situation", "feed", "facts", "portwatch")


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def replay(ref, since, until, every=1):
    commits = [line.split(" ") for line in git("log", "--reverse", "--format=%H %cI", f"--since={since}", f"--until={until}", ref, "--",
                                               "data/feed.json").splitlines()]
    store, runs, skipped = {}, 0, 0
    for commit, stamp in commits[::every]:
        now, docs = parse_time(stamp), {}
        for name in FILES:
            try:
                docs[name] = json.loads(git("show", f"{commit}:data/{name}.json"))
            except (subprocess.CalledProcessError, ValueError):
                docs[name] = {}
        if not docs["feed"]:
            skipped += 1
            continue
        made = parse_time(docs["facts"].get("generatedAt")) if docs["facts"] else None
        if not made or now - made > memory.facts.FRESH:
            docs["facts"] = {}
        store = memory.update(store, docs["situation"], docs["feed"], docs["facts"], docs["portwatch"], now)
        runs += 1
    return store, runs, skipped


def score(store, labels):
    out = []
    for label in labels:
        at = parse_time(label["at"])
        hits = [h for h in store["history"] if re.search(label["match"], f"{h['change']} {h['text']}", re.I)
                and timedelta(hours=-1) <= parse_time(h["at"]) - at <= timedelta(hours=24)]
        first = min(hits, key=lambda h: (h["level"] != "material", h["at"]), default=None)
        out.append({**label, "level": first["level"] if first else None,
                    "delay": min((round((parse_time(h["at"]) - at).total_seconds() / 60) for h in hits), default=None),
                    "text": first["text"][:90] if first else ""})
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ref", default="origin/main")
    parser.add_argument("--since", required=True)
    parser.add_argument("--until", required=True)
    parser.add_argument("--every", type=int, default=1)
    parser.add_argument("--labels", default=str(ROOT / "scripts/fixtures/hormuz_labels.json"))
    parser.add_argument("--out", help="also write the resulting store here")
    args = parser.parse_args()
    store, runs, skipped = replay(args.ref, args.since, args.until, args.every)
    if args.out:
        Path(args.out).write_text(json.dumps(store, indent=1, ensure_ascii=False))
    print(f"{runs} snapshots, {skipped} unreadable; {len(store['history'])} changes: {dict(Counter(h['level'] for h in store['history']))}")
    print("counts:", dict(sum((Counter(day) for day in store["counts"].values()), Counter())))
    rows = score(store, json.loads(Path(args.labels).read_text())["labels"])
    for part in dict.fromkeys(r["set"] for r in rows):
        mine = [r for r in rows if r["set"] == part]
        print(f"\n{part}: {sum(r['level'] == 'material' for r in mine)} material, {sum(r['level'] == 'detail' for r in mine)} as detail, "
              f"{sum(r['level'] is None for r in mine)} missed, of {len(mine)}")
        for r in mine:
            print(f"  {str(r['level'] or 'MISSED'):9} {str(r['delay']):>5} min  {r['what']}  <- {r['text']}")


if __name__ == "__main__":
    main()
