#!/usr/bin/env python3
"""Estimate GPS interference over MENA from the position accuracy aircraft broadcast.

Each ADS-B aircraft reports a Navigation Integrity Category (NIC). Many aircraft in one area
reporting NIC below 7, or losing GPS altogether, usually means jamming or spoofing. This samples
adsb.lol in 250 nm circles across the region, groups aircraft into 1-degree squares, and keeps a
rolling six-hour window so one quiet scan does not erase the picture.

Writes data/layers/gps.json. Run from the refresh workflow: python scripts/gps_scan.py
"""
import json
import math
import os
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from atomic_io import write_json  # noqa: E402
from safe_http import open_url, read_capped  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "layers" / "gps.json"
API = "https://api.adsb.lol/v2/point/{lat}/{lon}/250"
POINTS = [(26, 52), (24.5, 56.5), (33, 36), (33, 44), (35.5, 51), (29, 57), (21.5, 40), (15, 45),
          (30, 31), (38.5, 35), (32, 14), (35.5, 3), (33, -6.5)]
BOX = (-20.0, -2.0, 66.0, 46.0)  # west, south, east, north
WINDOW = timedelta(hours=6)
MIN_AIRCRAFT = 5
MIN_DEGRADED = 2
BUDGET_SECONDS = 100  # whole scan must finish inside the workflow step timeout
MAX_POSITION_AGE = 60  # seconds; older positions are not current


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(point):
    lat, lon = point
    request = urllib.request.Request(API.format(lat=lat, lon=lon), headers={"User-Agent": "mena-risk-terminal/1.0"})
    with open_url(request, timeout=25) as response:
        return json.loads(read_capped(response, 5_000_000)).get("ac", [])


def current(aircraft):
    """Airborne with a fresh position: ground traffic and stale fixes say nothing about interference."""
    if aircraft.get("alt_baro") == "ground":
        return False
    age = aircraft.get("seen_pos", aircraft.get("seen", 0))
    return not isinstance(age, (int, float)) or age <= MAX_POSITION_AGE


def degraded(aircraft):
    return aircraft.get("nic", 99) < 7 or "gpsOkBefore" in aircraft


def scan():
    seen, cells, reached = set(), {}, 0
    deadline = time.monotonic() + BUDGET_SECONDS

    def paced(point):
        if time.monotonic() > deadline:
            return None
        time.sleep(0.4)  # avoid bursts that draw 429s and drop whole areas
        return _safe(fetch, point)

    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(paced, POINTS):
            if result is None:
                continue
            reached += 1
            for a in result:
                lat, lon = a.get("lat"), a.get("lon")
                hex_id = a.get("hex")
                if a.get("type") != "adsb_icao" or not isinstance(hex_id, str) or not hex_id or hex_id in seen \
                        or not isinstance(a.get("nic"), int):
                    continue
                if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float))):
                    continue
                if not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]) or not current(a):
                    continue
                seen.add(hex_id)
                key = f"{math.floor(lon)},{math.floor(lat)}"
                total, bad, bad_ids, all_ids = cells.get(key, (0, 0, [], []))
                is_bad = degraded(a)
                cells[key] = (total + 1, bad + int(is_bad), bad_ids + [hex_id] if is_bad else bad_ids, all_ids + [hex_id])
    return reached, len(seen), cells


def _safe(fn, arg):
    for attempt in range(2):
        try:
            return fn(arg)
        except (OSError, ValueError) as error:
            print(f"{arg}: {type(error).__name__}: {error}", file=sys.stderr)
            time.sleep(2)
    return None


def pool(scans):
    """Combine the window's scans per grid cell, counting each aircraft once however many scans saw it.

    A scan stores a cell as [observations, degraded observations, degraded ids, all ids]. Older files hold
    only the first two or three fields; those scans can only add their raw counts, so they are summed
    separately and never mixed into the id sets.
    """
    cells = {}
    for scan_ in scans:
        for key, cell in scan_["cells"].items():
            entry = cells.setdefault(key, {"all": set(), "bad": set(), "plain_total": 0, "plain_bad": 0})
            total, bad = cell[0], cell[1]
            bad_ids = cell[2] if len(cell) > 2 and isinstance(cell[2], list) else None
            all_ids = cell[3] if len(cell) > 3 and isinstance(cell[3], list) else None
            if bad_ids is not None:
                entry["bad"].update(bad_ids)
            else:
                entry["plain_bad"] += bad
            if all_ids is not None:
                entry["all"].update(all_ids)
            else:
                entry["plain_total"] += total
    return {key: (len(e["all"]) + e["plain_total"], len(e["bad"]) + e["plain_bad"], e["all"]) for key, e in cells.items()}


def distinct_aircraft(scans):
    """Aircraft seen in the window, each counted once. Scans without id lists add their own count."""
    ids, plain = set(), 0
    for scan_ in scans:
        listed = [cell[3] for cell in scan_["cells"].values() if len(cell) > 3 and isinstance(cell[3], list)]
        if listed or not scan_["cells"]:
            ids.update(i for cell in listed for i in cell)
        else:
            plain += scan_.get("aircraft", 0)
    return len(ids) + plain


def features(scans):
    out = []
    for key, (total, bad, _ids) in sorted(pool(scans).items()):
        total = max(total, bad)  # a degraded aircraft is also an aircraft seen (older scans carried no id list)
        ratio = bad / total if total else 0
        if total < MIN_AIRCRAFT or bad < MIN_DEGRADED or ratio < 0.02:
            continue
        x, y = map(int, key.split(","))
        out.append({"type": "Feature",
                    "properties": {"id": "g" + key, "layer": "gps", "total": total, "bad": bad,
                                   "ratio": round(ratio * 100), "level": "high" if ratio > 0.1 else "medium",
                                   "title": "GPS interference"},
                    "geometry": {"type": "Polygon", "coordinates": [[[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]]}})
    return out


def main(now=None):
    now = now or datetime.now(timezone.utc)
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        previous = {}
    reached, aircraft, cells = scan()
    scans = [s for s in previous.get("scans", [])
             if now - datetime.fromisoformat(s["at"].replace("Z", "+00:00")) <= WINDOW]
    if not reached:
        print("No areas reached; leaving the file unchanged.")
        return 1  # the workflow step warns and carries on
    scans.append({"at": iso(now), "aircraft": aircraft, "cells": {k: list(v) for k, v in cells.items()}})
    data = {"version": 1, "generatedAt": scans[-1]["at"], "windowHours": WINDOW.total_seconds() / 3600,
            "scans": scans, "areas": f"{reached}/{len(POINTS)}",
            "aircraft": distinct_aircraft(scans),
            "source": "adsb.lol ADS-B feed; NIC below 7 or lost GPS counted as degraded",
            "features": features(scans)}
    write_json(OUT, data, separators=(",", ":"))
    print(f"GPS scan: {reached}/{len(POINTS)} areas, {aircraft} aircraft, {len(data['features'])} cells flagged over {len(scans)} scans")
    return 0


if __name__ == "__main__":
    sys.exit(main())
