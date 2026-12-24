from datetime import datetime, timedelta, timezone

import ai_modes as modes
from ai_drafts import iso

START = datetime(2026, 12, 24, 5, tzinfo=timezone.utc)   # 09:00 in Dubai, in the slot that opened at 04:00
KEY = "iraq"
TITLES = ("Drones strike tanker at Basra terminal", "Militia rockets land near Erbil airport", "Car bomb kills judge in Mosul",
          "Kirkuk refinery burns after explosion", "Gunmen storm ministry offices in Baghdad")


def row(n, hours=0, severity=4, grade="B2", title=None):
    return {"title": title or TITLES[n], "url": f"https://example.com/{n}", "publisher": "Reuters", "origin": "Reuters", "grade": grade,
            "label": "wire", "story": f"s{n}", "note": "", "severity": severity, "publishedAt": iso(START + timedelta(hours=hours))}


def step(store, hours, rows, facts=None, level=4, reviewed=0):
    snap = {"levelsAssessedAt": iso(START + timedelta(hours=reviewed)), "theatres": {KEY: {"level": level}}}
    return modes.update(store, {KEY: rows}, facts or {}, snap, START + timedelta(hours=hours))


def planned(store):
    return [(p["at"][11:16], p["theatres"].get(KEY)) for p in store["planned"] if KEY in p["theatres"]]


def test_news_waits_for_the_next_slot_and_quiet_theatres_are_left_out():
    base = step({}, 0, [row(0)])
    assert planned(step(base, 2, [row(0)])) == []                                  # 11:00, a slot opened, nothing new
    waiting = step(base, .5, [row(0), row(1, .4)])
    assert waiting["theatres"][KEY]["mode"] == "news" and planned(waiting) == []
    ran = step(waiting, 1.2, [row(0), row(1, .4)])
    assert planned(ran) == [("06:12", "news")] and planned(step(ran, 1.5, [row(0), row(1, .4)])) == planned(ran)


def test_a_reversal_or_a_burst_does_not_wait_even_at_night():
    base = step({}, 14, [])                                                         # 23:00 in Dubai
    fact = {"facts": [{"theatre": KEY, "status": "corrected", "now": "It was a tug.", "since": iso(START + timedelta(hours=15))}]}
    assert planned(step(base, 16.5, [row(0, 16)], fact)) == [("21:30", "urgent")]
    burst = [row(n, 15 + n / 10) for n in range(4)]
    assert planned(step(base, 16.5, burst)) == [("21:30", "urgent")]
    assert planned(step(base, 16.5, burst[:3])) == []


def test_another_account_of_a_known_story_and_a_weak_report_are_not_news():
    base = step({}, 0, [row(0)])
    again = row(9, .1, title="Tanker struck by drones at Basra terminal, officials say")
    assert step(base, .5, [row(0), again])["theatres"][KEY]["mode"] == "quiet"
    assert step(base, .5, [row(0), row(2, .1, grade="C3")])["theatres"][KEY]["mode"] == "quiet"


def test_a_quiet_theatre_is_still_reviewed_once_a_day():
    store = step({}, 0, [row(0)])
    for hours in range(1, 26):
        store = step(store, hours, [row(0)])
    assert [mode for _, mode in planned(store)] == ["quiet"]


def test_a_level_move_is_missed_only_when_nothing_new_was_seen():
    base = step({}, 0, [row(0)])
    assert step(base, 1.2, [row(0)], level=5, reviewed=1)["actual"][-1]["missed"] == [KEY]
    late = step(base, .5, [row(0), row(1, .4)], level=5, reviewed=.4)["actual"][-1]
    assert late["missed"] == [] and late["later"] == [KEY]
    ran = step(base, 1.2, [row(0), row(1, .4)])
    entry = step(ran, 2, [row(0), row(1, .4)], level=5, reviewed=1.9)["actual"][-1]
    assert (entry["moved"], entry["missed"], entry["later"]) == ([KEY], [], [])
    assert "missed by the rules: none" in modes.summary(ran)
