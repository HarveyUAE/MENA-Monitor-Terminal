#!/usr/bin/env python3
"""Refresh delayed regional closes. A daily return needs two dated, consecutive sessions.
Yahoo and Mubasher are secondary sources. Exchange hours and known closures are
independent guards, not a statement that the exchange has certified a quote.
"""
import json
import math
import re
import sys
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

from safe_http import fetch_bytes, json_bytes

DATA = Path(__file__).resolve().parents[1] / "data"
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
        url = f"https://{host}.finance.yahoo.com/v8/finance/chart/{quote(symbol, safe='')}?range=3mo&interval=1d"
        try:
            return json_bytes(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4, max_bytes=800_000)
        except (OSError, ValueError) as error:
            print(f"  {symbol} via {host}: {type(error).__name__}")
    return None


# Conservative publication floors, exchange local time, including auction/delay allowance.
# Early closes can wait. Never allow a bad upstream period to advance these cutoffs.
# Tadawul trading cycle, DFM/ADX trading hours and EGX normal trading sessions.
# https://www.boursakuwait.com.kw/en/securities/trading/market-holidays/
# https://www.tradinghours.com/markets/xkuw
# Bahrain National Day 16–17 Dec also confirmed by the BHBX 15→20 Dec daily bars.
VENUES = {
    # Mubasher market, exact instrument code, earliest publication time, known closures.
    "tasi": ("TDWL", "TASI", time(15, 35), {"2026-02-22", "2026-09-23"}),
    "dfm": ("DFM", "DFMGI", time(15, 15), {"2026-12-02"}),
    "fadgi": ("ADX", "FADGI", time(15, 15), {"2026-12-02"}),
    "qe": ("DSM", "GNRI", time(13, 45), {"2026-12-18"}),
    "egx30": ("EGX", "EGX30", time(14, 45), set()),
    "kw_premier": ("KSE", "01", time(13, 45), {"2026-02-25", "2026-02-26", "2026-03-01"}),
    "kw_all": ("KSE", "03", time(13, 45), {"2026-02-25", "2026-02-26", "2026-03-01"}),
    "msx30": ("MSM", "MSX30", time(14, 30), set()),
    "bhb": ("BB", "BHBX", time(13, 30), {"2026-12-16", "2026-12-17"}),
}
# Public Mubasher 3m / 1d candles observed 21 Dec 2026 UTC at time=1797465600000.
# This bounded correction survives vendor outages and one-bar Yahoo responses.
# https://www.mubasher.info/markets/TDWL/ TASI volume 203560856
# https://www.mubasher.info/markets/EGX/ EGX30 volume 124358682
# Also verify immediately preceding UAE / Qatar closes via the same dated candle field.
# These reference levels never advance a series or override a live correction.
CORRECTIONS = {
    "tasi": ("2026-12-17", 9831.03), "egx30": ("2026-12-17", 50029.36),
    "dfm": ("2026-12-18", 6863.30), "fadgi": ("2026-12-18", 10160.01),
    "qe": ("2026-12-20", 10475.32),
}


def exchange_zone(key):
    return ZoneInfo("Africa/Cairo") if key == "egx30" else timezone(timedelta(hours=INDEXES[key][2]))


def session(key, day):
    weekend = (5, 6) if key in ("dfm", "fadgi") else (4, 5)
    return day.weekday() not in weekend and day.isoformat() not in VENUES[key][3]


def completed(key, day, now):
    local = now.astimezone(exchange_zone(key))
    return session(key, day) and (day < local.date() or (day == local.date() and local.time() >= VENUES[key][2]))


def prior_session(key, day):
    candidate = date.fromisoformat(day) - timedelta(days=1)
    while not session(key, candidate):
        candidate -= timedelta(days=1)
    return candidate.isoformat()


def valid_price(value):
    try:
        return type(value) in (int, float) and math.isfinite(value) and value > 0
    except OverflowError:
        return False


def daily_closes(payload, symbol, currency, offset, now=None):
    """Only accept finished sessions for the exact requested index and currency."""
    now = now or now_utc()
    key = next((k for k, spec in INDEXES.items() if symbol in spec[0]), None)
    if not key or INDEXES[key][1:] != (currency, offset):
        return []
    zone = exchange_zone(key)
    try:
        if payload["chart"].get("error"):
            return []
        chart = payload["chart"]["result"][0]
        meta = chart["meta"]
        if meta.get("symbol") != symbol or meta.get("currency") != currency:
            return []
        stamps, closes = chart["timestamp"], chart["indicators"]["quote"][0]["close"]
        if not isinstance(stamps, list) or not isinstance(closes, list) or len(stamps) != len(closes):
            return []
        regular = (meta.get("currentTradingPeriod") or {}).get("regular") or {}
        end = regular.get("end")
        end = datetime.fromtimestamp(end, zone) if valid_price(end) else None
        traded = meta.get("regularMarketTime")
        if traded is not None and (not valid_price(traded) or traded > now.timestamp()):
            return []
        traded = datetime.fromtimestamp(traded, zone) if traded is not None else None
        out = {}
        for stamp, close in zip(stamps, closes):
            if not valid_price(stamp) or not valid_price(close) or stamp > now.timestamp():
                continue
            day = datetime.fromtimestamp(stamp, zone).date()
            if not completed(key, day, now) or (end and end.date() == day and now < end):
                continue
            # Daily bars can carry the opening timestamp. regularMarketTime, if supplied,
            # must independently reach the close. Never promote a cached intraday print.
            if traded and (day > traded.date() or (traded.date() == day and
                    traded.time() < (datetime.combine(day, VENUES[key][2]) - timedelta(minutes=20)).time())):
                continue
            if day.isoformat() in out or round(close, 2) <= 0:
                return []
            out[day.isoformat()] = round(close, 2)
        return sorted(out.items())
    except (AttributeError, KeyError, IndexError, TypeError, ValueError, OverflowError, OSError):
        return []


def vendor_url(key):
    # The Kuwait market page charts only the All-Share index. The Premier index has its own page.
    page = "indices/01" if key == "kw_premier" else ""
    return f"https://www.mubasher.info/markets/{VENUES[key][0]}/{page}"


def vendor_closes(key, body, now):
    """Read only the matching daily chart, never the page's live ticker or undated previousClose."""
    if not isinstance(body, str):
        return []
    code = VENUES[key][1]
    decoder = json.JSONDecoder()
    for match in re.finditer(r'\{"code"\s*:\s*"' + re.escape(code) + '"', body):
        try:
            data, _ = decoder.raw_decode(body, match.start())
            if data.get("interval") != "1d" or data.get("period") != "3m":
                continue
            out = {}
            for bar in data["candles"]:
                stamp, close = bar["time"], bar["close"]
                if not valid_price(stamp) or stamp % 86400000 or not valid_price(close):
                    continue
                day = datetime.fromtimestamp(stamp / 1000, timezone.utc).date()
                if completed(key, day, now):
                    if day.isoformat() in out or round(close, 2) <= 0:
                        return []
                    out[day.isoformat()] = round(close, 2)
            return sorted(out.items())[-10:]
        except (KeyError, TypeError, ValueError, OverflowError, OSError):
            continue
    return []


def fetch_vendor(url):
    try:
        return fetch_bytes(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=4, max_bytes=1500000).decode()
    except (OSError, ValueError) as error:
        print(f"  {url}: {type(error).__name__}")
        return ""


# Boursa Kuwait, dated indices bulletin, DisplayTicker and Last checked on 21 Dec 2026.
# https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=20260224
KUWAIT = {"kw_all": ("BKA", 8572.31), "kw_premier": ("BKP", 9155.77)}


def kuwait_url(day):
    return "https://www.boursakuwait.com.kw/data-api/client-services?RT=3533&L=E&TD=" + day.replace("-", "")


def kuwait_closes(key, raw, day, now):
    """The exchange identifies the actual previous session, including unscheduled closures."""
    try:
        data = json.loads(raw)
        row, = [r for r in data if r["DisplayTicker"] == KUWAIT[key][0]]
        prev = datetime.strptime(str(row["PrevTradedDate"]), "%Y%m%d").date()
        current = date.fromisoformat(day)
        if (str(row["TransactionDate"]) != day.replace("-", "") or prev >= current
                or not completed(key, current, now) or not session(key, prev)
                or not valid_price(row["Last"]) or not valid_price(row["PreviousClosed"])):
            return []
        return [(prev.isoformat(), round(row["PreviousClosed"], 2)), (day, round(row["Last"], 2))]
    except (ValueError, KeyError, TypeError):
        return []


def reconcile(row, now, yahoo, vendor, symbol, official=()):
    key = row["id"]
    old_day, old = row["date"], row["value"]
    history = {day: item[0] for day, item in unique_history(row.get("spark"), 2).items()}
    stored = unique_history(row.get("verifiedCloses"), 4)
    anchor = row.get("preWarAnchor")
    base_day = prior_session(key, "2026-02-28")
    if not (isinstance(anchor, list) and len(anchor) == 2 and anchor[0] == base_day and valid_price(anchor[1])):
        anchor = [base_day, history[base_day]] if valid_price(history.get(base_day)) else None
    if key in KUWAIT:
        anchor = ["2026-02-24", KUWAIT[key][1]]
        row.update(preWarSource="Boursa Kuwait", preWarUrl=kuwait_url(anchor[0]))
        history[anchor[0]] = anchor[1]
        history.pop("2026-02-26", None)  # Liberation Day. Do not silently redate a price.
    vendor_link = vendor_url(key)
    # Retain exact provider/date associations for previously published observations.
    known = {}
    retrieved = {}
    for prefix, day, price in (("close", old_day, old), ("previous", row.get("previousDate"), row.get("previousClose"))):
        source, url = row.get(prefix+"Source"), row.get(prefix+"Url")
        if "verifiedCloses" in row and (not valid_day(day) or stored.get(day) != (price, source, url)):
            continue
        if valid_day(day) and valid_price(price) and source and url and completed(key, date.fromisoformat(day), now):
            if prefix == "previous" or row.get("closeStatus") == "closed":
                known[day] = (price, source, url)
                retrieved[day] = row.get(prefix+"CheckedAt")
    legacy = re.fullmatch(r"Yahoo Finance daily close \(([^)]+)\), delayed; checked (.+)", row.get("autoSource") or "")
    if legacy and legacy[1] in INDEXES[key][0] and "closeStatus" not in row:
        checked = parse_time(legacy[2])
        if checked and checked <= now and completed(key, date.fromisoformat(old_day), checked):
            known[old_day] = (old, "Yahoo Finance", yahoo_url(legacy[1]))
            retrieved[old_day] = iso(checked)
    # Existing manually reviewed closes name a provider, price date, reading time and level.
    if not row.get("autoSource") and row.get("url") == f"https://english.mubasher.info/markets/{VENUES[key][0]}/":
        evidence = row.get("source", "")
        match = re.search(r"Update (\d+ Dec): Mubasher [^()]*" + re.escape(f"{old:,.2f}") +
                          r" \([^)]*price date " + old_day + r", read (\d\d:\d\d) Gulf time", evidence)
        if match and old_day.startswith("2026-12"):
            checked = datetime.strptime(f"2026 {match[1]} {match[2]} +0400", "%Y %d %b %H:%M %z")
            if checked <= now and completed(key, date.fromisoformat(old_day), checked):
                known[old_day] = (old, "Mubasher", row["url"])
                retrieved[old_day] = iso(checked)
    # Use only actual dated observations. A sparse spark or yesterday's percentage is not evidence.
    if key in CORRECTIONS and now.date() >= date(2026, 12, 21):
        day, price = CORRECTIONS[key]
        if max([old_day, *dict(yahoo), *dict(vendor)]) > day and abs(price/old - 1) <= MAX_MOVE:
            known.setdefault(day, (price, "Mubasher", vendor_link))
            retrieved.setdefault(day, "2026-12-21")
    incoming = {}
    for points, source, url in ((vendor, "Mubasher", vendor_link), (yahoo, "Yahoo Finance", yahoo_url(symbol)),
                                (official, "Boursa Kuwait", kuwait_url(official[-1][0]) if official else None)):
        if points and abs(points[-1][1]/old - 1) > MAX_MOVE:
            continue
        for day, value in points:
            if abs(value / old - 1) <= MAX_MOVE:
                incoming[day] = (value, source, url)
    # ADX published the closed FADGI at 10,164.67, up 4.66 from 10,160.01.
    # The public ADX market watch / FTSEIndex and indexChartDay/FADGI last tick
    # 2026-12-21T10:55:15Z supersede the terminal's pre-close 06:34 UTC print.
    adx_checked = "2026-12-21T11:41:55Z"
    if key == "fadgi" and now >= parse_time(adx_checked) and old_day == "2026-12-21":
        for stamp, level in (("2026-12-18", 10160.01), ("2026-12-21", 10164.67)):
            incoming[stamp] = (level, "Abu Dhabi Securities Exchange", "https://www.adx.ae/")
    known.update(incoming)
    retrieved.update({d: adx_checked if q[1] == "Abu Dhabi Securities Exchange" else iso(now)
                      for d, q in incoming.items()})
    day = max([old_day, *incoming])
    current = known.get(day)
    if current:
        price, source, url = current
        if (day != old_day or price != old) and row.get("ytd") is not None:
            row["ytd"] = round(((1 + row["ytd"]/100) * price / old - 1)*100, 2) if day[:4] == old_day[:4] else None
        row.update(value=price, date=day, closeSource=source, closeUrl=url, closeStatus="closed",
                   closeCheckedAt=retrieved.get(day))
        if day in incoming:
            code = {"Yahoo Finance": symbol, "Boursa Kuwait": KUWAIT.get(key, (None,))[0]}.get(source, VENUES[key][1])
            row["autoSource"] = f"{source} daily close ({code}), delayed; checked {row['closeCheckedAt']}"
    else:
        row.update(closeStatus="unverified", closeSource=None, closeUrl=None, closeCheckedAt=None)
    previous_day = prior_session(key, day)
    if official and current and current[1] == "Boursa Kuwait" and day == official[-1][0]:
        previous_day = official[0][0]
    elif current and current[1] == "Boursa Kuwait" and row.get("previousDate") and old_day == day:
        previous_day = row["previousDate"]
    previous = known.get(previous_day) if current else None
    row.update(previousDate=previous_day if previous else None,
               previousClose=previous[0] if previous else None,
               previousSource=previous[1] if previous else None, previousUrl=previous[2] if previous else None,
               chg1d=round((row["value"]/previous[0]-1)*100, 2) if previous else None,
               preWarAnchor=anchor,
               chgSinceWar=round((row["value"]/anchor[1]-1)*100, 2) if anchor and current else None)
    row["previousCheckedAt"] = retrieved.get(previous_day) if previous else None
    # Preserve provider-verified closes independently of the editorial sparkline.
    # Keep enough history for a year-over-year comparison as observations accumulate.
    lower = (date.fromisoformat(day) - timedelta(days=400)).isoformat()
    verified = {
        stamp: (value, provider, href)
        for stamp, (value, provider, href) in stored.items()
        if lower <= stamp <= day and provider and href
    }
    verified.update({stamp: item for stamp, item in known.items() if lower <= stamp <= day})
    row["verifiedCloses"] = [[stamp, *verified[stamp]] for stamp in sorted(verified)]
    if old_day != day and old_day not in known:
        history.pop(old_day, None)  # never promote a premature legacy quote into history
    history.update({d: item[0] for d, item in known.items() if d <= day})
    row["spark"] = [[d, history[d]] for d in sorted(history)[-60:]]


def yahoo_url(symbol):
    return "https://finance.yahoo.com/quote/" + quote(symbol, safe="") + "/history/"


def valid_day(value):
    try:
        return isinstance(value, str) and date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def unique_history(rows, width):
    """Keep only well-formed unambiguous dates, even through a provider outage."""
    seen, valid = set(), {}
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, list) or not row or not valid_day(row[0]):
            continue
        stamp = row[0]
        if stamp in seen:
            valid.pop(stamp, None)
        elif len(row) == width and valid_price(row[1]):
            valid[stamp] = tuple(row[1:])
        seen.add(stamp)
    return valid


def source_matches(key, provider, url):
    """Only link to the provider page for this particular instrument."""
    if provider == "Yahoo Finance":
        return any(url == yahoo_url(symbol) for symbol in INDEXES[key][0])
    if provider == "Mubasher":
        return url in (vendor_url(key), vendor_url(key).replace("www.", "english."))
    return key == "fadgi" and provider == "Abu Dhabi Securities Exchange" and url == "https://www.adx.ae/"


def verified_return(row, now):
    """A briefing requires two completed, consecutive sessions with matching evidence."""
    key = row.get("id")
    if (not isinstance(key, str) or key not in INDEXES or row.get("closeStatus") != "closed" or row.get("retained")
            or row.get("status") in ("unavailable", "retained") or not valid_day(row.get("date"))):
        return None
    current = row["date"]
    if not timedelta(0) <= now.date() - date.fromisoformat(current) <= timedelta(days=4):
        return None
    previous = prior_session(key, current)
    if row.get("previousDate") != previous:
        return None
    evidence = unique_history(row.get("verifiedCloses"), 4)
    if not evidence or len(evidence) != len(row["verifiedCloses"]):
        return None
    for stamp, (price, provider, url) in evidence.items():
        if stamp > current or not completed(key, date.fromisoformat(stamp), now) or not source_matches(key, provider, url):
            return None
    if "spark" in row:
        spark = unique_history(row["spark"], 2)
        if not spark or max(spark) != current or spark[current] != (row.get("value"),):
            return None
    for stamp, field, prefix in ((current, "value", "close"), (previous, "previousClose", "previous")):
        if not valid_price(row.get(field)) or evidence.get(stamp) != (
                row[field], row.get(prefix+"Source"), row.get(prefix+"Url")):
            return None
        checked = parse_time(row.get(prefix+"CheckedAt"))
        if not checked or checked > now or not completed(key, date.fromisoformat(stamp), checked):
            return None
    change = (row["value"] / row["previousClose"] - 1) * 100
    if not math.isfinite(change) or abs(change) > MAX_MOVE * 100:
        return None
    change = round(change, 2)
    if "chg1d" in row and (type(row["chg1d"]) not in (int, float) or row["chg1d"] != change):
        return None
    return change


def update_indices(desk, now, fetch=fetch_chart, vendor_fetch=None):
    markets = row_body(desk, "markets", "gulf")
    if not markets or not isinstance(markets.get("indices"), list):
        return False, []
    last = parse_time(markets.get("autoCheckedAt"))
    if last and timedelta(0) <= now - last < INDEX_EVERY and all(isinstance(row, dict) and "closeStatus" in row for row in markets["indices"]):
        return False, []
    markets["autoCheckedAt"] = iso(now)
    changed, skipped, pages = False, [], {}
    for row in markets["indices"]:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            continue
        key = row["id"]
        if key not in INDEXES or not valid_price(row.get("value")) or not valid_day(row.get("date")):
            continue
        symbols, currency, offset = INDEXES[key]
        before = row.copy()
        for symbol in symbols:
            payload = fetch(symbol)
            closes = daily_closes(payload, symbol, currency, offset, now) if payload else []
            if closes:
                break
        url = vendor_url(key)
        if vendor_fetch and url not in pages:
            pages[url] = vendor_fetch(url)
        vendor = vendor_closes(key, pages[url], now) if url in pages else []
        official = []
        if key in KUWAIT and vendor_fetch:
            today = now.astimezone(exchange_zone(key)).date()
            target = today.isoformat() if completed(key, today, now) else prior_session(key, today.isoformat())
            link = kuwait_url(target)
            if link not in pages:
                pages[link] = vendor_fetch(link)
            official = kuwait_closes(key, pages[link], target, now)
        reconcile(row, now, closes, vendor, symbol, official)
        if not closes and not vendor and not official:
            skipped.append(f"{key}: no valid quote")
        elif closes and abs(closes[-1][1] / before["value"] - 1) > MAX_MOVE:
            skipped.append(f"{key}: {symbol} close {closes[-1][1]} is too far from published {before['value']}")
        if row != before:
            changed = True
            print(f"  {key}: {row['date']} {row['value']} {row['closeStatus']}, previous {row['previousDate']} {row['previousClose']}")
    if changed:
        latest = max((r["date"] for r in markets["indices"] if isinstance(r, dict) and r.get("closeStatus") == "closed" and valid_day(r.get("date"))), default=None)
        if latest:
            markets["asOf"] = date.fromisoformat(latest).strftime("%-d %b %Y")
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
    indices, skipped = update_indices(desk, now, vendor_fetch=fetch_vendor)
    for line in skipped:
        print(f"  index kept as published: {line}")
    if indices:
        write_json(desk_path, desk, separators=(",", ":"), newline=False)
    print(f"gulf indices: closes {'updated' if indices else 'unchanged'}, {len(skipped)} indices kept as published")
    return 0


if __name__ == "__main__":
    sys.exit(main())
