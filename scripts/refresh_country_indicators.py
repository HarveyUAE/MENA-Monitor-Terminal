#!/usr/bin/env python3
"""Refresh comparable country indicators from the IMF World Economic Outlook.

One publisher, one vintage and one year for every country, so the columns can be compared. A country the IMF
does not project stays absent: the site then says the source has no figure rather than showing a blank.
"""
import json
import math
import re
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.request import Request

from atomic_io import write_json
from safe_http import FetchError, open_url, read_capped

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "country-indicators.json"
API = "https://www.imf.org/external/datamapper/api/v1/"
PAGE = "https://www.imf.org/external/datamapper/{}@WEO"
CODES = {
    "AE": "ARE", "SA": "SAU", "QA": "QAT", "KW": "KWT", "OM": "OMN", "BH": "BHR", "IR": "IRN", "IQ": "IRQ",
    "EG": "EGY", "IL": "ISR", "JO": "JOR", "LB": "LBN", "TR": "TUR", "SY": "SYR", "YE": "YEM", "LY": "LBY",
    "SD": "SDN", "DZ": "DZA", "MA": "MAR", "TN": "TUN",
}
INDICATORS = {
    "growth": ("NGDP_RPCH", "Real GDP growth", "%"),
    "inflation": ("PCPIPCH", "Inflation, annual average", "%"),
    "debt": ("GGXWDG_NGDP", "Government gross debt", "% of GDP"),
    "currentAccount": ("BCA_NGDPD", "Current account balance", "% of GDP"),
}
MONTHS = {name: number for number, name in enumerate(
    ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
     "November", "December"), 1)}


def fetch(path):
    # No User-Agent of our own: the IMF refuses clients that claim to be a browser and accepts Python's default.
    with open_url(Request(API + path), timeout=20) as response:
        return json.loads(read_capped(response, 6_000_000).decode("utf-8"))


def vintage(source):
    """'World Economic Outlook (October 2026)' -> '2026-10'."""
    match = re.search(r"World Economic Outlook \((\w+) (\d{4})\)", str(source))
    if not match or match[1] not in MONTHS:
        raise ValueError(f"unrecognised WEO vintage: {source!r}")
    return f"{match[2]}-{MONTHS[match[1]]:02d}"


def build(labels, series, year, checked_at):
    """One document from the IMF replies. Every indicator must come from the same outlook."""
    vintages = {vintage(labels["indicators"][code]["source"]) for code, _, _ in INDICATORS.values()}
    if len(vintages) != 1:
        raise ValueError(f"indicators come from different outlooks: {sorted(vintages)}")
    indicators = {}
    for key, (code, label, unit) in INDICATORS.items():
        published = series[code]["values"][code]
        values = {}
        for country, iso3 in CODES.items():
            value = (published.get(iso3) or {}).get(str(year))
            if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
                values[country] = round(float(value), 1)
        if len(values) < len(CODES) // 2:
            raise ValueError(f"{code} covers only {len(values)} countries for {year}")
        indicators[key] = {"label": label, "unit": unit, "sourceUrl": PAGE.format(code), "values": values}
    return {
        "version": 1, "source": "IMF World Economic Outlook", "vintage": vintages.pop(), "year": year,
        "checkedAt": checked_at, "indicators": indicators,
    }


def main():
    now = datetime.now(timezone.utc)
    try:
        labels = fetch("indicators")
        series = {code: fetch(code) for code, _, _ in INDICATORS.values()}
        document = build(labels, series, date.today().year, now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    except (FetchError, OSError, ValueError, KeyError, TypeError) as error:
        # Keep the published outlook. It carries its own vintage, so it stays correctly dated.
        print(f"::warning::IMF indicators unavailable, keeping the published file: {error}", file=sys.stderr)
        return 0
    try:
        previous = json.loads(OUTPUT.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        previous = None
    if previous and {**previous, "checkedAt": ""} == {**document, "checkedAt": ""}:
        print("IMF indicators unchanged")
        return 0
    write_json(OUTPUT, document, indent=2)
    print(f"IMF indicators: {document['vintage']} outlook, {document['year']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
