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


def dubai_day(stamp):
    return (stamp + timedelta(hours=4)).strftime("%Y-%m-%d")


def same(a, b):
    """Two wordings of one story: at least three words are the same, and they are four in ten of the shorter headline's."""
    return len(shared := a & b) >= 3 and 5 * len(shared) >= 2 * min(len(a), len(b))


def reports(archive, now, holds):
    for row in archive.get("items") or []:
        try:
            stamp = datetime.fromisoformat(row["t"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        title, url = str(row.get("title") or ""), str(row.get("url") or "")
        if stamp > now or not url.startswith("https://") or not news_url_allowed(row, holds) or wire_noise(title, row.get("label") or ""):
            continue
        if ROUNDUP_TITLE.search(title) or LIVE_PAGE_TITLE.search(title):
            continue
        event = not (NOT_AN_EVENT.search(title) or STATEMENT_ONLY.search(title) or retrospective_feature(title))
        yield dict(at=stamp, title=title, url=url, event=event, words=event_tokens(title), key=row.get("eventKey") or url,
                   source=row.get("reportingOrigin") or row.get("source") or "", row=row,
                   level=severity_of(title, "", row.get("theatre") or "", row.get("label") or "", row.get("grade") or ""))


def stories(found):
    """Reports of one country, oldest first, joined by the collector's own event or by their words, for two days from the first. Later ones begin a new story."""
    out = []
    for report in found:
        home = next((s for s in out if report["at"] - s["first"] < timedelta(days=2) and (
            s["key"] == report["key"] or any(same(report["words"], other["words"]) for other in s["reports"][:6]))), None)
        if not home:
            home = dict(key=report["key"], first=report["at"], reports=[])
            out.append(home)
        home["reports"].append(report)
    for story in out:
        told = [r for r in story["reports"] if r["event"]]
        story["outlets"] = len(independent_sources([dict(r["row"], source=r["source"]) for r in story["reports"]]))
        # The level most outlets support, not the most alarming wording of one of them.
        levels = sorted((r["level"] for r in told), reverse=True)
        story["level"] = levels[min(1, len(levels) - 1)] if levels else 0
        story["lead"] = next((r for r in told if r["level"] == story["level"]), None)
        story["day"] = dubai_day(story["lead"]["at"]) if story["lead"] else ""
    return out


def build(archive, now, holds=frozenset()):
    """A story stands once, on the day of the report whose headline is shown, in each country that headline names."""
    by_country = defaultdict(list)
    for report in sorted(reports(archive, now, holds), key=lambda r: r["at"]):
        for country in WIRE_COUNTRIES.intersection(tag_geo(ANYWHERE.sub(" ", report["title"]))[0]):
            by_country[country].append(report)
    days, countries = [dubai_day(now - timedelta(days=n)) for n in range(DAYS)], {}
    for country, found in sorted(by_country.items()):
        kept = [s for s in stories(found) if s["lead"] and s["outlets"] >= OUTLETS and s["day"] in days]
        main = [s for s in kept if s["level"] >= 4]
        chosen = main if len(main) >= QUIET else [s for s in kept if s["level"] >= 3]
        week, shown = {}, []
        for story in sorted(chosen, key=lambda s: (-s["level"], -s["outlets"], s["first"])):
            day = week.setdefault(story["day"], [])
            lead = story["lead"]
            # Three words in common with one already shown from the same days is most often the same story told again.
            if len(day) < A_DAY and not any(len(lead["words"] & s["words"]) >= 3 and abs(lead["at"] - s["at"]) < timedelta(days=2) for s in shown):
                shown.append(lead)
                day.append(dict(level=story["level"], outlets=story["outlets"], title=lead["title"], url=lead["url"]))
        if any(week.values()):
            countries[country] = {day: rows for day, rows in week.items() if rows}
    return dict(updated=now.strftime("%Y-%m-%dT%H:%M:%SZ"), days=days, countries=countries)


def main():
    archive = json.loads((DATA / "wire-archive.json").read_text(encoding="utf-8"))
    built = build(archive, datetime.now(timezone.utc), held_news_urls())
    write_json(DATA / "country-week.json", built, separators=(",", ":"))
    print(f"Past week: {len(built['countries'])} countries")


if __name__ == "__main__":
    main()
