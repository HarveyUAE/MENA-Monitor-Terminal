"""Live prices for the Markets board: one delayed quote per contract, plus the daily settlement history behind each chart.

Every price comes from the exchange contract as Yahoo Finance republishes it. Yahoo's continuous symbols (BZ=F) can move
to the next delivery month days before the current contract expires, which made Brent read about $2 low, so contracts that
expire inside the month are asked for by name (BZG27.NYM) and the continuous symbol is only the fallback.
"""
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote as escape
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from atomic_io import write_json

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "market-quotes.json"
MONTHS = "FGHJKMNQUVXZ"
NAMES = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
BUSHEL_WHEAT, BUSHEL_MAIZE, POUND = 36.7437, 39.3683, 2204.62  # bushels or pounds in a metric ton

# id: (Yahoo symbol, currency Yahoo must report, factor to the published unit)
LIVE = {
    "BZ": ("BZ=F", "USD", 1), "CL": ("CL=F", "USD", 1), "GC": ("GC=F", "USD", 1), "NG": ("NG=F", "USD", 1),
    "TTF": ("TTF=F", "EUR", 1), "KE": ("KE=F", "USX", BUSHEL_WHEAT / 100), "ZC": ("ZC=F", "USX", BUSHEL_MAIZE / 100),
    "ZS": ("ZS=F", "USX", BUSHEL_WHEAT / 100), "KC": ("KC=F", "USX", POUND / 100000), "CC": ("CC=F", "USD", 0.001),
    "SB": ("SB=F", "USX", POUND / 100000), "SI": ("SI=F", "USD", 1), "HG": ("HG=F", "USD", POUND), "ALI": ("ALI=F", "USD", 1),
    "EGP": ("EGP=X", "EGP", 1), "TRY": ("TRY=X", "TRY", 1), "ILS": ("ILS=X", "ILS", 1),
}
# Contracts Yahoo rolls early: (exchange suffix, months from today to the contract that is still trading).
NAMED = {"BZ": ("NYM", 2), "NG": ("NYM", 1)}
# Contracts whose month Yahoo leaves out or gets wrong (it called March cocoa "May 27"): (exchange suffix, delivery months).
# The month is the named contract that trades at the quoted price.
MATCHED = {"HG": ("CMX", "HKNUZ"), "SI": ("CMX", "HKNUZ"), "KC": ("NYB", "HKNUZ"), "CC": ("NYB", "HKNUZ")}


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def tidy(value):
    return round(value, 2 if value >= 10 else 4)


def contract_symbol(root, suffix, year, month):
    return f"{root}{MONTHS[month - 1]}{year % 100:02d}.{suffix}"


def candidates(key, today):
    """The named contracts to ask for: the one still trading, then the next in case it has just expired."""
    if key not in NAMED:
        return []
    suffix, ahead = NAMED[key]
    out = []
    for step in (ahead, ahead + 1):
        index = today.year * 12 + today.month - 1 + step
        out.append((contract_symbol(key, suffix, index // 12, index % 12 + 1), f"{NAMES[index % 12]} {index // 12}"))
    return out


def traded_month(key, quote, today, now):
    """The delivery month whose own last price is the quoted one, or "" when none is within 0.2%."""
    suffix, letters = MATCHED[key]
    rows = []
    for index in range(today.year * 12 + today.month - 1, today.year * 12 + today.month + 8):
        if MONTHS[index % 12] not in letters:
            continue
        try:
            symbol = contract_symbol(key, suffix, index // 12, index % 12 + 1)
            payload = fetch_chart(symbol, "range=5d&interval=15m")
            row = parse(payload, key, now, symbol, "named") if payload else None
        except (ValueError, KeyError, TypeError, IndexError):
            continue
        if row and abs(row["at"] - quote["at"]) <= 6 * 3600:
            rows.append((abs(row["price"] / quote["price"] - 1), f"{NAMES[index % 12]} {index // 12}"))
    gap, name = min(rows, default=(1, ""))
    return name if gap <= 0.002 else ""


def month_of(name):
    """'Aluminum Futures,Mar-2027' and 'Cocoa May 27' both name the delivery month."""
    match = re.search(r"\b(" + "|".join(NAMES) + r")[ -](?:20)?(\d\d)$", str(name or "").strip())
    return f"{match[1]} 20{match[2]}" if match else ""


def fetch_chart(symbol, span):
    for host in ("query2", "query1"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{escape(symbol, safe='')}?{span}"
        try:
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as response:
                return json.loads(response.read(1_500_000))
        except (OSError, ValueError, HTTPException) as error:
            print(symbol, host, type(error).__name__)
    return None


def parse(payload, key, now, symbol=None, contract=""):
    expected, currency, factor = LIVE[key]
    symbol = symbol or expected
    chart = payload["chart"]["result"][0]
    meta = chart["meta"]
    price, stamp = meta["regularMarketPrice"], meta["regularMarketTime"]
    if (meta["symbol"] != symbol or meta["currency"] != currency
            or not positive(price) or not positive(stamp) or stamp > now + 120):
        raise ValueError("Invalid quote")
    change = meta.get("regularMarketChangePercent")
    if type(change) not in (int, float) or not math.isfinite(change):
        change = None
    closes = chart["indicators"]["quote"][0].get("close") or []
    trend = [tidy(v * factor) for t, v in zip(chart.get("timestamp") or [], closes)
             if positive(v) and stamp - 86400 < t <= stamp]
    row = dict(price=tidy(price * factor), at=stamp, change=change, trend=trend[-96:], symbol=symbol,
               checkedAt=datetime.fromtimestamp(now, timezone.utc).isoformat())
    contract = contract or month_of(meta.get("shortName"))
    return {**row, "contract": contract} if contract else row


def collect(key):
    now = time.time()
    today = datetime.fromtimestamp(now, timezone.utc).date()
    found = []
    for symbol, contract in [*candidates(key, today), (LIVE[key][0], "")]:
        try:
            payload = fetch_chart(symbol, "range=5d&interval=15m")
            row = parse(payload, key, now, symbol, contract) if payload else None
        except (ValueError, KeyError, TypeError, IndexError) as error:
            print(symbol, type(error).__name__)
            continue
        if row:
            found.append(row)
    if not found:
        return None
    # An expired contract stops printing. Take the first that is as current as the others, give or take six hours.
    newest = max(row["at"] for row in found)
    chosen = next(row for row in found if row["at"] >= newest - 6 * 3600)
    if key in MATCHED:
        chosen.pop("contract", None)
        month = traded_month(key, chosen, today, now)
        if month:
            chosen["contract"] = month
    return chosen


def daily_history(symbol, currency, factor, today):
    """Completed daily settlements. Today's bar is still moving, so it is left out."""
    payload = fetch_chart(symbol, "range=3y&interval=1d")
    chart = payload["chart"]["result"][0]
    if chart["meta"]["symbol"] != symbol or chart["meta"].get("currency") not in (currency, None):
        raise ValueError("Unexpected instrument")
    # A currency bar starts at midnight in London, which is the evening before in UTC during British Summer Time.
    zone = ZoneInfo(chart["meta"].get("exchangeTimezoneName") or "UTC") if symbol.endswith("=X") else timezone.utc
    out = {}
    for stamp, close in zip(chart.get("timestamp") or [], chart["indicators"]["quote"][0].get("close") or []):
        day = datetime.fromtimestamp(stamp, zone).date()
        if positive(close) and day < today:
            out[day.isoformat()] = tidy(close * factor)
    if not out:
        raise ValueError("Empty history")
    return sorted(out.items())


def splice(continuous, current, days=10):
    """Yahoo's continuous history can hold the expired month for its last bars. When the two disagree on
    the last shared day, the current contract supplies the recent bars."""
    if not current:
        return continuous
    if len(continuous) < 200:
        return current
    last = dict(current).get(continuous[-1][0])
    if last is None or abs(continuous[-1][1] / last - 1) <= 0.003:
        return continuous
    recent = current[-days:]
    return [row for row in continuous if row[0] < recent[0][0]] + recent


def merge_quotes(previous, updates):
    result = dict(previous)
    for symbol, quote in updates.items():
        last = previous.get(symbol)
        if quote and (not last or quote["at"] >= last["at"]):
            result[symbol] = quote
        elif last:
            result[symbol] = {**last, "retained": True}
            print(f"::warning::Keeping last known {symbol} observation")
        else:
            print(f"::warning::No {symbol} observation available")
    return result


if __name__ == "__main__":
    quotes = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        updates = dict(zip(LIVE, pool.map(collect, LIVE)))
    write_json(OUTPUT, merge_quotes(quotes, updates), indent=2)
