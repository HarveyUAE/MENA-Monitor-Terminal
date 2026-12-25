from datetime import datetime, timezone

import country_week as week
from fetch_feeds import sports_feature, tag_geo

NOW = datetime(2026, 12, 25, 18, tzinfo=timezone.utc)


def row(title, t, tag="Conflict", key="", url=""):
    return dict(title=title, t=t, tag=tag, eventKey=key, url=url or "https://example.test/" + str(abs(hash(title + t))), source="Reuters", label="global", grade="B2")


def test_a_story_stands_once_on_the_dubai_day_it_was_first_reported():
    built = week.build(dict(items=[
        row("Tanker hit by missile off Oman, UKMTO says", "2026-12-23T21:00:00Z", key="a"),   # 24 December in Dubai
        row("Missile hits a tanker off Oman coast", "2026-12-24T22:00:00Z", key="a"),
        row("Oman hosts trade fair", "2026-12-24T09:00:00Z", "Markets"),                      # below level 3
        row("Drone attack on port in Oman", "2026-12-18T09:00:00Z"),                          # before the week
        row("Drone attack on port in Oman", "2026-12-26T09:00:00Z"),                          # after now
    ]), NOW)
    assert built["days"][0] == "2026-12-19" and built["days"][-1] == "2026-12-25"
    assert list(built["countries"]) == ["OM"]
    lanes = built["countries"]["OM"]
    assert list(lanes) == ["Conflict"] and list(lanes["Conflict"]) == ["2026-12-24"]
    assert lanes["Conflict"]["2026-12-24"]["count"] == 1


def test_one_story_in_three_wordings_takes_one_place_and_all_are_counted():
    built = week.build(dict(items=[row(t, "2026-12-22T09:00:00Z") for t in (
        "Kuwait intercepts missile attack as Iran's Guards say targeted US Patriot system",
        "Kuwait Intercepts Missile Attack as Iran’s Guards Say Targeted Patriot System",
        "Kuwait foils terror plot to attack religious gatherings, arrests ISIS suspect")]), NOW)
    day = built["countries"]["KW"]["Conflict"]["2026-12-22"]
    assert day["count"] == 3 and len(day["top"]) == 2


def test_withdrawn_stories_updates_and_matches_are_left_out():
    held = "https://example.test/held"
    built = week.build(dict(items=[
        row("Drone attack on port in Oman", "2026-12-24T09:00:00Z", url=held),
        row("Middle East conflict update for UAE residents: Trump, Iran, tanker attacks", "2026-12-24T09:00:00Z"),
        row("Al Ain beats Sharjah in ADNOC Pro clash", "2026-12-24T09:00:00Z"),
    ]), NOW, frozenset({held}))
    assert built["countries"] == {}
    assert sports_feature("Al Ain beats Sharjah in ADNOC Pro clash")


def test_kataib_hezbollah_is_iraqi():
    for name in ("Kataeb Hizbollah", "Kata’ib Hezbollah", "Kata'ib Hezbollah", "Hezbollah Brigades"):
        assert tag_geo(name + " commander killed in car attack")[0] == ["IQ"], name
    assert tag_geo("Hezbollah rally in Beirut")[0] == ["LB"]
