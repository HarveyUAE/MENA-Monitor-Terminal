"""City evidence must survive selection and stay separate on the next refresh."""
from datetime import datetime, timedelta, timezone
from itertools import permutations
import json
from pathlib import Path

import pytest

import claims
import fetch_feeds as f
from incident_sites import incident_site, site_conflict
from maritime_incidents import summary_matches
from news_evidence import prepare

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
BASE = "Sudan army drone strike kills three civilians"
FIRST = BASE + " in Khartoum"
SECOND = BASE + " in Omdurman"
CASES = json.loads((Path(__file__).parents[1] / "tests" / "incident_sites.json").read_text())


def article(n, title, source="Outlet"):
    time = f.iso(NOW - timedelta(minutes=n))
    return dict(title=title, source=source, t=time, firstSeenAt=time, publishedAt=time, label="regional",
                grade="B3", url="https://example.org/" + str(n), summary="", alsoReportedBy=[])


@pytest.mark.parametrize("title,site", CASES)
def test_sites(title, site):
    assert incident_site(title) == site


def test_aliases_and_unspecified_sites():
    assert not site_conflict(FIRST, BASE)
    assert not site_conflict("Drone attack in El Fasher", "Drone attack in Darfur")
    assert not f.conflict("Drone attack in El Fasher", "Drone attack in Al-Fashir")
    assert not f.conflict("Drone attack in Jizan", "Drone attack in Jazan")
    assert not site_conflict("Army clashes in Khartoum State", SECOND)
    assert not site_conflict("Army clashes in Khartoum and Omdurman", SECOND)
    assert f.conflict("Tehran says drones hit Isfahan", "Tehran says drones hit Tabriz")


@pytest.mark.parametrize("order", list(permutations([BASE, FIRST, SECOND])))
@pytest.mark.parametrize("mirror", [True, False])
def test_generic_headline_cannot_consume_both_cities(order, mirror):
    rows = [article(n, t, "Outlet (via Google News)" if mirror and t == BASE else "Outlet") for n,t in enumerate(order)]
    stories = f.group_stories(rows)
    keys = {x["title"]: x["story"] for x in stories}
    assert keys[FIRST] != keys[SECOND]
    assert all(not x["alsoReportedBy"] for x in stories)


def test_split_an_old_story_and_rebuild_arrivals_and_evidence():
    old = [article(0, FIRST, "Outlet One"), article(1, SECOND, "Outlet Two")]
    for row in old:
        row.update(story="mixed", storyFirstSeenAt=f.iso(NOW-timedelta(days=1)),
                   alsoReportedBy=["Outlet One", "Outlet Two"])
    items = f.merge([], old, NOW)
    assert len(items) == 2 and items[0]["story"] != items[1]["story"]
    assert all(r["storyFirstSeenAt"] == r["firstSeenAt"] and not r["alsoReportedBy"] for r in items)
    events = f.enrich(items, NOW)
    prepare(items, events)
    assert len(events) == len({r["eventId"] for r in items}) == 2
    assert all(e["evidence"]["independentCount"] == 1 for e in events)
    again = f.merge([], items, NOW+timedelta(minutes=15))
    refreshed = f.enrich(again, NOW+timedelta(minutes=15), previous_items=items)
    prepare(again, refreshed, items, events)
    assert {x["url"]: x["eventId"] for x in again} == {x["url"]: x["eventId"] for x in items}


def test_conflicting_city_cannot_supply_a_summary_or_confirmation():
    assert claims.role(FIRST, SECOND) == "related"
    assert not claims.tells(FIRST, SECOND, FIRST)
    assert not claims.tells(FIRST, FIRST, SECOND)
    assert not claims.tells(BASE, FIRST, SECOND)
    assert not summary_matches(FIRST, SECOND)
    assert not summary_matches(FIRST, BASE, SECOND)
    assert not summary_matches(BASE, FIRST, SECOND)
    assert not f.usable_summary(SECOND, FIRST)


def test_amendment_identifying_a_second_city_rebuilds_both_reports():
    old = f.merge([], [article(0, FIRST, "Outlet One"), article(1, BASE, "Outlet Two")], NOW)
    assert old[0]["alsoReportedBy"] == ["Outlet Two"]
    rows = f.merge([article(1, SECOND, "Outlet Two")], old, NOW + timedelta(minutes=15))
    assert len({r["story"] for r in rows}) == 2
    assert all(r["storySize"] == 1 and not r["alsoReportedBy"] and r["storyFirstSeenAt"] == r["firstSeenAt"] for r in rows)


def test_bahri_is_khartoum_north():
    north = FIRST + " North"
    assert site_conflict(FIRST, north)
    assert not site_conflict(north, BASE + " in Bahri")
    assert len(f.group_stories([article(1, FIRST), article(2, north)])) == 2


@pytest.mark.parametrize("action", ["shells", "bombs", "fires rockets at"])
def test_similar_attacks_at_different_sites_cannot_confirm_each_other(action):
    rows = [article(i, f"Sudan army {action} residential neighbourhoods in {city}", f"Paper {i}")
            for i, city in enumerate(["Khartoum", "Omdurman"])]
    items = f.merge(rows, [], NOW)
    events = f.enrich(items, NOW)
    assert len(events) == 2
    assert all(e["evidence"]["independentCount"] == 1 for e in events)


@pytest.mark.parametrize("suffix", ["reported by residents", "confirmed by officials"])
def test_passive_attribution_preserves_the_attack_site(suffix):
    rows = [article(i, f"Sudan army drone strikes in {city} {suffix}", f"Paper {i}")
            for i, city in enumerate(["Khartoum", "Omdurman"])]
    events = f.enrich(f.merge(rows, [], NOW), NOW)
    assert len(events) == 2 and all(e["evidence"]["independentCount"] == 1 for e in events)
