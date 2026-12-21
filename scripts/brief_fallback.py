#!/usr/bin/env python3
"""Publish the Gemini brief as the day's edition when the desk brief has not arrived.

The desk's daily brief is written by a Claude routine at 06:40 Dubai and copied to the site by a sync about an
hour later. When that brief is missing (for example while Claude's usage limit is reached), the day had no
edition in the Brief view and its archive. From 09:00 Dubai this step puts the open-model brief that the
ai-drafts workflow already writes (data/ai-brief.json) into data/desk.json as that day's edition, marked with its
model, so the Brief view and archive keep a daily edition.

It never replaces a desk brief: it only fills a day that has none, and refreshes its own automated edition for
that day when ai-drafts writes a newer draft. When the desk brief for that day arrives
later, the desk sync replaces the briefs collection and the desk's own edition wins. A draft that cites a held
URL, a source-only fallback (no model), or a draft for another day is not used.
"""
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

DATA = Path(__file__).resolve().parents[1] / "data"
DUBAI = timezone(timedelta(hours=4))
FROM_HOUR = 9           # Dubai time; the desk brief and its sync normally land by about 07:40
MAX_AGE = timedelta(hours=18)
NOTE = "AI daily brief: written by an AI model from public reporting. No one reviewed it before it went up. Check the linked sources."
TITLE = "AI daily brief"
OLD_TITLES = (None, "", "Daily brief", "Daily brief (automated draft)")


def parse_time(value):
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def scenario_odds(desk):
    """The probabilities of each scenario set on the desk, one set per theatre."""
    sets = []
    for row in ((desk.get("cols") or {}).get("scenarios") or []) if isinstance(desk, dict) else []:
        if isinstance(row, list) and len(row) > 1 and isinstance(row[1], dict):
            probs = {c.get("prob") for c in row[1].get("cases") or [] if isinstance(c, dict)
                     and isinstance(c.get("prob"), (int, float))}
            if probs:
                sets.append(probs)
    return sets


def wire_theatres():
    """URL -> theatre for the stories on the wire now (feed and news index)."""
    found = {}
    for name in ("feed.json", "news.json"):
        try:
            data = json.loads((DATA / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in data.get("items") or []:
            if isinstance(item, dict) and item.get("url") and item.get("theatre"):
                found.setdefault(item["url"], item["theatre"])
    return found


def stamp_theatres(sources, theatres):
    """Record each source's theatre on the edition when it is published, so the page's reports-by-theatre bar
    reads the same on every load instead of following the wire's later re-tagging."""
    out = []
    for source in sources or []:
        if isinstance(source, dict) and not source.get("th") and theatres.get(source.get("url")):
            source = {**source, "th": theatres[source["url"]]}
        out.append(source)
    return out


def tidy(edition, prob_sets=(), theatres=None):
    """Remove repeated points and sentences, record each source's theatre, and set the label and note of an
    automated edition."""
    from ai_drafts import without_repeats
    out = {**without_repeats(edition, prob_sets), "automatedNote": NOTE}
    if theatres and isinstance(out.get("sources"), list):
        out["sources"] = stamp_theatres(out["sources"], theatres)
    if out.get("title") in OLD_TITLES:
        out["title"] = TITLE
    return out


def fill(desk, ai, now, holds=frozenset(), mentions_held=None, theatres=None):
    """Add today's open-model brief to desk briefs when the desk has none for today. Returns the date added."""
    today = now.astimezone(DUBAI)
    if today.hour < FROM_HOUR:
        return None
    day = today.date().isoformat()
    cols = desk.get("cols") if isinstance(desk, dict) else None
    if not isinstance(cols, dict):
        return None
    briefs = cols.get("briefs") if isinstance(cols.get("briefs"), list) else []
    today_rows = [row for row in briefs if isinstance(row, list) and row and row[0] == day]
    # A desk brief for today always stands. An automated edition published earlier today is replaced by a newer draft.
    if any(not (len(row) > 1 and isinstance(row[1], dict) and row[1].get("automatedNote")) for row in today_rows):
        return None
    earlier = parse_time(today_rows[0][1].get("generatedAt")) if today_rows else None
    # An automated edition published before the repetition check or the new label is tidied in place.
    if today_rows:
        tidied = tidy(today_rows[0][1], scenario_odds(desk), theatres)
        if tidied != today_rows[0][1]:
            today_rows[0][1].clear()
            today_rows[0][1].update(tidied)
            changed = day
        else:
            changed = None
    else:
        changed = None
    brief = ai.get("brief") if isinstance(ai, dict) else None
    made = parse_time(ai.get("generatedAt")) if isinstance(ai, dict) else None
    if (not isinstance(brief, dict) or ai.get("version") != 2 or not ai.get("model") or brief.get("date") != day
            or not brief.get("bottomLine") or not isinstance(brief.get("sections"), list) or not made
            or not timedelta(0) <= now - made <= MAX_AGE):
        return changed
    if earlier and made <= earlier:
        return changed
    if holds and mentions_held and mentions_held(brief, holds):
        return changed
    edition = tidy({**brief, "aiModel": str(ai["model"]), "generatedAt": ai["generatedAt"]}, scenario_odds(desk), theatres)
    cols["briefs"] = [[day, edition]] + [row for row in briefs if row not in today_rows]
    return day


def main():
    from atomic_io import write_json
    from fetch_feeds import held_news_urls, mentions_held
    try:
        desk = json.loads((DATA / "desk.json").read_text(encoding="utf-8"))
        ai = json.loads((DATA / "ai-brief.json").read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        print(f"Brief fallback skipped: {type(error).__name__}")
        return 0
    day = fill(desk, ai, datetime.now(timezone.utc), held_news_urls(), mentions_held, wire_theatres())
    if day:
        write_json(DATA / "desk.json", desk, separators=(",", ":"), newline=False)
        print(f"::notice::No desk brief for {day}; published the open-model brief as that day's edition.")
    else:
        print("Brief fallback: not needed or no usable draft.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
