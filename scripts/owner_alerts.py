#!/usr/bin/env python3
"""Email alerts while the site is closed, by way of one GitHub issue.

The site checks its alert rules only in an open page. This compares the published data with what the last run saw and words one
comment for everything that changed. GitHub emails the comment to the person the issue is assigned to, so no address is stored.

    python scripts/owner_alerts.py PREVIOUS_BODY BODY_OUT COMMENT_OUT

It reports a theatre or country level that rises to 4 or 5, a strait whose status changes, and a shared alert rule that is
crossed. What the last run saw is kept in the issue's own text. The first run only takes note, and so does a day after the scale of
the levels changes and the first run after a rule's value does. See .github/workflows/owner-alerts.yml.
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
WORDS = {4: "high", 5: "active conflict"}
GRAVE = 4                        # a rise that ends below this is on the site and sends nothing
SETTLE = timedelta(days=1)       # a new scale rates every place afresh, and its first day is no news
FRESH = timedelta(days=5)        # an older price or count neither crosses a rule nor clears it; markets close for long weekends
REVIEWED = {"scen": timedelta(days=2), "score": timedelta(days=7)}   # as on the site (THRESHOLDS in index.html)
UNITS = {"strikes": "attack reports/30 days"}   # the same figure once counted something else
BODY = """Alerts for the owner of this site while its pages are closed. Each comment by github-actions is one alert, and GitHub emails it to the person assigned.

It reports a risk level that rises to 4 or 5, a strait whose status changes, an alert rule on the site that is crossed, and once the result of the news filter trial.

Close this issue to stop the alerts and reopen it to start them again. It is public, like the rest of this repository.
"""


GULF_TIME = timezone(timedelta(hours=4))     # the site dates a day of fighting by the Gulf's clock


def parse(value):
    try:
        at = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return at if at.tzinfo else at.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def day(at):
    return f"{at.day} {at:%b}"


def number(value):
    """An exact figure. "26+" and "~27" are bounds or estimates, and cross nothing."""
    try:
        return float(str(value).replace(",", ""))
    except ValueError:
        return None


def plain(text, limit=300):
    """Text from the site's data, unable to mention a person, open a link or format itself in a comment."""
    text = " ".join(re.sub(r"[<>`*_\[\]|\\]", "", str(text or "")).split()).replace("@", "at ").replace("&", "&amp;")
    text = re.sub(r"(?<=[a-z])://|\bwww\.", " ", re.sub(r"#(?=\w)", "no. ", text), flags=re.I)
    text = " ".join(text.split())
    return text if len(text) <= limit else text[:limit].rsplit(" ", 1)[0] + "…"


def reading(metric, snap, desk, prices, now):
    """(value, where it comes from) for a shared rule, or None when it has no current reading."""
    kind, _, key = str(metric).partition(":")
    if metric == "kpi:brent":
        series = next((s for s in prices.get("series") or [] if s.get("id") == "brent"), {})
        at, value = (series.get("observations") or [[None, None]])[-1]
        return (value, f"closed at ${value:.2f} on {day(closed)}") if value and (closed := parse(at)) and now - closed <= FRESH else None
    if kind == "kpi":
        tile = next((k for k in snap.get("kpis") or [] if k.get("id") == key), {})
        value, at = number(tile.get("value")), parse(tile.get("asOf"))
        fits = tile.get("unit") == UNITS.get(key, tile.get("unit"))
        return (value, f"now {value:g}, {tile.get('source')}") if value is not None and fits and at and now - at <= FRESH else None
    if kind in REVIEWED:   # as the site does, an old or unfinished review pauses its rules
        source = desk.get("scenarios", {}).get("iran") if kind == "scen" else desk.get("scorecards", {}).get("latest")
        source = source or {}
        at = parse(source.get("assessedAt") or source.get("asOf")) or written(source.get("asOf"))
        if not at or now - at > REVIEWED[kind]:
            return None
    if kind == "scen":
        odds = {c.get("id"): c.get("prob") for c in source.get("cases") or []}
        whole = all(isinstance(p, (int, float)) for p in odds.values()) and sum(odds.values()) == 100
        return (odds[key], f"now {odds[key]}%") if whole and key in odds else None
    if kind == "score":
        country, _, dimension = key.partition(":")
        row = next((c for c in source.get("countries") or [] if c.get("id") == country), {})
        withdrawn = (((row.get("dimensionEvidence") or {}).get(dimension) or {}).get("status") == "withdrawn"
                     or str((row.get("why") or {}).get(dimension) or "").lower().startswith("source withdrawn pending review"))
        return (row[dimension], f"now {row[dimension]} of 10") if isinstance(row.get(dimension), (int, float)) and not withdrawn else None
    if metric == "theatre:count5":
        found = {k: (snap.get("theatres") or {}).get(k, {}).get("level") for k in THEATRES}
        if not all(found.values()):
            return None
        top = [THEATRES[k] for k, level in found.items() if level == 5]
        return len(top), "now " + ", ".join(re.sub("^The ", "the ", name) for name in top)
    return None


def written(text):
    """A review dated in words: "1 Jan 2027"."""
    try:
        return datetime.strptime(str(text), "%d %b %Y").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def label(rule, desk):
    """The rule by the name the site gives it: an outcome goes by its scenario's own name."""
    case = next((c for c in (desk.get("scenarios", {}).get("iran") or {}).get("cases") or [] if f"scen:{c.get('id')}" == rule.get("metric")), None)
    words = {">=": "at or above", ">": "above", "<=": "at or below", "<": "below"}
    return f"{case.get('name')} {words[rule['op']]} {rule['value']}%" if case else rule.get("label")


OPS = {">": lambda a, b: a > b, ">=": lambda a, b: a >= b, "<": lambda a, b: a < b, "<=": lambda a, b: a <= b}


def tables(doc):
    return {name: dict(rows) for name, rows in (doc.get("cols") or {}).items() if all(isinstance(r, list) and len(r) == 2 for r in rows)}


def compare(seen, doc, prices, now):
    """What the data shows now, and a line for each change since `seen` that deserves an email."""
    desk = tables(doc)
    snap = desk.get("snapshot", {}).get("latest") or {}
    first, method, lines = not seen, snap.get("levelsMethod"), []
    levels, straits, rules = dict(seen.get("levels") or {}), dict(seen.get("straits") or {}), dict(seen.get("rules") or {})
    shared = (desk.get("alerts", {}).get("config") or {}).get("rules") or []
    began, rescaled = parse(snap.get("levelsMethodAt")), not first and seen.get("method") != method
    quiet = first or rescaled or bool(began and now - began < SETTLE)
    if rescaled:   # the count of theatres at 5 starts again with the levels
        levels = {}
        rules = {key: kept for key, kept in rules.items() if not any(r.get("id") == key and str(r.get("metric")).startswith("theatre:") for r in shared)}

    risen = set()
    for group, names in (("states", STATES), ("theatres", THEATRES)):   # countries first: the theatre follows its highest one
        for key, name in names.items():
            row = (snap.get(group) or {}).get(key) or {}
            level, was = row.get("level"), levels.get(key)
            if not isinstance(level, int) or not level:
                continue   # not rated now: the last level stays for the next comparison
            levels[key] = level
            if quiet or level < GRAVE or was is not None and level <= was:
                continue
            risen.add(key)
            if group == "theatres" and any(d in risen and levels[d] == level for d in row.get("drivers") or []):
                continue   # said by its country
            name, page = (name[0], f"#overview/{name[1]}") if group == "states" else (name, f"#theatres/{key}")
            before = f"up from {was}" if was else "not rated before"
            lines.append(f"**{name}: risk level {level} of 5 ({WORDS[level]}), {before}.** {plain(row.get('line'))} [See it on the site]({SITE}{page})")

    for key, name in STRAITS.items():
        row = (snap.get("chokepoints") or {}).get(key) or {}
        status, was = row.get("ladder"), straits.get(key)
        if not status:
            continue
        straits[key] = status
        if was and was != status:
            lines.append(f"**{name}: now {status.lower()}, was {was.lower()}.** {plain(row.get('figure'))} [See it on the site]({SITE}#markets/chokepoints)")

    rules = {r["id"]: rules[r["id"]] for r in shared if r.get("id") in rules}
    for rule in shared:
        found = reading(rule.get("metric"), snap, desk, prices, now) if rule.get("op") in OPS and number(rule.get("value")) is not None else None
        if not found:
            continue
        on, was = OPS[rule["op"]](found[0], number(rule["value"])), rules.get(rule["id"]) or []
        rules[rule["id"]] = [rule["value"], on]
        if on and len(was) == 2 and was[0] == rule["value"] and not was[1] and not (quiet and str(rule["metric"]).startswith("theatre:")):
            lines.append(f"**{plain(label(rule, desk), 120)}: {plain(found[1], 160)}.** {plain(rule.get('meaning'))} [See it on the site]({SITE}#alerts)")
    return {"levels": levels, "method": method, "rules": rules, "straits": straits}, lines


def filter_review(review):
    """The result of the news filter trial (filter_review.py), in two sentences."""
    wanted, agreed = number(review.get("broughtBack")), number(review.get("agreed"))
    if review.get("on") not in (True, False) or wanted is None or agreed is None:
        return ""
    found = f"Two AI readers wanted {wanted:.0f} dropped reports back, and a third agreed on {agreed:.0f}."
    return (f"**News filter: two AI readers now bring back reports that the rules drop.** {found} About {plain(review.get('aDay'), 8)} a day were not on the wire."
            if review["on"] else f"**News filter: the rules stay as they are.** {found} That did not pass the test.")


def campaign_alert(seen, state):
    """(since of the campaign last told, a line when a new one has started)."""
    told = seen.get("escalation")
    since = state.get("since") if state.get("active") is True else None
    if not since or since == told or not parse(since):
        return told, ""
    return since, (f"**A large-scale campaign against Iran is under way, first reported {day(parse(since).astimezone(GULF_TIME))}.** "
                   f"{number(state.get('newsrooms')) or 0:.0f} newsrooms report it. [See it on the site]({SITE})")


def main(previous, body_out, comment_out, data=DATA, now=None):
    before = Path(previous).read_text(encoding="utf8")
    found = MARKER.search(before)
    try:
        seen = json.loads(found[1]) if found else {}
    except ValueError:
        seen = {}
    read = lambda name: json.loads((data / f"{name}.json").read_text(encoding="utf8"))
    doc = read("desk")
    state, lines = compare(seen, doc, read("commodities"), now or datetime.now(timezone.utc))
    if seen and not (tables(doc).get("snapshot", {}).get("latest") or {}).get("theatres"):   # the data could not be read whole: nothing is compared and nothing forgotten
        Path(body_out).write_text(before, encoding="utf8")
        Path(comment_out).write_text("", encoding="utf8")
        return
    try:
        campaign = read("escalation")
    except (OSError, ValueError):
        campaign = {}
    told, line = campaign_alert(seen, campaign if isinstance(campaign, dict) else {})
    if told:
        state["escalation"] = told
    if seen and line:   # the first run only takes note
        lines.insert(0, line)
    try:
        review = read("filter-review")
    except (OSError, ValueError):
        review = {}     # there is none until the trial has ended
    if reviewed := review.get("at") or seen.get("filter"):
        if seen and seen.get("filter") != reviewed and (line := filter_review(review)):
            lines.append(line)
        state["filter"] = reviewed
    Path(body_out).write_text(f"{BODY}\n<!-- seen {json.dumps(state, sort_keys=True)} -->\n", encoding="utf8")
    Path(comment_out).write_text("\n\n".join(lines), encoding="utf8")
    print("\n".join(lines) or "Nothing new to send.")


if __name__ == "__main__":
    main(*sys.argv[1:4])
