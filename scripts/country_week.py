#!/usr/bin/env python3
"""Write data/country-week.json: each country's main stories of the past seven days, by day and kind, from the headline archive.

The live wire keeps 160 events, and on a busy day most are hours old, so a week drawn from it looks quiet when it was not. The
archive holds the whole week but weighs 3 MB, so the page reads this extract, and only when a country profile opens.
"""
import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

from atomic_io import write_json
from fetch_feeds import (LIVE_PAGE_TITLE, ROUNDUP_TITLE, WIRE_COUNTRIES, event_tokens, held_news_urls, news_url_allowed, severity_of,
                         tag_geo, wire_noise)

DATA = Path(__file__).resolve().parents[1] / "data"
LANES = {"Conflict": "Conflict", "Politics": "Politics", "Negotiations": "Politics", "Humanitarian": "Politics",
         "Sanctions": "Economy", "Energy": "Economy", "Markets": "Economy", "Shipping": "Economy"}
UPDATE_PAGE = re.compile(r"\b(?:updates? for|residents['’] update|key developments)\b", re.I)
DAYS, SHOWN, LEVEL = 7, 3, 3   # Dubai days; stories per day and kind; the lowest level that counts as a main story


def dubai_day(stamp):
    return (stamp + timedelta(hours=4)).strftime("%Y-%m-%d")


def told(title, others):
    """Another outlet's wording of a story already shown: half of the shorter headline's words, and at least three, are the same."""
    words = event_tokens(title)
    return any(len(shared := words & event_tokens(o)) >= 3 and 2 * len(shared) >= min(len(words), len(event_tokens(o))) for o in others)


def build(archive, now, holds=frozenset()):
    """A story stands on the day it was first reported, once however many outlets carried it. Its country is one its headline names."""
    stories = {}
    for row in archive.get("items") or []:
        try:
            stamp = datetime.fromisoformat(row["t"].replace("Z", "+00:00"))
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        title, url = str(row.get("title") or ""), str(row.get("url") or "")
        if stamp > now or not url.startswith("https://") or not news_url_allowed(row, holds) or wire_noise(title, row.get("label") or ""):
            continue
        if any(page.search(title) for page in (ROUNDUP_TITLE, LIVE_PAGE_TITLE, UPDATE_PAGE)):   # names several events, none of them its own
            continue
        level = severity_of(title, "", row.get("theatre") or "", row.get("label") or "", row.get("grade") or "")
        story = stories.setdefault(row.get("eventKey") or url, dict(first=stamp, reports=0, level=0))
        story["reports"] += 1
        story["first"] = min(story["first"], stamp)
        if level > story["level"]:
            story.update(level=level, title=title, url=url, tag=row.get("tag") or "")
    days = [dubai_day(now - timedelta(days=n)) for n in reversed(range(DAYS))]
    cells = defaultdict(list)
    for story in stories.values():
        day = dubai_day(story["first"])
        if story["level"] >= LEVEL and day in days:
            for country in WIRE_COUNTRIES.intersection(tag_geo(story["title"])[0]):
                cells[country, LANES.get(story["tag"], "Other"), day].append(story)
    countries = {}
    for (country, lane, day), found in sorted(cells.items(), key=lambda cell: cell[0]):
        found.sort(key=lambda s: (-s["level"], -s["reports"], -s["first"].timestamp()))
        top = []
        for story in found:
            if len(top) < SHOWN and not told(story["title"], [s["title"] for s in top]):
                top.append(story)
        countries.setdefault(country, {}).setdefault(lane, {})[day] = dict(
            count=len(found), top=[dict(level=s["level"], title=s["title"], url=s["url"]) for s in top])
    return dict(updated=now.strftime("%Y-%m-%dT%H:%M:%SZ"), days=days, countries=countries)


def main():
    archive = json.loads((DATA / "wire-archive.json").read_text(encoding="utf-8"))
    built = build(archive, datetime.now(timezone.utc), held_news_urls())
    write_json(DATA / "country-week.json", built, separators=(",", ":"))
    print(f"Past week: {len(built['countries'])} countries")


if __name__ == "__main__":
    main()
