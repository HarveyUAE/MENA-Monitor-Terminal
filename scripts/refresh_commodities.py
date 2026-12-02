#!/usr/bin/env python3
"""Publish USD spot histories using EIA series distributed by FRED."""
import csv
import io
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from event_monitor import ROOT, load_json, write_json
from fetch_feeds import fetch, iso

OUTPUT = ROOT / "data/commodities.json"
BENCHMARKS = {
    "brent": ("Brent crude", "DCOILBRENTEU", "https://www.eia.gov/dnav/pet/hist/RBRTED.htm"),
    "wti": ("WTI crude", "DCOILWTICO", "https://www.eia.gov/dnav/pet/hist/RWTCd.htm"),
}


def parse_prices(body, series, start, today):
    reader = csv.DictReader(io.StringIO(body.decode("utf-8-sig")))
    if reader.fieldnames not in (["observation_date", series], ["DATE", series]):
        raise ValueError("Unexpected FRED columns")
    date_key = reader.fieldnames[0]
    observations = {}
    for row in reader:
        raw = row[series]
        if raw is None or not row[date_key]:
            raise ValueError("Incomplete observation row")
        day = date.fromisoformat(row[date_key])
        if raw in ("", "."):
            continue
        value = float(raw)
        if not math.isfinite(value) or day > today:
            raise ValueError("Invalid observation")
        if day >= start:
            observations[day.isoformat()] = value
    if not observations:
        raise ValueError("Empty series")
    return sorted(observations.items())


def collect(key, previous, now):
    title, series, source_url = BENCHMARKS[key]
    today = now.date()
    start = today - timedelta(days=3 * 366)
    download = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={start}"
    info = {
        "id": key, "title": title, "type": "Spot", "frequency": "Daily", "unit": "USD/bbl",
        "source": "U.S. Energy Information Administration via FRED", "sourceUrl": source_url,
        "seriesUrl": f"https://fred.stlouisfed.org/series/{series}", "checkedAt": iso(now),
    }
    prior = previous.get("observations", [])
    try:
        received = parse_prices(fetch(download, timeout=20), series, start, today)
        if prior and received[-1][0] < prior[-1][0]:
            raise ValueError("Latest observation moved backwards")
        if len(received) < 240:
            raise ValueError("Historical response is incomplete")
        return {**info, "status": "ok", "lastSuccessAt": iso(now), "observations": received}
    except (OSError, RuntimeError, ValueError) as error:
        print(f"{key}: {type(error).__name__}: {error}")
        return {**info, "status": "retained" if prior else "unavailable",
                "lastSuccessAt": previous.get("lastSuccessAt"), "observations": prior}


def main():
    previous = {row["id"]: row for row in load_json(OUTPUT).get("series", [])}
    now = datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=len(BENCHMARKS)) as pool:
        rows = list(pool.map(lambda key: collect(key, previous.get(key, {}), now), BENCHMARKS))
    write_json(OUTPUT, {"version": 1, "series": rows})
    print(" | ".join(f"{row['id']}: {row['status']} ({len(row['observations'])} observations)" for row in rows))


if __name__ == "__main__":
    main()
