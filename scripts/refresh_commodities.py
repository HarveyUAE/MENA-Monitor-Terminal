#!/usr/bin/env python3
"""Publish EIA daily spot, U.S. dollar rate and World Bank monthly benchmark histories."""
import csv
import io
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from event_monitor import ROOT, load_json, write_json
from fetch_feeds import fetch, iso
from pink_sheet import BENCHMARKS as MONTHLY, LINK as PINK_LINK, PAGE as PINK_PAGE, monthly_prices
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

OUTPUT = ROOT / "data/commodities.json"
BENCHMARKS = {
    "brent": ("Brent crude", "DCOILBRENTEU", "https://www.eia.gov/dnav/pet/hist/RBRTED.htm"),
    "wti": ("WTI crude", "DCOILWTICO", "https://www.eia.gov/dnav/pet/hist/RWTCd.htm"),
    # Dollar rates: the peg anchor for the UAE, Saudi, Qatari, Bahraini and Omani central banks.
    "fed-upper": ("Fed funds target (upper)", "DFEDTARU", "https://www.federalreserve.gov/monetarypolicy/openmarket.htm"),
    "iorb": ("Interest on reserve balances", "IORB", "https://www.federalreserve.gov/monetarypolicy/reserve-balances.htm"),
    "sofr": ("SOFR", "SOFR", "https://www.newyorkfed.org/markets/reference-rates/sofr"),
}
RATE_SOURCES = {
    "fed-upper": ("Board of Governors of the Federal Reserve System via FRED", "Federal Reserve via FRED", "Policy rate"),
    "iorb": ("Board of Governors of the Federal Reserve System via FRED", "Federal Reserve via FRED", "Policy rate"),
    "sofr": ("Federal Reserve Bank of New York via FRED", "New York Fed via FRED", "Overnight rate"),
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
    source, label, kind = RATE_SOURCES.get(key, ("U.S. Energy Information Administration via FRED", "EIA via FRED", "Spot"))
    info = {
        "id": key, "title": title, "type": kind, "frequency": "Daily", "unit": "%" if key in RATE_SOURCES else "USD/bbl",
        "source": source, "sourceLabel": label, "sourceUrl": source_url,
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


def collect_monthly(previous, now):
    checked = iso(now)
    release, observed, url = None, {}, None
    try:
        page = fetch(PINK_PAGE, timeout=20).decode("utf-8")
        link = PINK_LINK.search(page)
        if not link:
            raise ValueError("Current Pink Sheet workbook link missing")
        url = link.group()
        start = (now.date() - timedelta(days=3 * 366)).replace(day=1)
        release, observed = monthly_prices(fetch(url, timeout=20), start, now.date())
    except (OSError, RuntimeError, ValueError, ParseError, BadZipFile, KeyError, IndexError, TypeError) as error:
        print(f"Pink Sheet: {type(error).__name__}: {error}")
    rows = []
    for key, (title, _, _, unit) in MONTHLY.items():
        prior = previous.get(key, {})
        series = observed.get(key, [])
        old = prior.get("observations", [])
        accepted = len(series) >= 30 and (not old or series[-1][0] >= old[-1][0]) and (
            not prior.get("released") or release >= prior["released"])
        rows.append({
            "id": key, "title": title, "type": "Monthly average", "frequency": "Monthly", "unit": unit,
            "source": "World Bank Commodity Price Data (The Pink Sheet)", "sourceLabel": "World Bank Pink Sheet",
            "sourceUrl": PINK_PAGE, "seriesUrl": (url if accepted else prior.get("seriesUrl")) or PINK_PAGE,
            "checkedAt": checked, "released": release if accepted else prior.get("released"),
            "lastSuccessAt": checked if accepted else prior.get("lastSuccessAt"),
            "status": "ok" if accepted else "retained" if old else "unavailable",
            "observations": series if accepted else old,
        })
    return rows


def main():
    previous = {row["id"]: row for row in load_json(OUTPUT).get("series", [])}
    now = datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=len(BENCHMARKS)+1) as pool:
        monthly = pool.submit(collect_monthly, previous, now)
        rows = list(pool.map(lambda key: collect(key, previous.get(key, {}), now), BENCHMARKS))
        rows.extend(monthly.result())
    write_json(OUTPUT, {"version": 1, "series": rows})
    print(" | ".join(f"{row['id']}: {row['status']} ({len(row['observations'])} observations)" for row in rows))


if __name__ == "__main__":
    main()
