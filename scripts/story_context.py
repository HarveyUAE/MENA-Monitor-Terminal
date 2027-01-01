#!/usr/bin/env python3
"""One line of context for a story: a figure or threshold this site already holds that the story's own reports do not give.

An AI model used to write a "why it matters" sentence here from the reports alone, so it could only restate the headline
("could heighten shipping risk"). Every line now comes from a data file with a named source, and rules choose the one that fits
the story's theatre, countries and words. No model is asked. A story with no fitting line gets none.

Runs inside the headline job after collection, so a line always carries the newest figure.
"""
import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

FRESH = timedelta(days=10)      # a weekly count older than this says nothing about today's story
SCENARIO_LIFE = timedelta(days=2)   # the scenario page calls an older estimate stale
SHIPS = re.compile(r"\b(?:ships?|vessels?|tankers?|carriers?|crossings?|transits?|mines?|minelaying|strait|shipping|ports?|seafarers?|ukmto)\b", re.I)
OIL = re.compile(r"\b(?:oil|crude|barrels?|brent|opec\+?|refiner\w+|aramco|adnoc|pipelines?|petrol|fuel)\b", re.I)
GAS = re.compile(r"\b(?:lng|qatarenergy|petronet|ras laffan|(?:natural )?gas (?:exports?|suppl\w+|cargo\w*|carriers?|tankers?|shipments?|prices?|fields?|deal)|gas-?(?:producer|exporter)s?)\b", re.I)
MONEY = re.compile(r"\b(?:budget\w*|deficit\w*|borrow\w*|bonds?|sukuk|public spending|austerity|credit rating)\b", re.I)
WAR = re.compile(r"\b(?:strikes?|struck|attacks?|missiles?|blockade|escalat\w+|war|ceasefire|talks|truce)\b", re.I)
COUNTS_SHIPS = re.compile(r"\b\d+ (?:ships?|vessels?|tankers?|attacks?|incidents?)\b", re.I)
# The most specific line first: a port the story names says more than the strait it stands on.
FLOWS = re.compile(r"\b(?:exports?|shipments?|tankers?|pipelines?|refiner\w+|output|supply|supplies|cargo(?:es)?|oil sales|aramco|adnoc|hormuz)\b", re.I)
ELSEWHERE = re.compile(r"\b(?:somali\w*|aden|red sea|mediterranean|black sea)\b", re.I)
ORDER = ("port-", "exposed-lng-", "redsea-", "fujairah-", "hormuz-attacks", "transits-", "hormuz-oil", "scenario-", "exposed-oil-", "budget-", "freight")
REPEATS = 3   # stories that may carry one line


def _load(folder, name):
    try:
        return json.loads((Path(folder) / f"{name}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _said(day):
    return f"{day.day} {day:%B}"


def _count(n):
    return f"{n:,}"


def _mbd(barrels):
    return f"{barrels / 1e6:.1f} million"


def build(folder, now):
    """[{id, text, source, url, fits}]. A missing, stale or odd-shaped file gives no line and stops nothing."""
    out, today = [], now.date()
    fresh = lambda day: day and timedelta(0) <= today - day <= FRESH

    def add(id_, text, source, url, fits):
        out.append({"id": id_, "text": re.sub(r"\s+", " ", text).strip(), "source": source, "url": url, "fits": fits})

    def safely(make):
        try:
            make()
        except (KeyError, TypeError, ValueError, IndexError, AttributeError):
            pass

    port, IMF = _load(folder, "portwatch"), "https://portwatch.imf.org/"
    in_hormuz = lambda s: s["theatre"] == "hormuz" and SHIPS.search(s["text"]) and not ELSEWHERE.search(s["text"])

    def oil_out():
        row, before = port["oilOut"], port["capacityComparison"]
        if fresh(day := _day(row["through"])) and before["through"] == row["through"]:
            add("hormuz-oil", f"Tankers carried an estimated {_mbd(row['current'])} barrels a day out through Hormuz in the week to {_said(day)}, against "
                f"{_mbd(before['rows'][2]['before'])} the week before.", "Hormuz tracker", port["crossings"]["url"],
                lambda s: s["theatre"] in ("hormuz", "iran") and OIL.search(s["text"]))
    safely(oil_out)

    def fujairah():
        row = port["fujairah"]
        if fresh(day := _day(row["through"])):
            add("fujairah-oil", f"Fujairah, the UAE's oil port outside Hormuz, loaded an estimated {_mbd(row['current'])} barrels a day in the week to "
                f"{_said(day)}, against {_mbd(row['prior'])} the week before.", "Hormuz tracker", port["crossings"]["url"],
                lambda s: re.search(r"fujairah|gulf of oman|uae coast|khor fakkan", s["text"], re.I))
    safely(fujairah)

    passages = {"Strait of Hormuz": ("Hormuz", in_hormuz), "Bab el-Mandeb Strait": ("Bab el-Mandeb", r"bab el|red sea|mandeb"), "Suez Canal": ("the Suez Canal", r"suez")}
    for row in port.get("rows") or ():
        def strait(row=row):
            name, fits = passages[row["name"]]
            if fresh(day := _day(port["through"])):
                add("transits-" + row["name"].split()[-1 if "Hormuz" in row["name"] else 0].lower(), f"{_count(row['current'])} ships with their signals on passed {name} in the week to "
                    f"{_said(day)}, against a usual {_count(row['usual'])} in {row['usualYear']}.", "IMF PortWatch", IMF,
                    fits if callable(fits) else lambda s: re.search(fits, s["text"], re.I) and SHIPS.search(s["text"]))
        safely(strait)

    def ports():
        for row in port["ports"]["rows"]:
            if fresh(day := _day(port["ports"]["through"])):
                name = re.sub(r"\s*\(.*", "", row["name"])
                add("port-" + re.sub(r"\W+", "-", name.lower()), f"{name} port took {_count(row['current'])} ship {'call' if row['current'] == 1 else 'calls'} in the week to {_said(day)}, against a usual "
                    f"{_count(row['usual'])} in {port['ports']['year']}.", "IMF PortWatch", IMF, 
                    # "Hamad" and "Dammam" are also a person and a city: the headline has to be about the port.
                    lambda s, name=name: re.search(rf"\b{re.escape(name)}\b" + (r"(?= port)" if name == "Hamad" else ""), s["title"], re.I) and SHIPS.search(s["title"]))
    safely(ports)

    exposure = _load(folder, "hormuz-exposure")
    for row in exposure.get("countries") or ():
        def state(row=row):
            source, fits = exposure["source"], lambda s, id_=row["id"]: id_ in s["countries"]
            name = "The UAE" if row["id"] == "AE" else row["name"]
            bypass = re.sub(r", [^,.]*untested[^.]*", "", row["bypass"])   # what was untested in February has carried oil since
            if row["total"] >= 1:
                add(f"exposed-oil-{row['id']}", f"{name} sent {row['total']:.1f} million barrels a day of oil through Hormuz in {exposure['year']}, before the war. {bypass.replace(' mb/d', ' million barrels a day', 1).replace(' mb/d', ' million')}",
                    source["publisher"], source["url"], lambda s: fits(s) and OIL.search(s["title"]) and FLOWS.search(s["title"]))
            if row.get("lng"):
                add(f"exposed-lng-{row['id']}", re.sub(r"\bits LNG exports cross the strait", f"{name[0].lower() + name[1:] if name.startswith('The') else name}'s LNG exports went through Hormuz before the war", row["lng"]), source["publisher"], source["url"],
                    lambda s: fits(s) and GAS.search(s["text"]))
        safely(state)

    for row in _load(folder, "bab-exposure").get("countries") or ():
        def around(row=row):
            add(f"redsea-{row['id']}", re.sub(r"^Its\b|(?<=^Aqaba is )its\b", f"{row['name']}'s", row["text"]), row["source"][0], row["source"][1],
                lambda s: row["id"] in s["countries"] and re.search(r"red sea|bab el|suez|aqaba|yanbu|jeddah|hodeid\w+|jazan", s["text"], re.I))
        safely(around)

    budget = _load(folder, "fiscal-breakevens")
    names = {"SA": "Saudi Arabia", "AE": "The UAE", "QA": "Qatar", "KW": "Kuwait", "OM": "Oman", "IQ": "Iraq", "IR": "Iran", "BH": "Bahrain", "LY": "Libya", "DZ": "Algeria"}
    for id_, price in (budget.get("estimates") or {}).items():
        def breakeven(id_=id_, price=price):
            add(f"budget-{id_}", f"{names[id_]} needs oil at about ${price:.0f} a barrel to balance its {budget['year']} budget, the IMF estimated in May 2025, before the war.",
                "IMF", budget["sourceUrl"], lambda s: id_ in s["countries"] and MONEY.search(s["title"]))
        safely(breakeven)

    for rate in _load(folder, "shipping").get("rates") or ():
        def freight(rate=rate):
            if rate["id"] == "genoa" and rate["status"] == "ok" and fresh(day := _day(rate["asOf"])):
                add("freight", f"A 40-foot container from Shanghai to Genoa cost ${_count(rate['price'])} on {_said(day)}, against ${_count(rate['basePrice'])} on "
                    f"{_said(_day(rate['baseDate']))}, before the war.", "Drewry", rate["sourceUrl"],
                    lambda s: re.search(r"red sea|bab el|suez|container|freight|maersk|msc|hapag", s["text"], re.I) and SHIPS.search(s["text"]))
        safely(freight)

    # The scenario pages say what would settle each question, and how near it is.
    scenarios = dict((_load(folder, "desk").get("cols") or {}).get("scenarios") or ())
    about = {"iran": lambda s: s["theatre"] in ("iran", "hormuz") and {"US", "IR"} <= set(s["countries"]) and WAR.search(s["title"]),
             "redsea": lambda s: s["theatre"] in ("redsea", "gulf") and {"YE", "SA"} <= set(s["countries"]) and WAR.search(s["title"])}
    for id_, fits in about.items():
        def scenario(id_=id_, fits=fits):
            row = scenarios[id_]
            day = datetime.strptime(row["asOf"], "%d %b %Y").date()
            worst = next(c for c in row["cases"] if c["id"] == "esc")
            if fresh(day) and today - day <= SCENARIO_LIFE:
                tests = re.sub(r"\s*\([^)]*\)", "", worst["threshold"]).rstrip(".").split(", OR ")
                test = tests[0][0].lower() + tests[0][1:] if tests[0].startswith(("Several ", "A ")) else tests[0]
                add(f"scenario-{id_}", f"This site puts \u201c{worst['name']}\u201d at {worst['prob']}% ({_said(day)}). {'One thing that' if len(tests) > 1 else 'What'} would count: {test}.",
                    "Scenarios", f"#scenarios/{id_}", fits)
            for item in row["indicators"]:
                if item["name"].startswith("Tankers struck in Hormuz") and re.search(r"\d", item["current"]) and fresh(_day(item.get("asOf"))):
                    add("hormuz-attacks", item["current"], "UKMTO", item["source"], lambda s: in_hormuz(s) and not COUNTS_SHIPS.search(s["title"]))
        safely(scenario)
    return out


def for_story(context, event):
    """The lines that fit one story, the most specific first."""
    summary = event.get("summary")
    title = str(event.get("title") or "")
    story = {"theatre": event.get("theatre") or "", "countries": event.get("countries") or (), "title": title,
             "text": f"{title} {summary.get('text') or '' if isinstance(summary, dict) else ''}"}
    fitting = [row for row in context if row["fits"](story)]
    return sorted(fitting, key=lambda row: next(i for i, start in enumerate(ORDER) if row["id"].startswith(start)))


def attach(feed, context):
    """Give each ranked story its line. Stories share one only when nothing else fits, and then no more than REPEATS of them."""
    drop_ai_lines(feed)
    if feed.get("curatedOnly") or (feed.get("coverage") or {}).get("servedStale"):
        return 0
    used, given = Counter(), 0
    for event in feed.get("events") or ():
        evidence = event.get("evidence") or {}
        if evidence.get("status") == "disputed" or evidence.get("withheld"):
            continue
        lines = for_story(context, event)
        line = next((row for row in lines if not used[row["id"]]), None) or next((row for row in lines if used[row["id"]] < REPEATS), None)
        if not line:
            continue
        used[line["id"]] += 1
        event["note"] = {"kind": "context", **{key: line[key] for key in ("id", "text", "source", "url")}}
        given += 1
    return given


def drop_ai_lines(feed):
    """Take down the sentences a model wrote before, on the stories and on their reports. An editor's own line stays."""
    for event in feed.get("events") or ():
        event.pop("note", None)
    for row in [*(feed.get("events") or ()), *(feed.get("items") or ())]:
        if row.get("whyBy") == "ai" or (row.get("auto") and not row.get("whyBy")):
            row.pop("why", None)
            row.pop("whyBy", None)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--feed", default=str(Path(__file__).resolve().parents[1] / "data" / "feed.json"))
    path = Path(parser.parse_args(argv).feed)
    try:
        feed = json.loads(path.read_text(encoding="utf-8"))
        feed["events"]
    except (OSError, ValueError, KeyError, TypeError):
        print("::warning::feed.json unreadable; story context skipped")
        return 0
    from atomic_io import write_json
    given = attach(feed, build(path.parent, datetime.now(timezone.utc)))
    write_json(str(path), feed, separators=(",", ":"), newline=False)
    try:
        import news_index
        news_index.refresh(feed, path.with_name("news.json"))
    except Exception as error:  # the page falls back to feed.json
        print(f"News index unavailable: {type(error).__name__}", file=sys.stderr)
    print(f"story context: {given} of {len(feed['events'])} ranked stories")
    return 0


if __name__ == "__main__":
    sys.exit(main())
