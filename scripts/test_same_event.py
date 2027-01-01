"""One story, one event: scripts/same_event.py on invented headlines and on editions grouped by AI readers."""
from collections import Counter
from datetime import datetime, timedelta, timezone

import fetch_feeds as f
import fit_same_event as bench
import same_event

NOW = datetime(2026, 12, 19, 8, tzinfo=timezone.utc)


BUSY_DAY = bench.reports(bench.days()[1])


def stories(*titles):
    """The titles sorted into stories, as lists of their numbers, in the middle of a real day's news: how rare a word is depends on it."""
    rows = [dict(title=title, t=f.iso(NOW + timedelta(minutes=20 * i)), source=f"Outlet {i}", grade="B3", label="regional", theatre="levant",
                 url=f"https://example.org/new{i}", tag="Conflict", summary="") for i, title in enumerate(titles)]
    f.cluster_events([*rows, *map(dict, BUSY_DAY)])
    found = {}
    for i, row in enumerate(rows):
        found.setdefault(row["eventKey"], []).append(i)
    return sorted(found.values())


def test_a_report_between_two_events_does_not_chain_them():
    # 1 Jan 2027: the oil story held Iran's answer to Trump, because one headline named both.
    found = stories("Brent crude jumps 7% to $96 as traders fear a Hormuz closure", "Brent crude settles 7% higher on Hormuz closure fears",
                    "Oil jumps as Trump weighs new strikes on Iran", "Iran is 'locked and loaded' for war, foreign minister Araghchi warns Trump",
                    "Araghchi says Iran is 'locked and loaded' for any new war")
    assert [3, 4] in found and any({0, 1} <= set(story) for story in found)


def test_the_same_words_about_two_places_are_two_events():
    # 19 Dec 2026: a Gaza strike and a strike in southern Lebanon shared a card.
    assert stories("Israeli strike kills two in Gaza, hospital says", "Israeli strike kills two in Gaza's Maghazi camp",
                   "Israeli strike kills two in southern Lebanon: state media", "Israeli strike kills two in southern Lebanon") == [[0, 1], [2, 3]]


def test_a_later_toll_stays_with_its_event():
    assert stories("Gunman kills two in attack near mosque in eastern Iran", "Gunman kills four in attack at mosque in Iran: local authorities",
                   "Iran investigates mosque shooting that killed four in the east") == [[0, 1, 2]]


def test_what_may_not_join_one_part_of_a_story_may_not_join_the_whole():
    reports = [same_event.Report({"title": title, "source": str(i)}, f.title_tokens, f.event_tokens(title), i) for i, title in enumerate(
        ("Drone hits Basra oil terminal", "Drone hits oil terminal in Basra", "Basra oil terminal hit by drone"))]
    edition = same_event.Edition(reports)
    assert same_event.groups(edition) == [[0, 1, 2]]
    barred = lambda left, right: {0, 2} <= {*left, *right}
    assert all(not {0, 2} <= set(story) for story in same_event.groups(edition, barred))
    assert same_event.groups(edition, lambda *_: True, together=[[0, 2]]) == [[0, 2], [1]]


def test_a_small_edition_with_odd_reports_still_gets_its_stories():
    # The excerpt says that the drones were stopped, so it lacks the "attack" the headline alone names. Another report has no headline.
    rows = [dict(title="Houthis launched drones toward Riyadh", summary="Saudi air defences intercepted the drones before they reached the city.",
                 t=f.iso(NOW), source=f"Outlet {i}", url=f"https://example.org/{i}", grade="B3", theatre="gulf") for i in range(2)]
    f.cluster_events([*rows, dict(t=f.iso(NOW), url="https://example.org/3", source="Outlet")])
    assert rows[0]["eventKey"] == rows[1]["eventKey"]


def test_labelled_editions():
    """Two days that set no weight. Grouped as before, they held 25 reports of another event, 88 events sat on more than one card and 187
    reports outside their event's main card. A change that raises these numbers groups the news worse."""
    found = sum((bench.agreement(day) for day in bench.days() if day["day"] in {"2026-12-20", "2026-12-30"}), Counter())
    assert found["misplaced"] <= 22 and found["split"] <= 76 and found["outside"] <= 145, dict(found)
