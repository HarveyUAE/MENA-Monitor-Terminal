#!/usr/bin/env python3
"""Email alerts while the site is closed, by way of one GitHub issue.

The site checks its alert rules only in an open page. This compares the published data with what the last run saw and words one
comment for everything that changed. GitHub emails the comment to the person the issue is assigned to, so no address is stored.

    python scripts/owner_alerts.py PREVIOUS_BODY BODY_OUT COMMENT_OUT

It reports a theatre or country level that rises to 4 or 5, a strait whose status changes, and a shared alert rule that is
crossed. What the last run saw is kept in the issue's own text. The first run, and the first after the scale of the levels or a
rule's value changes, only takes note. See .github/workflows/owner-alerts.yml.
"""
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "data"
SITE = "https://harveyuae.github.io/MENA-Monitor-Terminal/"
MARKER = re.compile(r"<!-- seen (\{.*\}) -->")
THEATRES = {"gulf": "The Gulf states", "hormuz": "The Strait of Hormuz", "iran": "Iran", "iraq": "Iraq", "redsea": "Yemen and the Red Sea",
            "levant": "Israel and Gaza", "lebanon": "Lebanon and Syria", "sudan": "Sudan", "turkey": "Turkey", "libya": "Libya and the Maghreb",
            "nile": "Egypt and the Horn"}
STATES = {"SA": ("Saudi Arabia", "saudi-arabia"), "AE": ("The UAE", "uae"), "QA": ("Qatar", "qatar"), "KW": ("Kuwait", "kuwait"),
          "BH": ("Bahrain", "bahrain"), "OM": ("Oman", "oman"), "YE": ("Yemen", "yemen")}
STRAITS = {"hormuz": "The Strait of Hormuz", "babelmandeb": "Bab el-Mandeb", "suez": "The Suez Canal"}
GRAVE = 4                        # a rise that ends below this is on the site and sends nothing
FRESH = timedelta(days=5)        # an older price or count neither crosses a rule nor clears it; markets close for long weekends
BODY = """Alerts for the owner of this site while its pages are closed. Each comment here is one alert, and GitHub emails it to the person assigned.

It reports a risk level that rises to 4 or 5, a strait whose status changes, and an alert rule on the site that is crossed.

Close this issue to stop the alerts and reopen it to start them again.
"""


def parse(value):
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def number(value):
    try:
        return float(str(value).replace(",", "").rstrip("+"))
    except ValueError:
        return None


def plain(text, limit=300):
    """Text from the site's data, unable to mention a person, open a link or format itself in a comment."""
    text = " ".join(re.sub(r"[<>`*_\[\]|\\]", "", str(text or "")).split()).replace("@", "at ")
    text = re.sub(r"(?<=[a-z])://|\bwww\.", " ", re.sub(r"#(?=\d)", "no. ", text))
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def reading(metric, snap, desk, prices, now):
    """(value, where it comes from) for a shared rule, or None when it has no current reading."""
    kind, _, key = str(metric).partition(":")
    if metric == "kpi:brent":
        series = next((s for s in prices.get("series") or [] if s.get("id") == "brent"), {})
        at, value = (series.get("observations") or [[None, None]])[-1]
        return (value, f"closed at ${value:.2f} on {at}") if value and (day := parse(at)) and now - day <= FRESH else None
    if kind == "kpi":
        tile = next((k for k in snap.get("kpis") or [] if k.get("id") == key), {})
        value, day = number(tile.get("value")), parse(tile.get("asOf"))
        return (value, f"now {value:g}, {tile.get('source')}") if value is not None and day and now - day <= FRESH else None
    if kind == "scen":
        case = next((c for c in (desk.get("scenarios", {}).get("iran") or {}).get("cases") or [] if c.get("id") == key), {})
        return (case["prob"], f"now {case['prob']}%") if isinstance(case.get("prob"), (int, float)) else None
    if kind == "score":
        country, _, dimension = key.partition(":")
        row = next((c for c in (desk.get("scorecards", {}).get("latest") or {}).get("countries") or [] if c.get("id") == country), {})
        return (row[dimension], f"now {row[dimension]} of 10") if isinstance(row.get(dimension), (int, float)) else None
    if metric == "theatre:count5":
        top = [THEATRES[k] for k, row in (snap.get("theatres") or {}).items() if k in THEATRES and row.get("level") == 5]
        return len(top), "now " + ", ".join(re.sub("^The ", "the ", name) for name in top)
    return None


OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


def compare(seen, doc, prices, now):
    """What the data shows now, and a line for each change since `seen` that deserves an email."""
    desk = {name: dict(rows) for name, rows in (doc.get("cols") or {}).items() if all(isinstance(r, list) and len(r) == 2 for r in rows)}
    snap = desk.get("snapshot", {}).get("latest") or {}
    first, method, lines = not seen, snap.get("levelsMethod"), []
    levels, straits, rules = dict(seen.get("levels") or {}), dict(seen.get("straits") or {}), dict(seen.get("rules") or {})
    if first or seen.get("method") != method:
        levels = {}

    risen = set()
    for group, names in (("states", STATES), ("theatres", THEATRES)):   # countries first: the theatre follows its highest one
        for key, name in names.items():
            row = (snap.get(group) or {}).get(key) or {}
            level, was = row.get("level"), levels.get(key)
            if not isinstance(level, int):
                continue   # not rated now: the last level stays for the next comparison
            levels[key] = level
            if was is None or level <= was or level < GRAVE:
                continue
            risen.add(key)
            if group == "theatres" and any(d in risen and levels[d] == level for d in row.get("drivers") or []):
                continue   # said by its country
            name, page = (name[0], f"#overview/{name[1]}") if group == "states" else (name, f"#theatres/{key}")
            lines.append(f"**{name}: risk level {level}, up from {was}.** {plain(row.get('line'))} [See it on the site]({SITE}{page})")

    for key, name in STRAITS.items():
        row = (snap.get("chokepoints") or {}).get(key) or {}
        status, was = row.get("ladder"), straits.get(key)
        if not status:
            continue
        straits[key] = status
        if was and was != status:
            lines.append(f"**{name}: now {status.lower()}, was {was.lower()}.** {plain(row.get('figure'))} [See it on the site]({SITE}#markets/chokepoints)")

    shared = (desk.get("alerts", {}).get("config") or {}).get("rules") or []
    rules = {r["id"]: rules[r["id"]] for r in shared if r.get("id") in rules}
    for rule in shared:
        found = reading(rule.get("metric"), snap, desk, prices, now) if rule.get("op") in OPS and number(rule.get("value")) is not None else None
        if not found:
            continue
        on, was = OPS[rule["op"]](found[0], number(rule["value"])), rules.get(rule["id"]) or []
        rules[rule["id"]] = [rule["value"], on]
        if on and len(was) == 2 and was[0] == rule["value"] and not was[1]:
            lines.append(f"**{plain(rule.get('label'), 120)}: {plain(found[1], 160)}.** {plain(rule.get('meaning'))} [See it on the site]({SITE}#alerts)")
    return {"levels": levels, "method": method, "rules": rules, "straits": straits}, lines


def main(previous, body_out, comment_out, data=DATA, now=None):
    found = MARKER.search(Path(previous).read_text(encoding="utf8"))
    try:
        seen = json.loads(found[1]) if found else {}
    except ValueError:
        seen = {}
    read = lambda name: json.loads((data / f"{name}.json").read_text(encoding="utf8"))
    state, lines = compare(seen, read("desk"), read("commodities"), now or datetime.now(timezone.utc))
    Path(body_out).write_text(f"{BODY}\n<!-- seen {json.dumps(state, sort_keys=True)} -->\n", encoding="utf8")
    Path(comment_out).write_text("\n\n".join(lines), encoding="utf8")
    print("\n".join(lines) or "Nothing new to send.")


if __name__ == "__main__":
    main(*sys.argv[1:4])
