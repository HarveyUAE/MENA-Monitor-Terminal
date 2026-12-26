#!/usr/bin/env python3
"""Write data/country-week.json: what happened in each country over the past seven days, one or two stories a day, from the headline archive.

The live wire keeps 160 events, and on a busy day most are hours old, so a week drawn from it looks quiet when it was not. The
archive holds the whole week but weighs 3 MB, so the page reads this extract, and only when a country profile opens.
"""
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from atomic_io import write_json
from digest_quality import independent_sources, retrospective_feature
from fetch_feeds import (LIVE_PAGE_TITLE, ROUNDUP_TITLE, STATEMENT_ONLY, WIRE_COUNTRIES, event_tokens, held_news_urls, news_url_allowed,
                         severity_of, tag_geo, wire_noise)

DATA = Path(__file__).resolve().parents[1] / "data"
DAYS, A_DAY, OUTLETS = 7, 2, 2   # Dubai days; stories shown a day; the fewest outlets that must have carried one
QUIET = 4                        # a country with fewer stories of level 4 or 5 than this in the week also shows level 3
NAME = r"[\w'’.-]+(?: [\w'’.-]+){0,4}"
SAID = r"(?:says?|said|tells?|told|vows?|warns?|urges?|slams?|condemns?|calls?|rebukes?|blames?|appeals?|proposes?|denies|discusses|thanks?|hails?|seeks?|considers?)"
# Not something that happened that day: words, running totals, looks back or ahead, and pages that name several events.
NOT_AN_EVENT = re.compile(
    rf"^\W*(?:{NAME} {SAID}\b|[^:]{{2,40}}: |Middle East (?:conflict|crisis|war|latest)\b)|\b(?:analysis|analyst|opinion|explained|what we know|how|why)\b|"
    r"\b(?:death )?toll (?:in \w+ )?(?:rises|reaches|passes|climbs|tops|hits|nears)\b|\bin (?:\d+|two|three|six|nine|ten) (?:months|years|weeks)\b|"
    r"\b(?:a|this|last) year\b|\byears? (?:after|on)\b|\bsince\b|\b(?:fears?|could|may|might|would|likely)\b|"
    r"\b(?:updates? for|residents['’] update|key developments|latest)\b|\bnuclear weapons?\b(?!.*\b(?:test|deton))|\?\s*$", re.I)
# These act in many countries, so their name does not say where; and "S.Sudan" is not Sudan.
ANYWHERE = re.compile(r"\b(?:ISIS|ISIL|IS|Daesh|Islamic State|Al[- ]Qaeda)\b|\bUN peacekeepers?\b|\bS\. ?Sudan\w*", re.I)


DEATH = re.compile(r"\b(?:kill\w*|dead|deaths?|dies|died|fatal\w*|massacre\w*)\b", re.I)
MINE = re.compile(r"\bmines?\b", re.I)
DENIAL = re.compile(r"\b(?:den(?:y|ies|ied)|denial|refutes?|no evidence|did not|false)\b", re.I)


def neutral(report):
    return report["row"].get("label") not in ("state", "partisan")


def dubai_day(stamp):
    return (stamp + timedelta(hours=4)).strftime("%Y-%m-%d")


def reports(archive, now, holds):
    for row in archive.get("items") or []:
        try:
            stamp = datetime.fromisoformat(row["t"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        stamp = stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)
        title, url = str(row.get("title") or ""), str(row.get("url") or "")
        if stamp > now or not url.startswith("https://") or not news_url_allowed(row, holds) or wire_noise(title, row.get("label") or ""):
            continue
        if ROUNDUP_TITLE.search(title) or LIVE_PAGE_TITLE.search(title) or DENIAL.search(title):
            continue
        event = not (NOT_AN_EVENT.search(title) or STATEMENT_ONLY.search(title) or retrospective_feature(title))
        level = severity_of(title, "", row.get("theatre") or "", row.get("label") or "", row.get("grade") or "")
        if level < 3:
            continue
        yield dict(at=stamp, title=title, url=url, event=event, words=event_tokens(title), level=level, row=row,
                   source=row.get("reportingOrigin") or row.get("source") or "")


def supports(report, lead):
    """The report tells the same story as this headline, not only one joined to it through others: three words and half of the shorter
    title are the same, within 18 hours. A death that the headline names, the report must name
    too, and a mine is another story than a projectile."""
    shared = len(report["words"] & lead["words"])
    return (shared >= 3 and 2 * shared >= min(len(report["words"]), len(lead["words"])) and abs(report["at"] - lead["at"]) < timedelta(hours=18)
            and bool(MINE.search(report["title"])) == bool(MINE.search(lead["title"]))
            and bool(DEATH.search(report["title"]) or not DEATH.search(lead["title"])))


def weigh(lead, found):
    """The headline with the outlets that support it and the level a second one agrees with, or None. State and partisan outlets
    alone support nothing: two of one side's agencies are still one side's word."""
    backers = [r for r in found if r is lead or supports(r, lead)]
    if not any(neutral(r) for r in backers):
        return None
    outlets = len(independent_sources([dict(r["row"], source=r["source"]) for r in backers]))
    levels = sorted((r["level"] for r in backers), reverse=True)
    return dict(lead, outlets=outlets, level=min(lead["level"], levels[1]), louder=lead["level"] > levels[1]) if outlets >= OUTLETS and len(levels) > 1 else None


HAPPENED = re.compile(r"\b(?:hits?|struck|kill(?:s|ed)|wounds?|wounded|injured|explod\w+|explosions?|intercept(?:s|ed)|downed|shot down|seiz(?:es|ed)|sank|sunk|ablaze|bombed|shelled)\b", re.I)


def one_sided(lead, found):
    """A serious event that only state or partisan outlets carried, at least two of them, or None. The page says so beside it."""
    backers = [r for r in found if r is lead or supports(r, lead)]
    if lead["level"] < 4 or not HAPPENED.search(lead["title"]) or any(neutral(r) for r in backers):
        return None
    outlets = len(independent_sources([dict(r["row"], source=r["source"]) for r in backers]))
    levels = sorted((r["level"] for r in backers), reverse=True)
    return dict(lead, outlets=outlets, louder=False, oneSided=True) if outlets >= OUTLETS and levels[1] >= 4 else None


def build(archive, now, holds=frozenset()):
    """A story stands once, on the Dubai day of the report whose headline is shown, in each country that headline names."""
    by_country = defaultdict(list)
    for report in reports(archive, now, holds):
        for country in WIRE_COUNTRIES.intersection(tag_geo(ANYWHERE.sub(" ", report["title"]))[0]):
            by_country[country].append(report)
    days, countries = [dubai_day(now - timedelta(days=n)) for n in range(DAYS)], {}
    for country, found in sorted(by_country.items()):
        # A state or partisan outlet can support a headline but not supply it: its wording carries its side's case.
        kept = [story for r in found if r["event"] and neutral(r) and dubai_day(r["at"]) in days and (story := weigh(r, found))]
        shown = []
        for story in sorted(kept, key=lambda s: (-s["level"], s["louder"], -s["outlets"], s["at"])):
            # Three words in common with one already chosen from the same days is most often the same story told again.
            if not any(len(story["words"] & s["words"]) >= 3 and abs(story["at"] - s["at"]) < timedelta(days=2) for s in shown):
                shown.append(story)
        if sum(s["level"] >= 4 for s in shown) >= QUIET:
            shown = [s for s in shown if s["level"] >= 4]
        # After the others, so one side's account never takes their place: one a day, and not of an event already told.
        sided = [story for r in found if r["event"] and not neutral(r) and dubai_day(r["at"]) in days and (story := one_sided(r, found))]
        for story in sorted(sided, key=lambda s: (-s["level"], -s["outlets"], s["at"])):
            if not any(len(story["words"] & s["words"]) >= 3 and abs(story["at"] - s["at"]) < timedelta(days=2)
                       or s.get("oneSided") and dubai_day(s["at"]) == dubai_day(story["at"]) for s in shown):
                shown.append(story)
        week = {}
        for story in shown:
            day = week.setdefault(dubai_day(story["at"]), [])
            if len(day) < A_DAY:
                day.append({key: story[key] for key in ("level", "outlets", "title", "url", "oneSided") if key in story})
        if week:
            countries[country] = week
    return dict(updated=now.strftime("%Y-%m-%dT%H:%M:%SZ"), days=days, countries=countries)


def main():
    archive = json.loads((DATA / "wire-archive.json").read_text(encoding="utf-8"))
    built = build(archive, datetime.now(timezone.utc), held_news_urls())
    write_json(DATA / "country-week.json", built, separators=(",", ":"))
    print(f"Past week: {len(built['countries'])} countries")


if __name__ == "__main__":
    main()
