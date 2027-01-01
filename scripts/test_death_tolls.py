"""The headline follows the newest supported toll, and a story names who counts otherwise: scripts/death_tolls.py."""
from datetime import datetime, timedelta, timezone

import death_tolls
import fetch_feeds as f

START = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
MARKET = "Saudi Arabia accused of deadly strike on Yemen market as 11 killed, 21 wounded"


STRIKE = "Strike on Yemen market kills {}"


def b3(hour, outlet, title):
    return hour, outlet, title, "B3", "regional"


def story(*reports):
    """One story from (hours after the first, outlet, title, grade, label)."""
    rows = [dict(title=title, t=f.iso(START + timedelta(hours=hour)), source=source, grade=grade, label=label, url=f"https://example.org/{i}",
                 theatre="redsea", tag="Conflict", summary="", countries=["YE"], entities=[], severity=4, eventKey="one",
                 _ts=START + timedelta(hours=hour)) for i, (hour, source, title, grade, label) in enumerate(reports)]
    event, = f.build_events([{"members": rows, "identity": None}], START + timedelta(hours=24))
    return event, rows


def test_the_headline_takes_a_later_toll_told_in_other_words():
    # 27 Dec 2026: the Taiz market strike kept "11 killed" for a day after the count had reached 18.
    event, rows = story((0, "The Jerusalem Post", MARKET, "B3", "regional"), (1, "Al-Monitor", "Eleven killed in Saudi strike on Yemen market, Houthi-run TV reports", "B3", "regional"),
                        (6, "The National", "Yemeni government says Houthi missile killed 18 people in Taiz market", "B3", "regional"))
    assert event["title"] == rows[2]["title"]
    assert "claimRole" not in rows[0], "the earlier count still stands behind the event"
    assert event["evidence"]["independentCount"] == 3
    assert "tolls" not in event["evidence"], "a count that only earlier reports gave is the past of this one"


def test_a_weaker_outlet_needs_company_to_change_the_toll():
    one = (6, "The New Arab", "Houthis say 18 killed in strike on Yemen market", "C3", "regional")
    assert story((0, "Reuters", MARKET, "B2", "global"), one)[0]["title"] == MARKET
    event, rows = story((0, "Reuters", MARKET, "B2", "global"), one, (7, "Middle East Eye", "Yemen market strike killed 18, Houthis say", "C3", "partisan"))
    assert event["title"] == rows[1]["title"]


def test_a_sudden_leap_needs_two_newsrooms_and_is_shown_as_a_different_count():
    # 21 Dec 2026: one outlet wrote 133 where two had counted 13.
    event, _ = story((0, "The National", "Sudan army drone strike on Nyala camp kills 13", "B3", "regional"), (1, "Radio Dabanga", "Drone strike on Nyala camp kills 13", "B3", "regional"),
                     (9, "Yemen Online", "Sudan army drones kill 133 in strike on Nyala camp", "B3", "regional"))
    assert "13" in event["title"] and "133" not in event["title"]
    assert [(c["deaths"], c["by"]) for c in event["evidence"]["tolls"]] == [(13, ["The National", "Radio Dabanga"]), (133, ["Yemen Online"])]


def test_counts_that_are_not_this_events_toll():
    lead = "Israeli strike kills three in Gaza City"
    for title in ("Gaza death toll passes 75,000, Health Ministry says", "Israeli strikes kill 11 in Gaza over past 24 hours",
                  "Israeli attacks kill five across Gaza", "Israeli strikes kill 8 in Gaza as army reinforces troops in West Bank, and other Mideast news"):
        event, _ = story((0, "Haaretz", lead, "B3", "regional"), (3, "Reuters", title, "B3", "global"), (4, "The National", title, "B3", "regional"))
        assert event["title"] == lead, title
        assert "tolls" not in event["evidence"], title


def test_a_days_strikes_are_not_another_count_of_one_attack():
    # 21 Dec 2026: three dead in a shelled UN warehouse, eight across Gaza that day.
    event, _ = story(b3(0, "Reuters", "Israeli shells hit UN warehouse in Gaza, killing three"), b3(2, "Arab News", "Israeli strikes in Gaza kill 8 Palestinians"),
                     b3(3, "Asharq Al-Awsat", "Israeli strikes in Gaza kill 8 Palestinians"))
    assert "three" in event["title"] and "tolls" not in event["evidence"]


def test_different_counts_are_named_with_their_outlets():
    # 21 Dec 2026: a local station counted 35 dead miners and the agencies more than 30.
    event, _ = story((0, "Radio Dabanga", "Sudan: 35 miners killed in Kassala shaft collapse", "B3", "regional"),
                     (1, "Reuters", "More than 30 gold miners killed in shaft collapse in Kassala, Sudan", "B3", "regional"),
                     (2, "Al Jazeera English", "Shaft collapse kills more than 30 miners in Sudan's Kassala", "B3", "regional"))
    tolls = event["evidence"]["tolls"]
    assert {c["deaths"]: (c["by"], c.get("about")) for c in tolls} == {35: (["Radio Dabanga"], None), 30: (["Reuters", "Al Jazeera English"], "more than")}
    assert tolls[0]["deaths"] == death_tolls.deaths(event["title"])


def test_part_of_the_dead_and_an_outlets_own_update_are_not_other_counts():
    # "Three Iranians killed" and "four killed, including three Iranians" agree, and an outlet stands behind the last number it gave.
    event, _ = story((0, "Haaretz", "Four killed in strike on car in Iraq, including three Iranians", "B3", "regional"),
                     (1, "Middle East Eye", "Three Iranians killed in strike on car in Iraq", "B3", "regional"),
                     (2, "Rudaw", "Strike on car in Iraq kills three Iranians", "B3", "regional"))
    assert "tolls" not in event["evidence"]
    event, _ = story((0, "Haaretz", "Israeli strike kills two in Gaza's Maghazi camp", "B3", "regional"), (1, "Al-Monitor", "Israeli strike kills three in Gaza's Maghazi camp", "B3", "regional"),
                     (2, "Haaretz", "Israeli strike kills three in Gaza's Maghazi camp", "B3", "regional"), (1.5, "Haaretz", "Israeli strike kills two in Maghazi camp, Gaza", "B3", "regional"))
    assert "three" in event["title"] and "tolls" not in event["evidence"]


def test_a_corrected_toll_replaces_the_higher_one():
    event, rows = story(b3(0, "Al Jazeera", STRIKE.format(11)), b3(1, "Reuters", STRIKE.format(30)), b3(2, "Reuters", STRIKE.format(18)),
                        b3(3, "AP News", STRIKE.format(18)), b3(4, "AFP", STRIKE.format(18)))
    assert "18" in event["title"] and "tolls" not in event["evidence"]
    lower = b3(2, "Reuters", STRIKE.format(18))
    assert "30" in story(b3(0, "Reuters", STRIKE.format(30)), lower)[0]["title"], "one smaller number may count another strike"
    assert "18" in story(b3(0, "Reuters", STRIKE.format(30)), lower, b3(3, "AP News", STRIKE.format(18)))[0]["title"]
    assert "18" in story(b3(0, "Reuters", STRIKE.format(30)), b3(2, "Reuters", "Correction: strike on Yemen market killed 18"))[0]["title"]


def test_one_outlets_high_count_gives_way_to_two_later_ones():
    event, _ = story(b3(0, "Al Jazeera", STRIKE.format(11)), b3(1, "Reuters", STRIKE.format(30)), b3(3, "AP News", STRIKE.format(18)), b3(4, "AFP", STRIKE.format(18)))
    assert "18" in event["title"] and "tolls" not in event["evidence"]


def test_late_repeats_of_the_first_count_do_not_take_a_shared_toll_back():
    shared = [b3(1 + i / 4, source, STRIKE.format(18)) for i, source in enumerate(("Reuters", "BBC News", "AFP", "The New York Times"))]
    event, _ = story(b3(0, "Al Jazeera", STRIKE.format(11)), *shared, b3(4, "Sky News", STRIKE.format(11)), b3(5, "The National", STRIKE.format(11)))
    assert "18" in event["title"]


def test_a_lone_leap_is_not_reached_through_a_count_given_after_it():
    event, _ = story(b3(0, "Haaretz", STRIKE.format(3)), b3(1, "Al-Monitor", STRIKE.format(20)), b3(4, "Reuters", STRIKE.format(8)))
    assert "8" in event["title"]


def test_two_newsrooms_with_nearly_the_same_count_carry_a_leap():
    event, _ = story(b3(0, "Haaretz", STRIKE.format(3)), b3(2, "Reuters", STRIKE.format(10)), b3(3, "AFP", STRIKE.format(11)))
    assert "11" in event["title"]


def test_a_days_dead_do_not_become_the_toll_of_one_strike():
    event, _ = story(b3(0, "Reuters", "Israeli airstrike kills four in Gaza City"), b3(2, "AFP", "Israeli fire kills 18 in Gaza"),
                     b3(3, "Al Jazeera", "Israel kills 21 in Gaza"))
    assert "four" in event["title"]


def test_a_leap_needs_only_one_of_its_newsrooms_to_name_the_attack():
    event, _ = story(b3(0, "Reuters", STRIKE.format(4)), b3(2, "AFP", STRIKE.format(18)), b3(3, "BBC News", "Houthi missile kills 18 in Yemen market"))
    assert "18" in event["title"]


def test_one_report_of_a_days_dead_does_not_raise_the_toll_of_one_strike():
    strike = "Israeli airstrike kills 15 in Gaza City"
    event, _ = story(b3(0, "Reuters", strike), b3(1, "AFP", strike), b3(4, "Al Jazeera", "Israel kills 31 in Gaza"))
    assert "15" in event["title"]


def test_a_higher_count_backs_a_lower_one():
    event, _ = story(b3(0, "AFP", STRIKE.format(3)), b3(2, "Al Jazeera", STRIKE.format(12)), b3(4, "Reuters", STRIKE.format(30)))
    assert "30" in event["title"]


def test_a_toll_may_grow_step_by_step():
    event, _ = story(*(b3(hour, source, STRIKE.format(n)) for hour, source, n in ((0, "Haaretz", 3), (2, "Al-Monitor", 8), (4, "Reuters", 15), (8, "AFP", 28))))
    assert "28" in event["title"]


def test_only_a_headline_about_the_same_attack_brings_a_new_toll():
    for title in ("Middle East crisis: strike on Yemen market kills 19", "Strike on Yemen market kills 19, Brent jumps, more",
                  "Houthis vow revenge after strike on Yemen market kills 19", "Why strike on Yemen market that killed 19 matters",
                  "Second strike on Yemen market kills 19", "New strike on Yemen market kills 19", "Renewed strike on Yemen market kills 19", "Another 19 killed in strike on Yemen market",
                  "Strike on Yemen market kills 19 more", "Strike on Yemen market leaves 19 dead or injured", "Strike on Yemen market leaves 19 dead, injured", "Strike on Yemen market leaves 19 dead & injured", "Strike on Yemen market: 19 killed/wounded", "Saudi strikes on Yemen kill 19",
                  "Mourners bury 19 killed in strike on Yemen market", "UN calls for inquiry into strike on Yemen market that killed 19"):
        event, rows = story(b3(0, "Al Jazeera", STRIKE.format(11)), b3(3, "Reuters", title))
        assert event["title"] == rows[0]["title"], title


def test_a_second_strike_is_not_another_count_of_the_first():
    event, _ = story(b3(0, "Al Jazeera", STRIKE.format(11)), b3(3, "Reuters", "Second strike on Yemen market kills 4"), b3(4, "AFP", "Second strike on Yemen market kills 4"))
    assert "tolls" not in event["evidence"]


def test_old_counts_do_not_come_back_with_one_late_repeat():
    later = [b3(hour, source, STRIKE.format(18)) for hour, source in ((6, "The National"), (7, "Reuters"))]
    event, _ = story(b3(0, "The Jerusalem Post", STRIKE.format(11)), b3(1, "Al-Monitor", STRIKE.format(11)), *later, b3(9, "Yemen Online", STRIKE.format(11)))
    assert [c["by"] for c in event["evidence"]["tolls"]] == [["The National", "Reuters"], ["Yemen Online"]]
