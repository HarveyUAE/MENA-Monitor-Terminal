"""What counts as a step in a story, and what only repeats it."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fetch_feeds as F
import key_events as K
import news_index as N

ROOT = Path(__file__).resolve().parents[1]


def rows(*titles):
    start = datetime(2026, 12, 20, tzinfo=timezone.utc)
    return [{"title": t, "t": (start + timedelta(hours=i)).isoformat().replace("+00:00", "Z"), "url": f"https://e.test/{i}", "source": f"Paper {i}", "label": "wire"}
            for i, t in enumerate(titles)]


def added(*titles, headline=""):
    return [(i, label) for i, kind, label in K.developments(rows(*titles), headline) if kind != "first"]


def test_diplomacy_and_politics_move_a_story():
    assert added("Oil tanker attacked off Basra", "Tanker attacked near Iraq's Basra port", "Iraq to send delegation to Iran over tanker attack",
                 "Iraqi delegation arrives in Tehran", "Iraq and Iran agree to joint patrols after tanker attack") == [
        (2, "Envoys sent"), (3, "Arrival"), (4, "Agreement")]


def test_a_late_report_of_an_earlier_step_is_not_new():
    assert added("Trump and Eisenkot to discuss Iran", "Eisenkot meets Trump in Florida", "Eisenkot arrives at Mar-a-Lago for meeting with Trump") == [(1, "Talks held")]


def test_a_toll_moves_a_story_only_when_it_rises():
    assert added("Israeli strike kills 3 in Gaza", "Three killed in Israeli strike on Gaza", "Israeli strikes kill five in Gaza", "Israeli strike kills 4 in Gaza") == [(2, "deaths 3 to 5")]
    assert added("Israeli strike kills peacekeepers", "UN probe urged into Israeli fire that killed four peacekeepers") == []
    assert added("Hezbollah chief gives speech", "Hezbollah chief says 10,000 killed by Israel") == []


def test_a_repeat_a_condemnation_and_a_round_up_add_nothing():
    lead = "Drones hit oil tanker off Basra"
    for title in ("Oil tanker hit by drones off Iraq's Basra", "Saudi Arabia condemns drone attack on tanker off Basra", "Middle East latest: tanker hit off Basra, talks held in Doha",
                  "Why the tanker attack off Basra matters", "Iran could close Strait of Hormuz after tanker attack"):
        assert added(lead, title) == [], title


def test_what_did_not_happen_is_no_step():
    assert added("Eisenkot arrives for Trump meeting", "Trump didn't press for withdrawal from Syria, Eisenkot says") == []
    assert added("Trump and Eisenkot to discuss Iran", "Eisenkot to meet Trump in Florida") == []
    assert all(label != "Another attack" for _, label in added("Trump meets Eisenkot", "Trump has 'no immediate plan' for new strikes on Iran"))


def test_a_report_from_elsewhere_is_no_step_in_the_story():
    talks = "Trump, Israel's Eisenkot to meet for first time, with Iran and Gaza on agenda"
    assert added(talks, "Israeli Strikes Kill Six in Gaza Ahead of Eisenkot-Trump Talks", headline=talks) == []
    lebanon = "Israeli strike kills two in southern Lebanon"
    found = K.developments(rows("Israeli strike in central Gaza kills three", lebanon, "Israeli strike kills two in south Lebanon"), lebanon)
    assert found == [(1, "first", "First report")], "the story starts with its own first report"


def test_the_benchmark():
    hit = missed = wrong = 0
    for story in json.loads((ROOT / "tests/fixtures/key-events-benchmark.json").read_text())["stories"]:
        steps = {i for i, kind, _ in K.developments(story["reports"], story["headline"]) if kind != "first"}
        for i, row in enumerate(story["reports"]):
            hit += row.get("step") == "yes" and i in steps
            missed += row.get("step") == "yes" and i not in steps
            wrong += row.get("step") == "no" and i in steps
    assert hit / (hit + missed) >= .88 and hit / (hit + wrong) >= .92, (hit, missed, wrong)


def test_the_timeline_names_each_step():
    members = rows("Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra, sources say", "Iran denies role in Basra tanker attack")
    marks = N.milestones(members, members[0]["title"])
    assert [marks[m["url"]] for m in members] == [("first", ""), ("confirmation", ""), ("development", "Denial")]


def test_a_story_that_is_only_repeated_sinks():
    now = datetime(2026, 12, 21, tzinfo=timezone.utc)
    def story(titles, hours, theatre, key):
        return {"members": [{"title": t, "t": (now - timedelta(hours=h)).isoformat().replace("+00:00", "Z"), "_ts": now - timedelta(hours=h), "url": f"https://{key}.test/{h}",
                             "source": f"{key} {h}", "label": "wire", "grade": "A1", "severity": 4, "theatre": theatre, "tag": "Security", "eventKey": key, "countries": ["IQ"]}
                            for t, h in zip(titles, hours)], "identity": None}
    repeated = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra", "Oil tanker attacked near Basra"], [20, 10, 1], "gulf", "a")
    moving = story(["Oil tanker attacked off Basra", "Tanker attacked off Iraq's Basra", "Iran denies role in Basra tanker attack"], [20, 10, 1], "gulf", "b")
    a, b = (F.build_events([c], now)[0] for c in (repeated, moving))
    assert a["newFactAt"] < b["newFactAt"] and a["score"] < b["score"]
