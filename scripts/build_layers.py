#!/usr/bin/env python3
"""Build static map layers that change rarely and cannot be fetched from the browser.

Undersea cables: TeleGeography Submarine Cable Map (CC BY-NC-SA 3.0), clipped to the MENA
region and simplified. Run occasionally: python scripts/build_layers.py
"""
import json
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from safe_http import open_url, read_capped  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
CABLES = "https://www.submarinecablemap.com/api/v3/cable/cable-geo.json"
# Longitude/latitude box covering the Maghreb to Iran and the Horn of Africa.
WEST, SOUTH, EAST, NORTH = -20.0, -2.0, 66.0, 46.0


def inside(point):
    lon, lat = point[:2]
    return WEST <= lon <= EAST and SOUTH <= lat <= NORTH


def simplify(line):
    out = []
    for lon, lat, *_ in line:
        point = [round(lon, 2), round(lat, 2)]
        if not out or out[-1] != point:
            out.append(point)
    return out


def build_cables():
    request = urllib.request.Request(CABLES, headers={"User-Agent": "mena-risk-terminal/1.0"})
    with open_url(request, timeout=60) as response:
        data = json.loads(read_capped(response, 20_000_000))
    features = []
    for feature in data.get("features", []):
        geometry = feature.get("geometry") or {}
        lines = geometry.get("coordinates", [])
        if geometry.get("type") == "LineString":
            lines = [lines]
        elif geometry.get("type") != "MultiLineString":
            continue
        kept = [simplify(line) for line in lines if any(inside(p) for p in line)]
        kept = [line for line in kept if len(line) >= 2]
        if kept:
            props = feature.get("properties", {})
            features.append({"type": "Feature",
                             "properties": {"name": props.get("name", ""), "color": props.get("color", "")},
                             "geometry": {"type": "MultiLineString", "coordinates": kept}})
    return {"type": "FeatureCollection",
            "attribution": "Submarine cables: TeleGeography Submarine Cable Map, CC BY-NC-SA 3.0",
            "features": features}


def main():
    out = ROOT / "data" / "layers"
    out.mkdir(parents=True, exist_ok=True)
    cables = build_cables()
    (out / "cables.geojson").write_text(json.dumps(cables, separators=(",", ":")) + "\n", encoding="utf-8")
    print(f"cables: {len(cables['features'])} features")
    return 0


if __name__ == "__main__":
    sys.exit(main())
