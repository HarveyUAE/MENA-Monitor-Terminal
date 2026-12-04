#!/usr/bin/env python3
"""Safely sync data/desk.json from claude/desk-data without clobbering newer enrichment on main."""
import json
import os
import sys
from copy import deepcopy
from datetime import datetime, timedelta, timezone

MAIN_PATH = "data/desk.json"
HISTORY_PATH = "data/level-history.json"
HISTORY_DAYS = 180


def _parse_ts(val):
    if not val or not isinstance(val, str):
        return None
    s = val.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            return datetime.strptime(s, "%d %b %Y").replace(tzinfo=timezone.utc)
        except ValueError:
            return None


def _latest_ts(doc):
    stamps = [_parse_ts(doc.get("asOf"))]
    cols = doc.get("cols") or {}
    snap_rows = cols.get("snapshot") or []
    if snap_rows and isinstance(snap_rows[0], list) and len(snap_rows[0]) > 1 and isinstance(snap_rows[0][1], dict):
        stamps.append(_parse_ts(snap_rows[0][1].get("updated")))
    valid = [t for t in stamps if t is not None]
    return max(valid) if valid else datetime(1970, 1, 1, tzinfo=timezone.utc)


def _newer(current, incoming, envelope_newer):
    old = _parse_ts(current.get("updated") or current.get("asOf"))
    new = _parse_ts(incoming.get("updated") or incoming.get("asOf"))
    if not new:
        return not old and envelope_newer
    return not old or new > old or (new == old and envelope_newer)


def _merge_rows(old_rows, new_rows, envelope_newer, accept=None):
    merged = dict(old_rows)
    for key, row in new_rows:
        old = merged.get(key)
        if old is None or (_newer(old, row, envelope_newer) and (accept is None or accept(old, row))):
            merged[key] = row
    return [[key, row] for key, row in merged.items()]


def _complete_scorecard(old, new):
    """Preserve a comparable release when a refresh submits only some countries."""
    old_ids = {row["id"] for row in old.get("countries", [])}
    new_ids = {row["id"] for row in new.get("countries", [])}
    return old_ids <= new_ids


def _merge_context(old, new, envelope_newer):
    theatres = {}
    for context in (old, new):
        for key, row in context.get("theatres", {}).items():
            dated = {**row, "asOf": row.get("asOf") or context.get("asOf")}
            current = theatres.get(key)
            if current is None or _newer(current, dated, envelope_newer):
                # A fresh assessment can omit standing background such as actor profiles.
                if current and not row.get("asOf") and all(current.get(k) == v for k, v in row.items() if v):
                    continue
                theatres[key] = {**(current or {}), **{k: v for k, v in dated.items() if v}}
    if not theatres:
        return []
    newest = max((_parse_ts(row.get("asOf")) for row in theatres.values()),
                 key=lambda stamp: stamp or datetime.min.replace(tzinfo=timezone.utc))
    return [["theatres", {"asOf": newest.date().isoformat() if newest else None,
                          "theatres": theatres}]]


def merge_desk(current, incoming):
    envelope_newer = _latest_ts(incoming) > _latest_ts(current)
    merged = deepcopy(incoming if envelope_newer else current)
    cols = merged["cols"]
    old, new = current["cols"], incoming["cols"]
    for key in ("scenarios", "scorecards", "profiles", "markets"):
        if key in old or key in new:
            rule = _complete_scorecard if key == "scorecards" else None
            cols[key] = _merge_rows(old.get(key, []), new.get(key, []), envelope_newer, rule)
    if "context" in old or "context" in new:
        cols["context"] = _merge_context(dict(old.get("context", [])).get("theatres", {}),
                                         dict(new.get("context", [])).get("theatres", {}),
                                         envelope_newer)
    return merged


def _snap_theatres(doc):
    rows = (doc.get("cols") or {}).get("snapshot") or []
    if rows and isinstance(rows[0], list) and len(rows[0]) > 1 and isinstance(rows[0][1], dict):
        th = rows[0][1].get("theatres")
        return rows[0][1], th if isinstance(th, dict) else {}
    return {}, {}


def stamp_level_changes(cur, cand):
    """Record each theatre's previous level and when it changed.

    When a candidate moves a theatre to a new level, keep the old level as
    ``prev`` and the candidate's snapshot time as ``changedAt``. When the level
    is unchanged, carry the last recorded change forward so the history is not
    lost on routine refreshes. Returns the number of theatres that moved.
    """
    _, old = _snap_theatres(cur)
    snap, new = _snap_theatres(cand)
    when = snap.get("updated") or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    moved = 0
    for tid, t in new.items():
        if not isinstance(t, dict):
            continue
        o = old.get(tid) if isinstance(old.get(tid), dict) else {}
        try:
            n, p = int(t.get("level")), int(o.get("level"))
        except (TypeError, ValueError):
            continue
        if n != p:
            t["prev"], t["changedAt"] = p, when
            moved += 1
        elif "prev" not in t and o.get("prev") is not None and o.get("changedAt"):
            t["prev"], t["changedAt"] = o["prev"], o["changedAt"]
    return moved


def record_level_history(doc, path=HISTORY_PATH, now=None):
    """Keep a ledger of published level moves, newest first, from the snapshot's change stamps."""
    now = now or datetime.now(timezone.utc)
    try:
        with open(path, encoding="utf8") as source:
            old = json.load(source)["changes"]
    except (OSError, ValueError, KeyError, TypeError):
        old = []
    rows = {(row.get("theatre"), row.get("to"), row.get("at")): row for row in old}
    _, theatres = _snap_theatres(doc)
    for tid, t in theatres.items():
        if isinstance(t, dict) and t.get("prev") is not None and t.get("changedAt") and t.get("prev") != t.get("level"):
            row = {"theatre": tid, "from": t["prev"], "to": t.get("level"), "at": t["changedAt"]}
            rows.setdefault((tid, row["to"], row["at"]), row)
    cutoff = now - timedelta(days=HISTORY_DAYS)
    changes = sorted((row for row in rows.values() if (_parse_ts(row.get("at")) or now) >= cutoff),
                     key=lambda row: row.get("at", ""), reverse=True)
    if changes != old or not os.path.exists(path):
        with open(path, "w", encoding="utf8") as output:
            json.dump({"version": 1, "changes": changes}, output, ensure_ascii=False, indent=1)


def report_review_dates(doc, now=None):
    now = now or datetime.now(timezone.utc)
    cols = doc["cols"]
    tracked = [("Country risk scores", dict(cols.get("scorecards", [])).get("latest", {}), 7)]
    tracked += [(f"Scenario {key}", row, 2) for key, row in cols.get("scenarios", [])]
    for title, row, days in tracked:
        value = row.get("updated") or row.get("asOf")
        stamp = _parse_ts(value)
        prefix = "::warning::" if not stamp or now-stamp >= timedelta(days=days) else ""
        print(f"{prefix}{title} assessment date: {value or 'unavailable'}")


def main():
    if len(sys.argv) < 2:
        print("Usage: sync_desk.py <candidate_desk_json>", file=sys.stderr)
        return 0
    cand_path = sys.argv[1]
    if not os.path.exists(cand_path) or os.path.getsize(cand_path) == 0:
        print("Candidate desk.json missing or empty; keeping main.")
        return 0
    try:
        with open(cand_path, encoding="utf8") as source:
            cand = json.load(source)
    except Exception as e:
        print(f"Candidate desk.json invalid JSON ({e}); keeping main.")
        return 0
    if not isinstance(cand, dict) or "cols" not in cand:
        print("Candidate desk.json missing 'cols'; keeping main.")
        return 0
    if not os.path.exists(MAIN_PATH):
        with open(MAIN_PATH, "w", encoding="utf8") as output:
            json.dump(cand, output, ensure_ascii=False, separators=(",", ":"))
        print("Initialized data/desk.json from candidate.")
        return 0

    with open(MAIN_PATH, encoding="utf8") as source:
        cur = json.load(source)
    merged = merge_desk(cur, cand)
    moved = stamp_level_changes(cur, merged)
    report_review_dates(merged)
    record_level_history(merged)
    if merged == cur:
        print("Candidate contains no newer publishable analysis; keeping main.")
        return 0
    if moved:
        print(f"Theatre level changes recorded: {moved}.")
    with open(MAIN_PATH, "w", encoding="utf8") as output:
        json.dump(merged, output, ensure_ascii=False, separators=(",", ":"))
    print(f"Synced analysis from candidate ({_latest_ts(cand).isoformat()}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
