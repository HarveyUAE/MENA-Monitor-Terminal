from datetime import datetime, timezone

import country_week as week
from fetch_feeds import sports_feature, tag_geo

NOW = datetime(2026, 12, 25, 18, tzinfo=timezone.utc)


def row(title, t, source="Reuters", key="", label="global"):
    url = f"https://example.test/{source}/{abs(hash(title + t))}"
    return dict(title=title, t=t, tag="Conflict", eventKey=key or url, url=url, source=source, label=label, grade="B2")


def two(first, second, t):
    return [row(first, t), row(second, t, "Arab News")]


def titles(rows, country, holds=frozenset()):
    return {day: [s["title"] for s in shown] for day, shown in week.build(dict(items=rows), NOW, holds)["countries"].get(country, {}).items()}


def test_a_story_stands_once_on_the_dubai_day_of_its_report():
    rows = [row("Tanker hit by missile off Oman coast near Sohar", "2026-12-23T21:00:00Z"),            # 24 December in Dubai
            row("Missile hits a tanker off Oman near Sohar", "2026-12-24T02:00:00Z", "Arab News"),
            *two("Drone attack hits port at Duqm in Oman", "Duqm port in Oman hit by drone attack", "2026-12-18T09:00:00Z"),    # too old
            *two("Drone attack hits port at Duqm in Oman", "Duqm port in Oman hit by drone attack", "2026-12-26T09:00:00Z")]    # ahead of now
    assert titles(rows, "OM") == {"2026-12-24": ["Tanker hit by missile off Oman coast near Sohar"]}
    assert week.build(dict(items=[]), NOW)["days"] == [f"2026-12-{d}" for d in range(25, 18, -1)]


def test_one_outlet_alone_is_not_a_main_story():
    assert titles([row("Drone attack hits port at Duqm in Oman", "2026-12-24T09:00:00Z")], "OM") == {}


def test_words_totals_and_looks_back_are_not_events():
    for title in ("Eisenkot: We will not allow Iran to have nuclear weapon", "Erdogan says new charter must shed coup residue",
                  "Gaza Death Toll Rises to 74,956", "Algeria: Over 3,000 killed in road accidents in 10 months",
                  "Iran in 2026: A Year Haunted by the January Massacre", "At least 200 ships hit in Hormuz since Iran war started",
                  "Middle East conflict update for UAE residents: tanker attacks", "Will Iran attack ships again?"):
        assert week.NOT_AN_EVENT.search(title), title
    for title in ("Tanker hit by unidentified projectile off Oman, crew safe, UKMTO says", "Jordan executes three men for deadly church attack",
                  "Kuwait foils terror plot to attack religious gatherings, arrests ISIS suspect", "1 killed after Hezbollah rally in Beirut, officials say"):
        assert not week.NOT_AN_EVENT.search(title), title


def test_a_group_active_in_many_countries_does_not_set_the_country():
    rows = two("Algeria rescues six Chinese nationals held hostage by ISIS", "Six Chinese hostages held by ISIS freed in Algeria rescue", "2026-12-24T09:00:00Z")
    assert titles(rows, "DZ") and not titles(rows, "IQ")
    rows = two("S.Sudan cattle raid clashes kill 115", "Cattle raid clashes in S.Sudan kill 115 people", "2026-12-24T09:00:00Z")
    assert not titles(rows, "SD")


def test_the_level_is_the_one_a_second_outlet_supports():
    rows = [row("Massacre as clashes hit town of Duqm in Oman, three killed", "2026-12-24T09:00:00Z", key="a"),
            row("Three killed in clashes in town of Duqm, Oman", "2026-12-24T10:00:00Z", "Arab News", "a")]
    shown = week.build(dict(items=rows), NOW)["countries"]["OM"]["2026-12-24"]
    assert [(s["level"], s["outlets"]) for s in shown] == [(4, 2)] and shown[0]["title"].startswith("Three killed")


def test_a_withdrawn_story_is_left_out():
    rows = two("Drone attack hits port at Duqm in Oman", "Duqm port in Oman hit by drone attack", "2026-12-24T09:00:00Z")
    assert titles(rows, "OM") and not titles(rows, "OM", frozenset({rows[0]["url"]}))


def test_kataib_hezbollah_is_iraqi_and_football_is_not_conflict():
    for name in ("Kataeb Hizbollah", "Kata’ib Hezbollah", "Kata'ib Hezbollah", "Hezbollah Brigades"):
        assert tag_geo(name + " commander killed in car attack")[0] == ["IQ"], name
    assert tag_geo("Hezbollah rally in Beirut")[0] == ["LB"]
    assert sports_feature("Al Ain beats Sharjah in ADNOC Pro clash")


def test_an_outlet_that_reported_something_else_does_not_vouch_for_a_headline():
    t = "2026-12-23T10:00:00Z"
    rows = [row("Two oil tankers hit mines near Khasab, east of Musandam in Oman", t, "Mehr News Agency", "a", "state"),
            row("Two oil tankers hit by projectiles off Khasab in Oman", "2026-12-23T12:00:00Z", "Arab News", "a"),
            row("Projectiles hit two oil tankers near Khasab, Oman says", "2026-12-23T13:00:00Z", "Reuters", "a")]
    shown = week.build(dict(items=rows), NOW)["countries"]["OM"]["2026-12-23"]
    assert [(s["title"], s["outlets"]) for s in shown] == [("Two oil tankers hit by projectiles off Khasab in Oman", 2)]


def test_two_agencies_of_one_side_are_one_side():
    title = "Iran to take UAE’s admission of involvement in attack to UNSC"
    rows = [row(title, "2026-12-21T09:00:00Z", "Mehr News Agency", label="state"), row(title + " soon", "2026-12-21T10:00:00Z", "IRNA", label="state")]
    assert not titles(rows, "AE") and not titles(rows, "IR")


def test_a_denial_supports_nothing():
    t = "2026-12-23T10:00:00Z"
    assert not titles([row("Missile strike hits Muscat airport in Oman", t), row("Oman denies missile strike on Muscat airport", t, "Arab News")], "OM")


def test_a_bad_row_does_not_cost_the_file():
    rows = two("Drone attack hits port at Duqm in Oman", "Duqm port in Oman hit by drone attack", "2026-12-24T09:00:00")   # no zone
    assert titles([*rows, dict(t=None), dict(title=5, t="2026-12-24", url=None), {}], "OM")


def test_a_partisan_outlet_does_not_supply_the_headline():
    t = "2026-12-19T10:00:00Z"
    rows = [row("Yemen strikes three power plants in southern Saudi Arabia", t, "Mehr News Agency", label="state"),
            row("Houthis claim strikes on three power plants in southern Saudi Arabia", t)]
    assert titles(rows, "SA") == {"2026-12-19": ["Houthis claim strikes on three power plants in southern Saudi Arabia"]}


def test_a_serious_event_only_state_or_partisan_outlets_carried_is_shown_and_marked():
    t = "2026-12-21T10:00:00Z"
    title = "Tanker hit by unidentified projectile off Oman, crew safe"
    side = [row(title, t, "Mehr News Agency", label="state"), row("Unidentified projectile hits tanker off Oman and crew is safe", t, "Press TV", label="partisan")]
    shown = lambda rows: week.build(dict(items=rows), NOW)["countries"].get("OM", {})
    (story,), = shown(side).values()
    assert story["oneSided"] is True and story["outlets"] == 2
    assert not shown(side[:1])                                  # one agency alone is not enough
    another = [dict(r, title=r["title"].replace("Tanker", "Drone boat").replace("tanker", "drone boat").replace("projectile", "missile"), url=r["url"] + "b") for r in side]
    assert sum(map(len, shown(side + another).values())) == 1   # one a day
    told = shown([*side, row(title, t, "Reuters")])
    assert told and "oneSided" not in [*told.values()][0][0]    # a neutral outlet tells it, so no mark
