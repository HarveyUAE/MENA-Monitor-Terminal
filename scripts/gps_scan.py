#!/usr/bin/env python3
"""Estimate GPS interference over MENA from the position accuracy aircraft broadcast.

Each ADS-B aircraft reports a Navigation Integrity Category (NIC). Many aircraft in one area
reporting NIC below 7, or losing GPS altogether, usually means jamming or spoofing. This samples
adsb.lol in 250 nm circles across the region, groups aircraft into 1-degree squares, and keeps a
rolling six-hour window so one quiet scan does not erase the picture.

Writes data/layers/gps.json. Run from the refresh workflow: python scripts/gps_scan.py
"""
import json
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "layers" / "gps.json"
API = "https://api.adsb.lol/v2/point/{lat}/{lon}/250"
POINTS = [(26, 52), (24.5, 56.5), (33, 36), (33, 44), (35.5, 51), (29, 57), (21.5, 40), (15, 45),
          (30, 31), (38.5, 35), (32, 14), (35.5, 3), (33, -6.5)]
BOX = (-20.0, -2.0, 66.0, 46.0)  # west, south, east, north
WINDOW = timedelta(hours=6)
MIN_AIRCRAFT = 5
MIN_DEGRADED = 2


def iso(moment):
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def fetch(point):
    lat, lon = point
    request = urllib.request.Request(API.format(lat=lat, lon=lon), headers={"User-Agent": "mena-risk-terminal/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        return json.load(response).get("ac", [])


def degraded(aircraft):
    return aircraft.get("nic", 99) < 7 or "gpsOkBefore" in aircraft


def scan():
    seen, cells, reached = set(), {}, 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        for result in pool.map(lambda p: _safe(fetch, p), POINTS):
            if result is None:
                continue
            reached += 1
            for a in result:
                lat, lon = a.get("lat"), a.get("lon")
                if a.get("type") != "adsb_icao" or a.get("hex") in seen or not isinstance(a.get("nic"), int):
                    continue
                if not (isinstance(lat, (int, float)) and isinstance(lon, (int, float))):
                    continue
                if not (BOX[0] <= lon <= BOX[2] and BOX[1] <= lat <= BOX[3]):
                    continue
                seen.add(a["hex"])
                key = f"{int(lon // 1)},{int(lat // 1)}"
                total, bad = cells.get(key, (0, 0))
                cells[key] = (total + 1, bad + int(degraded(a)))
    return reached, len(seen), cells


def _safe(fn, arg):
    for attempt in range(2):
        try:
            return fn(arg)
        except (OSError, ValueError) as error:
            print(f"{arg}: {type(error).__name__}: {error}", file=sys.stderr)
            time.sleep(2)
    return None


def features(scans):
    totals = {}
    for s in scans:
        for key, (total, bad) in s["cells"].items():
            t, b = totals.get(key, (0, 0))
            totals[key] = (t + total, b + bad)
    out = []
    for key, (total, bad) in sorted(totals.items()):
        ratio = bad / total
        if total < MIN_AIRCRAFT or bad < MIN_DEGRADED or ratio < 0.02:
            continue
        x, y = map(int, key.split(","))
        out.append({"type": "Feature",
                    "properties": {"id": "g" + key, "layer": "gps", "total": total, "bad": bad,
                                   "ratio": round(ratio * 100), "level": "high" if ratio > 0.1 else "medium",
                                   "title": "GPS interference"},
                    "geometry": {"type": "Polygon", "coordinates": [[[x, y], [x + 1, y], [x + 1, y + 1], [x, y + 1], [x, y]]]}})
    return out


def main():
    now = datetime.now(timezone.utc)
    try:
        previous = json.loads(OUT.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        previous = {}
    reached, aircraft, cells = scan()
    scans = [s for s in previous.get("scans", [])
             if now - datetime.fromisoformat(s["at"].replace("Z", "+00:00")) <= WINDOW]
    if reached:
        scans.append({"at": iso(now), "aircraft": aircraft, "cells": {k: list(v) for k, v in cells.items()}})
    if not scans:
        print("No areas reached and no recent scans; leaving the file unchanged.")
        return 0
    data = {"version": 1, "generatedAt": scans[-1]["at"], "windowHours": WINDOW.total_seconds() / 3600,
            "scans": scans, "areas": f"{reached}/{len(POINTS)}",
            "aircraft": sum(s["aircraft"] for s in scans),
            "source": "adsb.lol ADS-B feed; NIC below 7 or lost GPS counted as degraded",
            "features": features(scans)}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"GPS scan: {reached}/{len(POINTS)} areas, {aircraft} aircraft, {len(data['features'])} cells flagged over {len(scans)} scans")
    return 0


if __name__ == "__main__":
    sys.exit(main())
