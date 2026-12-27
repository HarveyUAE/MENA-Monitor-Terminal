#!/usr/bin/env python3
"""Publish daily close histories, EIA spot oil, U.S. dollar rates and the monthly benchmarks no free daily feed covers."""
import csv
import io
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

from event_monitor import ROOT, load_json, write_json
from fetch_feeds import fetch, iso
from market_quotes import CHART_ERRORS, LIVE, NAMES, contract_symbol, daily_history, positive, quote_url, splice, valid_quote
from pink_sheet import BENCHMARKS as PINK, LINK as PINK_LINK, PAGE as PINK_PAGE, monthly_prices
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

OUTPUT = ROOT / "data/commodities.json"
BENCHMARKS = {
    "brent-spot": ("Brent crude spot", "DCOILBRENTEU", "https://www.eia.gov/dnav/pet/hist/RBRTED.htm"),
    "wti-spot": ("WTI crude spot", "DCOILWTICO", "https://www.eia.gov/dnav/pet/hist/RWTCd.htm"),
    # Dollar rates: the peg anchor for the UAE, Saudi, Qatari, Bahraini and Omani central banks.
    "fed-upper": ("Fed funds target (upper)", "DFEDTARU", "https://www.federalreserve.gov/monetarypolicy/openmarket.htm"),
    "iorb": ("Interest on reserve balances", "IORB", "https://www.federalreserve.gov/monetarypolicy/reserve-balances.htm"),
    "sofr": ("SOFR", "SOFR", "https://www.newyorkfed.org/markets/reference-rates/sofr"),
}
# id: (title, unit, live quote key or None, daily history symbol). A row without a live quote shows its last close.
DAILY = {
    "brent": ("Brent crude", "USD/bbl", "BZ", None),
    "wti": ("WTI crude", "USD/bbl", "CL", None),
    "dubai-crude": ("Dubai crude", "USD/bbl", None, "DCB=F"),
    "ttf": ("Dutch TTF gas", "EUR/MWh", "TTF", None),
    "jkm": ("Asian LNG (JKM)", "USD/MMBtu", None, "JKM=F"),
    "henry-hub": ("Henry Hub gas", "USD/MMBtu", "NG", None),
    "wheat": ("US HRW wheat", "USD/metric ton", "KE", None),
    "maize": ("Maize", "USD/metric ton", "ZC", None),
    "soybeans": ("Soybeans", "USD/metric ton", "ZS", None),
    "palm-oil": ("Palm oil", "USD/metric ton", None, "CPO=F"),
    "coffee": ("Arabica coffee", "USD/kg", "KC", None),
    "cocoa": ("Cocoa", "USD/kg", "CC", None),
    "sugar": ("World sugar", "USD/kg", "SB", None),
    "gold": ("Gold", "USD/troy oz", "GC", None),
    "silver": ("Silver", "USD/troy oz", "SI", None),
    "copper": ("Copper", "USD/metric ton", "HG", None),
    "aluminium": ("Aluminium", "USD/metric ton", "ALI", None),
    "iron-ore": ("Iron ore", "USD/metric ton", None, "TIO=F"),
    "urea": ("Urea, Brazil", "USD/metric ton", None, "UFB=F"),
    "egp": ("Egyptian pound", "EGP per USD", "EGP", None),
    "try": ("Turkish lira", "TRY per USD", "TRY", None),
    "ils": ("Israeli shekel", "ILS per USD", "ILS", None),
}
HISTORY_DAYS = 550   # covers the one-year comparison and the pre-war baseline
# Exchange suffixes for the named contract behind a live quote, used where Yahoo's continuous history is short or stale.
SUFFIX = {"BZ": "NYM", "NG": "NYM", "ALI": "CMX", "CC": "NYB", "HG": "CMX", "SI": "CMX", "KC": "NYB"}
# Read monthly: no free daily price exists for these.
MONTHLY = {key: row for key, row in PINK.items() if key not in DAILY}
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
            if observations.get(day.isoformat(), value) != value:
                raise ValueError("Conflicting FRED observations")
            observations[day.isoformat()] = value
    if not observations:
        raise ValueError("Empty series")
    return sorted(observations.items())


def collect(key, previous, now):
    title, series, source_url = BENCHMARKS[key]
    today = now.date()
    start = today - timedelta(days=3 * 366)
    download = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={start}&coed={today}"
    source, label, kind = RATE_SOURCES.get(key, ("U.S. Energy Information Administration via FRED", "EIA via FRED", "Spot"))
    info = {
        "id": key, "title": title, "type": kind, "frequency": "Daily", "unit": "%" if key in RATE_SOURCES else "USD/bbl",
        "source": source, "sourceLabel": label, "sourceUrl": source_url,
        "seriesUrl": f"https://fred.stlouisfed.org/series/{series}", "checkedAt": iso(now),
    }
    prior = previous.get("observations", []) if previous.get("unit", info["unit"]) == info["unit"] and previous.get("frequency", "Daily") == "Daily" else []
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
                "lastSuccessAt": previous.get("lastSuccessAt") if prior else None, "observations": prior}


def inferred_usd(anchor):
    source = "Yahoo Finance · USD inferred from prior closes"
    return {"currencyBasis": "inferred", "currencyAnchor": anchor, "sourceLabel": source, "source": source}


def verify_usd_overlap(published, received):
    """Require agreement at the latest date and on at least three distinct recent dates."""
    if not isinstance(published, list) or not 3 <= len(published) <= 5:
        raise ValueError("Missing USD reference closes")
    dates = [day for day, price in published if positive(price) and date.fromisoformat(day).isoformat() == day]
    if len(dates) != len(published) or dates != sorted(set(dates)):
        raise ValueError("Invalid USD reference closes")
    matches = [day for day, price in published if received.get(day) == price]
    if len(matches) < 3 or matches[-1] != dates[-1]:
        raise ValueError("Insufficient overlap with published USD closes")


def collect_daily(key, previous, now, quotes):
    title, unit, quote, symbol = DAILY[key]
    symbol, currency, factor = LIVE[quote] if quote else (symbol, "USD", 1)
    info = {
        "id": key, "title": title, "type": "Exchange rate" if symbol.endswith("=X") else "Futures", "frequency": "Daily",
        "unit": unit, "source": "Yahoo Finance, daily close", "sourceLabel": "Yahoo Finance",
        "sourceUrl": f"https://finance.yahoo.com/quote/{symbol}/", "checkedAt": iso(now), **({"quote": quote} if quote else {}),
    }
    prior = previous.get("observations", []) if (previous.get("unit") == unit and previous.get("frequency") == "Daily"
                                               and previous.get("id") == key and previous.get("sourceUrl") == info["sourceUrl"]) else []
    inferred = previous.get("currencyBasis") == "inferred"
    currency_info = {}

    def verify_usd(received):
        recent = prior[-5:]
        verify_usd_overlap(recent, received)
        # Do not let successive inferred releases replace their original reference.
        anchor = previous.get("currencyAnchor") if inferred else recent
        verify_usd_overlap(anchor, received)
        latest, last = recent[-1]
        for day, price in sorted(received.items()):
            if day > latest:
                if abs(price / last - 1) > 0.5:
                    raise ValueError("Possible change in USD price scale")
                last = price
        currency_info.update(inferred_usd(anchor))

    cutoff = (now.date() - timedelta(days=HISTORY_DAYS)).isoformat()
    named_info = {}
    try:
        try:
            history = daily_history(symbol, currency, factor, now.date(), verify_usd)
        except CHART_ERRORS:
            if quote not in SUFFIX:
                raise
            history = []   # Yahoo keeps no continuous history for cocoa.
        tick = quotes.get(quote) if quote in SUFFIX and isinstance(quotes, dict) else None
        if (tick and valid_quote(quote, tick, now.timestamp()) and tick.get("contract")
                and not tick.get("retained") and now.timestamp() - tick["at"] <= 4 * 86400):
            contract = tick["contract"]
            month, year = contract.split()
            named = contract_symbol(quote, SUFFIX[quote], int(year), NAMES.index(month) + 1)
            try:
                current = daily_history(named, currency, factor, now.date())
                days = 10
                merged = splice(history, current, days)
                if merged is not history:
                    used = current if merged is current else current[-days:]
                    first = next((day for day, _ in used if day >= cutoff), None)
                    if not first:
                        raise ValueError("Stale named history")
                    named_info["namedHistory"] = {"symbol": named, "contract": contract, "from": first,
                                                  "through": current[-1][0], "sourceUrl": quote_url(named)}
                    history = merged
            except CHART_ERRORS as error:
                print(f"{named}: {type(error).__name__}: {error}")
        history = [row for row in history if row[0] >= cutoff]
        if len(history) < 200:
            raise ValueError("Historical response is incomplete")
        if prior and history[-1][0] < prior[-1][0]:
            raise ValueError("Latest observation moved backwards")
        return {**info, **named_info, **currency_info, "status": "ok", "lastSuccessAt": iso(now), "observations": history}
    except CHART_ERRORS as error:
        if prior and inferred:
            info.update(inferred_usd(previous.get("currencyAnchor")))
        if prior and previous.get("namedHistory"):
            info["namedHistory"] = previous["namedHistory"]
        print(f"{key}: {type(error).__name__}: {error}")
        return {**info, "status": "retained" if prior else "unavailable",
                "lastSuccessAt": previous.get("lastSuccessAt") if prior else None, "observations": prior}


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
    quotes = load_json(ROOT / "data/market-quotes.json")
    now = datetime.now(timezone.utc)
    with ThreadPoolExecutor(max_workers=len(BENCHMARKS)+1) as pool:
        monthly = pool.submit(collect_monthly, previous, now)
        rows = list(pool.map(lambda key: collect_daily(key, previous.get(key, {}), now, quotes), DAILY))
        rows.extend(pool.map(lambda key: collect(key, previous.get(key, {}), now), BENCHMARKS))
        rows.extend(monthly.result())
    write_json(OUTPUT, {"version": 1, "series": rows})
    print(" | ".join(f"{row['id']}: {row['status']} ({len(row['observations'])} observations)" for row in rows))


if __name__ == "__main__":
    main()
