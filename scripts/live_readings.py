#!/usr/bin/env python3
"""Figures in the desk file that a rule can keep current, so no model or person has to type them.

- The count of attacks on ships near Hormuz, from UKMTO's own numbered notices, and the alert rule that reads it.
- The scenario indicators that name a price the site already holds.
- The market ranges of a scenario, once the price has left the range of the case that is still the most likely.

Run by the headline job after the risk review: python scripts/live_readings.py
"""
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from atomic_io import write_json

DATA = Path(__file__).resolve().parents[1] / "data"
NOTICE = re.compile(r"UKMTO #(\d+) · Attack · (?:Strait of Hormuz|Gulf of Oman)")
UKMTO = "https://www.ukmto.org/recent-incidents"
WINDOW = timedelta(days=30)
UNIT = "attack reports/30 days"
# The id stays as first set: a reader's browser remembers the rule by it. At 20 it was on from the first count (33 on 1 January 2027).
RULE = {"id": "strikes20", "label": "UKMTO attack reports near Hormuz above 40 in 30 days", "metric": "kpi:strikes", "op": ">", "value": 40,
        "meaning": "More than 40 official reports of attacks on ships in 30 days would mean attacks are rising despite escorts; "
                   "expect insurers to tighten cover and transits to fall.",
        "watch": "UKMTO notices, war-risk premiums, weekly transit counts"}
SERIES = ((re.compile(r"^Brent\b"), "brent"), (re.compile(r"^Egyptian pound\b"), "egp"), (re.compile(r"\(JKM\)"), "jkm"))
# The ranges as first set, on 27 November. A price that comes back up to them brings them back.
FIRST = {("iran", "brent"): {"base": [85, 105], "esc": [120, 150], "settle": [70, 85], "now": 90.4},
         ("iran", "egp"): {"base": [56, 61], "esc": [62, 72], "settle": [50, 55], "now": 56},
         ("iran", "jkm"): {"base": [24, 32], "esc": [38, 55], "settle": [14, 20], "now": 28.4},
         ("redsea", "brent"): {"base": [88, 105], "esc": [110, 135], "settle": [80, 92], "now": 90.4},
         ("redsea", "egp"): {"base": [56, 60], "esc": [61, 70], "settle": [52, 57], "now": 56}}
SETTLED = timedelta(days=10)   # how long the price must have been outside the range
CLOSES = 5


def parse(value):
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def day(at):
    return f"{at.day} {at:%b}"


def attack_count(archive, situation, now):
    """Distinct UKMTO attack notices in 30 days, or None when UKMTO has not been read in a day or the archive is shorter."""
    read = parse(((situation.get("sources") or {}).get("ukmto") or {}).get("lastSuccessAt"))
    if not read or now - read > timedelta(days=1):
        return None
    first, dates = {}, []
    for event in archive.get("events") or []:
        at = parse(event.get("publishedAt"))
        if not at or at > now:
            continue
        dates.append(at)
        match = NOTICE.fullmatch(str(event.get("title") or ""))
        if match:   # an updated notice keeps its number and can stand in the archive twice
            first[match[1]] = min(first.get(match[1], at), at)
    if not dates or now - min(dates) < WINDOW - timedelta(days=2):
        return None
    return sum(now - at <= WINDOW for at in first.values())


def set_attacks(snapshot, count, now):
    tile = next((k for k in snapshot.get("kpis") or [] if isinstance(k, dict) and k.get("id") == "strikes"), None)
    if tile is None:
        return
    today = now.date().isoformat()
    past = [p for p in tile.get("spark") or [] if tile.get("unit") == UNIT and p[0] < today][-59:]   # one method on one line
    for key in ("note", "tone"):
        tile.pop(key, None)
    tile.update(label="Attacks on ships near Hormuz", value=str(count), unit=UNIT, source="UKMTO", url=UKMTO, asOf=today, frequency="30-day count",
                delta=f"Reports of attacks in the Strait of Hormuz and the Gulf of Oman, 30 days to {day(now)}. "
                      "A later update can find that a ship was not hit.", spark=[*past, [today, count]])


def closes(commodities, name):
    row = next((s for s in commodities.get("series") or [] if s.get("id") == name), None)
    return [(at, value) for at, value in (row or {}).get("observations") or [] if isinstance(value, (int, float))], row


def set_indicators(scenario, commodities, count, now):
    def put(item, text, status, url, at):
        item.update(current=text, status=status, source=url, asOf=at)

    for item in scenario.get("indicators") or []:
        name = str(item.get("name") or "")
        if name.startswith("Tankers struck in Hormuz") and count is not None:
            # A count of notices is not the count of tankers struck that the threshold means, so the status stays "watch".
            put(item, f"UKMTO published {count} reports of attacks on ships in Hormuz and the Gulf of Oman in the 30 days to {day(now)}. "
                      "Not every ship was a tanker.", "amber", UKMTO, now.date().isoformat())
        for pattern, series in SERIES[:2]:
            if not pattern.search(name):
                continue
            rows, source = closes(commodities, series)
            if not rows or now - parse(rows[-1][0]) > timedelta(days=5):
                continue
            at, price = rows[-1]
            when = day(parse(at))
            high = re.search(r">\$?(\d+(?:\.\d+)?)", item.get("threshold") or "")
            low = re.search(r"<\$?(\d+(?:\.\d+)?)", item.get("threshold") or "")
            status = "red" if high and price > float(high[1]) else "green" if not low or price < float(low[1]) else "amber"
            text = f"Futures closed at ${price:.2f} a barrel on {when}." if series == "brent" else f"{price:.2f} pounds to the dollar at the close on {when}."
            put(item, text, status, source.get("sourceUrl"), at)


def set_ranges(scenario, commodities, now):
    """Move a row of ranges with the price, keeping each case as far from it, in percent, as when the scenario was set."""
    cases = [c for c in scenario.get("cases") or [] if isinstance(c.get("prob"), (int, float))]
    ranges = scenario.get("ranges") or {}
    if not cases or max(cases, key=lambda c: c["prob"]).get("id") != "base":
        return []   # when another case leads, a price outside the base range is what the scenario foresees
    moved = []
    for row in ranges.get("rows") or []:
        series = next((s for pattern, s in SERIES if pattern.search(str(row.get("asset")))), None)
        ids = [c["id"] for c in cases]
        if not series or not all(isinstance(row.get(i), list) and len(row[i]) == 2 for i in ids) or not isinstance(row.get("now"), (int, float)) or not row["now"]:
            continue
        rows, _ = closes(commodities, series)
        recent = [p for at, p in rows if now - parse(at) <= SETTLED]
        low, high = row["base"]
        if len(recent) < CLOSES or not (all(p < low for p in recent) or all(p > high for p in recent)):
            continue
        at, price = rows[-1]
        # A price that moves toward the escalation case is a warning, not a new normal: the ranges must go on saying so.
        if "esc" in ids and (price > high) == (row["esc"][0] >= high):
            first = FIRST.get((scenario.get("id"), series))
            if first and row.get("rebasedAt") and all(p >= first["base"][0] for p in recent):
                row.update(json.loads(json.dumps(first)), nowNote="as first set")
                row.pop("rebasedAt")
                moved.append(row["asset"])
            continue
        factor = price / row["now"]
        for i in ids:
            # The base range must hold the price it is drawn from, so its ends round outwards.
            a, b = (x * factor for x in row[i])
            row[i] = [int(a), -int(-b // 1)] if i == "base" else [round(a), round(b)]
        row.update(now=price, nowNote=f"close on {day(parse(at))}; ranges moved with it", rebasedAt=now.date().isoformat())
        moved.append(row["asset"])
    dates = {row["asset"]: row["rebasedAt"] for row in ranges.get("rows") or [] if row.get("rebasedAt")}
    if moved and not dates:
        ranges["note"] = "Ranges for the end of the horizon under each case, fixed with the scenario framework."
    if dates:
        ranges["note"] = ("Ranges for the end of the horizon under each case. One moves only when the price has been outside the range of the most "
                          "likely case for 10 days, and not toward escalation, and each case then keeps its distance from the price. Last moved: "
                          + ", ".join(f"{asset} on {day(parse(at))}" for asset, at in dates.items()) + ".")
    return moved


def refresh(doc, archive, situation, commodities, now):
    cols = doc.get("cols") or {}
    snapshot = dict(cols.get("snapshot") or []).get("latest") or {}
    count = attack_count(archive, situation, now)
    if count is not None:
        set_attacks(snapshot, count, now)
        for _, config in cols.get("alerts") or []:
            config["rules"] = [dict(RULE) if r.get("id") == RULE["id"] else r for r in config.get("rules") or []]
    for _, scenario in cols.get("scenarios") or []:
        set_indicators(scenario, commodities, count, now)
        for asset in set_ranges(scenario, commodities, now):
            print(f"::notice::{scenario.get('id')}: market ranges for {asset} moved with the price.")


def main():
    def read(name):
        return json.loads((DATA / name).read_text(encoding="utf-8"))
    doc = read("desk.json")
    before = json.dumps(doc)
    refresh(doc, read("situation-archive.json"), read("situation.json"), read("commodities.json"), datetime.now(timezone.utc))
    if json.dumps(doc) != before:
        write_json(DATA / "desk.json", doc, separators=(",", ":"), newline=False)


if __name__ == "__main__":
    main()
