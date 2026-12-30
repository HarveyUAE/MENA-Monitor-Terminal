"""Live prices for the Markets board: one delayed quote per contract, plus the daily close history behind each chart.

Every price comes from the exchange contract as Yahoo Finance republishes it. Yahoo's continuous symbols (BZ=F) can move
to the next delivery month days before the current contract expires, which made Brent read about $2 low, so contracts that
expire inside the month are asked for by name (BZG27.NYM) and the continuous symbol is only the fallback.
"""
import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
from pathlib import Path
from urllib.parse import quote as escape
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from atomic_io import write_json

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "market-quotes.json"
CHART_ERRORS = (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError)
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


def finite(value):
    try:
        return type(value) in (int, float) and math.isfinite(value)
    except OverflowError:
        return False


def positive(value):
    return finite(value) and value > 0


def session(stamp):
    """The trading day of a futures price: the next one opens at 18:00 in New York."""
    return (datetime.fromtimestamp(stamp, ZoneInfo("America/New_York")) + timedelta(hours=6)).date()


def tidy(value):
    return round(value, 2 if value >= 10 else 4)


def contract_symbol(root, suffix, year, month):
    return f"{root}{MONTHS[month - 1]}{year % 100:02d}.{suffix}"


def valid_quote(key, row, now, *, legacy=False):
    """Verify instrument, observation time and price before carrying a quote into another product."""
    if (not isinstance(row, dict) or not positive(row.get("price"))
            or not positive(row.get("at")) or row["at"] > now):
        return False
    symbol = row.get("symbol", LIVE[key][0] if legacy else None)
    month = row.get("contract", "")
    if not isinstance(month, str) or month_of(month) != month:
        return False
    if symbol == LIVE[key][0]:
        return True
    if not month or key not in NAMED:
        return False
    name, year = month.split()
    return symbol == contract_symbol(key, NAMED[key][0], int(year), NAMES.index(name) + 1)


def quote_url(symbol):
    return f"https://finance.yahoo.com/quote/{escape(symbol, safe='')}/"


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


def traded_month(key, quote, today):
    """The delivery month whose own last price is the quoted one, only if unique within 0.2%."""
    suffix, letters = MATCHED[key]
    rows = []
    for index in range(today.year * 12 + today.month - 1, today.year * 12 + today.month + 8):
        if MONTHS[index % 12] not in letters:
            continue
        try:
            symbol = contract_symbol(key, suffix, index // 12, index % 12 + 1)
            payload = fetch_chart(symbol, "range=5d&interval=15m")
            row = parse(payload, key, time.time(), symbol) if payload else None
        except CHART_ERRORS:
            continue
        if row and abs(row["at"] - quote["at"]) <= 6 * 3600:
            rows.append((abs(row["price"] / quote["price"] - 1), f"{NAMES[index % 12]} {index // 12}"))
    matches = [name for gap, name in rows if gap <= 0.002]
    return matches[0] if len(matches) == 1 else ""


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


def chart_result(payload):
    if not isinstance(payload, dict) or not isinstance(payload.get("chart"), dict) or payload["chart"].get("error"):
        raise ValueError("No valid chart")
    return payload["chart"]["result"][0]


def converted(price, factor):
    if not positive(price) or not positive(value := tidy(price * factor)):
        raise ValueError("Invalid price")
    return value


def bars(chart):
    stamps = chart.get("timestamp") or []
    closes = chart["indicators"]["quote"][0].get("close") or []
    if not isinstance(stamps, list) or not isinstance(closes, list) or len(stamps) != len(closes):
        raise ValueError("Misaligned price history")
    previous = 0
    for stamp, close in zip(stamps, closes):
        if not positive(stamp) or stamp <= previous:
            raise ValueError("Invalid bar time")
        previous = stamp
        if close is not None:
            yield stamp, close


def matches_instrument(meta, symbol, currency):
    """Yahoo can spell TRY=X as USDTRY=X. Never accept the reverse pair or infer currency."""
    if meta.get("currency") != currency or not currency:
        return False
    if not symbol.endswith("=X"):
        return meta.get("symbol") == symbol
    if currency not in ("EGP", "TRY", "ILS") or symbol != LIVE[currency][0]:
        return False
    exact = meta.get("symbol") == symbol
    if not exact and meta.get("symbol") != "USD" + symbol:
        return False
    fields = {"shortName": f"USD/{currency}", "instrumentType": "CURRENCY", "exchangeName": "CCY"}
    # Older exact-symbol charts may omit these fields. An alias must supply all three.
    return all((exact and key not in meta) or meta.get(key) == value for key, value in fields.items())


def parse(payload, key, now, symbol=None, contract=""):
    expected, currency, factor = LIVE[key]
    symbol = symbol or expected
    chart = chart_result(payload)
    meta = chart["meta"]
    price, stamp = meta["regularMarketPrice"], meta["regularMarketTime"]
    if ((expected.endswith("=X") and symbol != expected) or not matches_instrument(meta, symbol, currency)
            or not positive(stamp) or stamp > now):
        raise ValueError("Invalid quote")
    change = meta.get("regularMarketChangePercent")
    if not finite(change):
        change = None
    try:
        trend = [converted(v, factor) for t, v in bars(chart) if stamp - 86400 < t <= stamp]
    except CHART_ERRORS:
        trend = []   # A broken sparkline need not hide a valid tick.
    row = dict(price=converted(price, factor), at=stamp, change=change, trend=trend[-96:], symbol=symbol,
               checkedAt=datetime.fromtimestamp(now, timezone.utc).isoformat())
    basis = "named" if contract else "provider"
    contract = contract or month_of(meta.get("shortName"))
    return {**row, "contract": contract, "contractBasis": basis} if contract else row


def collect(key):
    now = time.time()
    today = datetime.fromtimestamp(now, timezone.utc).date()
    found = []
    for symbol, contract in [*candidates(key, today), (LIVE[key][0], "")]:
        try:
            payload = fetch_chart(symbol, "range=5d&interval=15m")
            row = parse(payload, key, time.time(), symbol, contract) if payload else None
        except CHART_ERRORS as error:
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
        chosen.pop("contractBasis", None)
        month = traded_month(key, chosen, today)
        if month:
            chosen.update(contract=month, contractBasis="price-match")
    return chosen


def daily_history(symbol, currency, factor, today, verify_usd=None):
    """Completed daily closes. Today's bar is still moving, so it is left out."""
    payload = fetch_chart(symbol, "range=3y&interval=1d")
    chart = chart_result(payload)
    meta = chart["meta"]
    # Yahoo omits the currency on two NYMEX daily series. Require the exact listing
    # and continuity with independently stored USD history before accepting a null.
    alt_usd = (symbol in ("DCB=F", "JKM=F") and currency == "USD" and factor == 1
               and "currency" in meta and meta["currency"] is None and meta.get("exchangeName") == "NYM"
               and meta.get("instrumentType") == "ALTSYMBOL" and meta.get("isCMEFuture") is True
               and verify_usd is not None)
    if not matches_instrument(meta, symbol, currency) and not (alt_usd and meta.get("symbol") == symbol):
        raise ValueError("Unexpected instrument")
    # A currency bar starts at midnight in London, which is the evening before in UTC during British Summer Time.
    zone = ZoneInfo(chart["meta"].get("exchangeTimezoneName") or "UTC") if symbol.endswith("=X") else timezone.utc
    out = {}
    for stamp, close in bars(chart):
        day = datetime.fromtimestamp(stamp, zone).date()
        if day < today:
            price = converted(close, factor)
            if day.isoformat() in out:
                raise ValueError("Invalid daily close")
            out[day.isoformat()] = price
    if not out:
        raise ValueError("Empty history")
    if alt_usd:
        verify_usd(out)
    return sorted(out.items())


def splice(continuous, current, days=10):
    """Yahoo's continuous history can hold the expired month for its last bars. When the two disagree on
    a recent shared day, the current contract supplies the recent bars."""
    if not current:
        return continuous
    if continuous and current[-1][0] < continuous[-1][0]:
        return continuous
    if len(continuous) < 200:
        return current
    # The newest bar moves to the next contract a day before the bars behind it do, so every recent day has to agree.
    shared = dict(current)
    if continuous[-1][0] not in shared or all(abs(price / shared[day] - 1) <= 0.003
                                              for day, price in continuous[-days:] if day in shared):
        return continuous
    recent = current[-days:]
    recent_days = dict(recent)
    if any(day >= recent[0][0] and day not in recent_days for day, _ in continuous):
        return continuous
    return [row for row in continuous if row[0] < recent[0][0]] + recent


def previous_close(last, quote, now):
    """The close this price is measured from. Yahoo's change says it only while the session runs: afterwards it measures
    the same last trade from that day's own settlement. So the close is worked out in the session and kept with it."""
    change = quote.get("change")
    if session(quote["at"]) == session(now):
        return round(quote["price"] / (1 + change / 100), 6) if finite(change) and change > -100 else None
    same = last and session(last["at"]) == session(quote["at"]) and all(
        last.get(key) == quote.get(key) for key in ("symbol", "contract"))
    return last.get("previousClose") if same else None


def merge_quotes(previous, updates):
    now = time.time()
    result = dict(previous) if isinstance(previous, dict) else {}
    for symbol, quote in updates.items():
        last = result.pop(symbol, None)
        if not valid_quote(symbol, last, now, legacy=True):
            last = None
        if valid_quote(symbol, quote, now, legacy=True) and (not last or quote["at"] >= last["at"]):
            close = previous_close(last, quote, now)
            result[symbol] = {**quote, "previousClose": close} if close else quote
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
