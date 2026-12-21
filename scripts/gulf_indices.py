#!/usr/bin/env python3
"""Keep the Gulf index closes on the desk current from public data, without the Claude wire refresh.

Runs in the headline job after the desk analysis is picked up (every 15 minutes).

* ``markets/gulf`` index closes: delayed daily closes from Yahoo Finance's public chart endpoint, at most once
  an hour. A close is used only when the symbol and currency answer as expected, the session is newer
  than the published one and the level is within 15% of it, so a wrong symbol can never replace a sourced value.
  Changes since the war and year to date are recomputed against the same baselines the desk used. Anything that
  does not validate stays as published and is listed in the job log.

What this does not touch, because no reliable free feed exists: sovereign ratings and CDS, bond, sukuk and IPO
deals, war-risk premiums, Asia LNG (JKM), the Iranian open-market rial and the scenario-linked event dates.
"""
import json
import math
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA = Path(__file__).resolve().parents[1] / "data"
GULF = timezone(timedelta(hours=4))
INDEX_EVERY = timedelta(minutes=55)
MAX_MOVE = 0.15
# Index id on the desk -> (Yahoo symbols to try, currency, exchange time zone offset from UTC in hours).
INDEXES = {
    "tasi": (("^TASI.SR",), "SAR", 3),
    "dfm": (("DFMGI.AE",), "AED", 4),
    "fadgi": (("FADGI.FGI",), "AED", 4),
    "qe": (("^GNRI.QA",), "QAR", 3),
    "egx30": (("^CASE30",), "EGP", 2),
    "kw_premier": (("^BKP.KW", "BKP.KW"), "KWD", 3),
    "kw_all": (("^BKA.KW", "BKA.KW"), "KWD", 3),
    "msx30": (("^MSX30", "MSX30.OM"), "OMR", 4),
    "bhb": (("^BHSEASI", "BAX.BH"), "BHD", 3),
}


def now_utc():
    return datetime.now(timezone.utc)


def iso(moment):
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def rows(doc, column):
    value = (doc.get("cols") or {}).get(column)
    return value if isinstance(value, list) else []


def row_body(doc, column, key):
    for row in rows(doc, column):
        if isinstance(row, list) and len(row) == 2 and row[0] == key and isinstance(row[1], dict):
            return row[1]
    return None


# ---------- Gulf index closes ----------

def fetch_chart(symbol):
    for host in ("query2", "query1"):
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{symbol}?range=10d&interval=1d"
        try:
            with urlopen(Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=8) as response:
                return json.loads(response.read(800_000))
        except (OSError, ValueError) as error:
            print(f"  {symbol} via {host}: {type(error).__name__}")
    return None


CLOSED_AFTER = 16   # local hour after which a session dated today counts as closed when Yahoo gives no hours


def daily_closes(payload, symbol, currency, offset, now=None):
    """[(local date, close)] for finished sessions, oldest first, or [] if the payload does not validate.

    Yahoo's daily series includes the session still trading, priced intraday. That bar is left out until the
    session has ended (by Yahoo's own trading-period end, or after 16:00 local when it gives none)."""
    now = now or datetime.now(timezone.utc)
    try:
        chart = payload["chart"]["result"][0]
        meta = chart["meta"]
        if meta.get("symbol") != symbol or meta.get("currency") != currency:
            return []
        stamps, closes = chart["timestamp"], chart["indicators"]["quote"][0]["close"]
    except (KeyError, IndexError, TypeError):
        return []
    zone = timezone(timedelta(hours=offset))
    today = now.astimezone(zone).date().isoformat()
    regular = ((meta.get("currentTradingPeriod") or {}).get("regular") or {}) if isinstance(meta, dict) else {}
    end = regular.get("end") if isinstance(regular.get("end"), (int, float)) else None
    session_open = now.timestamp() < end if end else now.astimezone(zone).hour < CLOSED_AFTER
    out = {}
    for stamp, close in zip(stamps, closes):
        if type(close) in (int, float) and math.isfinite(close) and close > 0:
            day = datetime.fromtimestamp(stamp, zone).date().isoformat()
            if day == today and session_open:
                continue
            out[day] = round(close, 2)
    return sorted(out.items())


def baseline(value, pct):
    return value / (1 + pct / 100) if isinstance(pct, (int, float)) and pct > -100 else None


def apply_close(row, day, close, previous_close, symbol, now):
    old, old_day = row.get("value"), row.get("date") or ""
    war = baseline(old, row.get("chgSinceWar"))
    year = baseline(old, row.get("ytd")) if row.get("ytd") is not None else None
    row["value"] = close
    row["date"] = day
    if previous_close:
        row["chg1d"] = round((close / previous_close - 1) * 100, 2)
    if war:
        row["chgSinceWar"] = round((close / war - 1) * 100, 2)
    if year and old_day[:4] == day[:4]:
        row["ytd"] = round((close / year - 1) * 100, 2)
    spark = [p for p in row.get("spark") or () if isinstance(p, list) and len(p) == 2 and p[0] != day]
    row["spark"] = sorted(spark + [[day, close]])[-60:]
    row["autoSource"] = f"Yahoo Finance daily close ({symbol}), delayed; checked {iso(now)}"


def update_indices(desk, now, fetch=fetch_chart):
    markets = row_body(desk, "markets", "gulf")
    if not markets or not isinstance(markets.get("indices"), list):
        return False, []
    last = parse_time(markets.get("autoCheckedAt"))
    if last and now - last < INDEX_EVERY:
        return False, []
    markets["autoCheckedAt"] = iso(now)
    changed, skipped = False, []
    for row in markets["indices"]:
        spec = INDEXES.get(row.get("id"))
        if not spec or not isinstance(row.get("value"), (int, float)):
            continue
        symbols, currency, offset = spec
        result = None
        for symbol in symbols:
            payload = fetch(symbol)
            closes = daily_closes(payload, symbol, currency, offset, now) if payload else []
            if closes:
                result = symbol, closes
                break
        if not result:
            skipped.append(f"{row['id']}: no valid quote")
            continue
        symbol, closes = result
        print(f"  {row['id']} {symbol}: last sessions {closes[-3:]}")
        day, close = closes[-1]
        published = row.get("date") or ""
        # A later session replaces the published one; the same session is corrected if its close changed.
        if day < published or (day == published and close == row.get("value")):
            continue
        if abs(close / row["value"] - 1) > MAX_MOVE:
            skipped.append(f"{row['id']}: {symbol} close {close} is too far from published {row['value']}")
            continue
        previous = closes[-2][1] if len(closes) > 1 else None
        apply_close(row, day, close, previous, symbol, now)
        changed = True
    if changed:
        markets["asOf"] = now.astimezone(GULF).strftime("%-d %b %Y")
    return changed, skipped


def main(argv=None):
    from atomic_io import write_json
    desk_path = DATA / "desk.json"
    try:
        desk = json.loads(desk_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"::warning::Gulf index refresh skipped: {type(error).__name__}")
        return 0
    now = now_utc()
    indices, skipped = update_indices(desk, now)
    for line in skipped:
        print(f"  index kept as published: {line}")
    if indices:
        write_json(desk_path, desk, separators=(",", ":"), newline=False)
    print(f"gulf indices: closes {'updated' if indices else 'unchanged'}, {len(skipped)} indices kept as published")
    return 0


if __name__ == "__main__":
    sys.exit(main())
