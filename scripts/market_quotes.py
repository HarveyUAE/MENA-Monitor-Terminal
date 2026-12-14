"""Publish small, timestamped futures snapshots without mixing them with spot history."""
import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen

OUTPUT = Path(__file__).resolve().parents[1] / "data" / "market-quotes.json"
SYMBOLS = ("BZ", "CL", "GC")


def positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def parse(payload, symbol, now):
    chart = payload["chart"]["result"][0]
    meta = chart["meta"]
    price = meta["regularMarketPrice"]
    stamp = meta["regularMarketTime"]
    if (meta["symbol"] != symbol + "=F" or meta["currency"] != "USD"
            or not positive(price) or not positive(stamp) or stamp > now + 120):
        raise ValueError("Invalid quote")
    change = meta.get("regularMarketChangePercent")
    if type(change) not in (int, float) or not math.isfinite(change):
        change = None
    closes = chart["indicators"]["quote"][0]["close"]
    trend = [round(v, 3) for t, v in zip(chart["timestamp"], closes)
             if positive(v) and stamp - 86400 < t <= stamp]
    return dict(price=price, at=stamp, change=change, trend=trend[-96:])


def collect(symbol):
    for host in ("query2", "query1"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}=F?range=5d&interval=15m"
        try:
            request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(request, timeout=6) as response:
                return parse(json.loads(response.read(500000)), symbol, time.time())
        except (OSError, ValueError, KeyError, TypeError, IndexError) as exc:
            print(symbol, host, type(exc).__name__)
    return None


if __name__ == "__main__":
    quotes = json.loads(OUTPUT.read_text()) if OUTPUT.exists() else {}
    with ThreadPoolExecutor(max_workers=3) as pool:
        for symbol, quote in zip(SYMBOLS, pool.map(collect, SYMBOLS)):
            if quote and quote["at"] >= quotes.get(symbol, {}).get("at", 0):
                quotes[symbol] = quote
            else:
                print(f"::warning::Keeping last known {symbol} observation")
    OUTPUT.write_text(json.dumps(quotes, indent=2) + "\n")
