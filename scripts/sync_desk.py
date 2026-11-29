#!/usr/bin/env python3
"""Safely sync data/desk.json from claude/desk-data without clobbering newer enrichment on main."""
import json
import os
import sys
from datetime import datetime, timezone

MAIN_PATH = "data/desk.json"


def _parse_ts(val):
    if not val or not isinstance(val, str):
        return None
    s = val.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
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


def _completeness(doc):
    cols = doc.get("cols") or {}
    sc_rows = cols.get("scorecards") or []
    sc_n = len(sc_rows[0][1].get("countries", [])) if sc_rows and len(sc_rows[0]) > 1 else 0
    ctx_rows = cols.get("context") or []
    th = ctx_rows[0][1].get("theatres", {}) if ctx_rows and len(ctx_rows[0]) > 1 else {}
    ctx_n = sum(1 for v in th.values() if v.get("actors") and v.get("disagree") and v.get("deskView"))
    return (sc_n, ctx_n)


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


def main():
    if len(sys.argv) < 2:
        print("Usage: sync_desk.py <candidate_desk_json>", file=sys.stderr)
        return 0
    cand_path = sys.argv[1]
    if not os.path.exists(cand_path) or os.path.getsize(cand_path) == 0:
        print("Candidate desk.json missing or empty; keeping main.")
        return 0
    try:
        cand = json.load(open(cand_path, encoding="utf8"))
    except Exception as e:
        print(f"Candidate desk.json invalid JSON ({e}); keeping main.")
        return 0
    if not isinstance(cand, dict) or "cols" not in cand:
        print("Candidate desk.json missing 'cols'; keeping main.")
        return 0
    if not os.path.exists(MAIN_PATH):
        json.dump(cand, open(MAIN_PATH, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
        print("Initialized data/desk.json from candidate.")
        return 0

    cur = json.load(open(MAIN_PATH, encoding="utf8"))
    ts_cur, ts_cand = _latest_ts(cur), _latest_ts(cand)
    comp_cur, comp_cand = _completeness(cur), _completeness(cand)

    if ts_cand < ts_cur:
        print(f"Candidate ({ts_cand.isoformat()}) older than main ({ts_cur.isoformat()}); keeping main.")
        return 0
    if ts_cand == ts_cur and comp_cand <= comp_cur:
        print(f"Candidate same timestamp ({ts_cand.isoformat()}) and not richer ({comp_cand} <= {comp_cur}); keeping main.")
        return 0

    # Preserve richer scorecards/context coverage if candidate dropped coverage on the same schema
    cur_cols = cur.get("cols") or {}
    cand_cols = cand.get("cols") or {}
    if comp_cand[0] < comp_cur[0] and cur_cols.get("scorecards"):
        cand_cols["scorecards"] = cur_cols["scorecards"]
    if comp_cand[1] < comp_cur[1] and cur_cols.get("context"):
        cand_cols["context"] = cur_cols["context"]
    cand["cols"] = cand_cols
    moved = stamp_level_changes(cur, cand)
    if moved:
        print(f"Theatre level changes recorded: {moved}.")

    json.dump(cand, open(MAIN_PATH, "w", encoding="utf8"), ensure_ascii=False, separators=(",", ":"))
    print(f"Synced data/desk.json ({ts_cur.isoformat()} -> {ts_cand.isoformat()}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
