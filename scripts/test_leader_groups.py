"""A shared announcement or an unnamed commander cannot merge different groups."""
from datetime import datetime, timedelta, timezone
from itertools import permutations
import json
from pathlib import Path

import pytest

import claims
import fetch_feeds as f
from maritime_incidents import leader_group, summary_matches
from news_evidence import prepare

NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
BASE = "Israel kills senior military commander in air strike"
FIRST, SECOND = [BASE.replace("military", org + " military") for org in ("Hamas", "Hezbollah")]
CASES = json.loads((Path(__file__).parents[1] / "tests" / "leader_groups.json").read_text())


def article(n, title, source="Outlet"):
    time = f.iso(NOW - timedelta(minutes=n))
    return dict(title=title, source=source, t=time, firstSeenAt=time, publishedAt=time, label="regional",
                grade="B3", url="https://example.org/" + str(n), summary="", alsoReportedBy=[])


@pytest.mark.parametrize("title,group", CASES)
def test_leader_group(title, group):
    assert leader_group(title) == group


@pytest.mark.parametrize("order", list(permutations([BASE, FIRST, SECOND])))
@pytest.mark.parametrize("mirror", [True, False])
def test_generic_headline_cannot_consume_both_affiliations(order, mirror):
    rows = [article(n, t, "Outlet (via Google News)" if mirror and t == BASE else "Outlet") for n,t in enumerate(order)]
    keys = {x["title"]: x["story"] for x in f.group_stories(rows)}
    assert keys[FIRST] != keys[SECOND]
    events = f.cluster_events([article(n, t, f"Paper {n}") for n,t in enumerate(order)])
    assert len(events) >= 2


def test_split_an_old_story_and_rebuild_credits_arrivals_and_evidence():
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


def test_shared_official_and_killing_do_not_override_affiliation():
    a = "Eisenkot Confirms Killing of Hamas West Bank Chief"
    b = "Eisenkot, Liberman hail killing of Hezbollah military chief after IDF confirms his death"
    generic = "Eisenkot confirms killing of military chief"
    assert f.conflict(a, b)
    assert claims.role(FIRST, SECOND) == "related"
    for lead, text, report in [(a, b, a), (a, generic, b), (generic, a, b)]:
        assert not summary_matches(lead, text, report)
        assert not claims.tells(lead, text, report)


@pytest.mark.parametrize("report", [
    "Hezbollah chief of staff was targeted in strike killing three",
    "Hezbollah chief of staff targeted in strike that kills two guards",
    "Israeli strike on Hezbollah chief of staff kills three civilians",
    "Israeli strike kills two guards but Hezbollah chief survives",
    "Hezbollah commander survives Israeli strike that killed three civilians",
    "Hezbollah chief of staff survived Israeli strike that killed three",
    "Strike targeting a Hezbollah commander kills two guards",
    "Israeli strike targeting top Hezbollah commander kills three children",
    "Hezbollah chief of staff survived",
    "Hezbollah chief of staff is alive",
    "Hezbollah chief of staff says Israeli strike killed three civilians",
    "Israeli strike kills three guards of Hezbollah chief of staff",
    "The Israeli military struck a Hezbollah commander, killing two bodyguards",
    "Israel Targets Senior Hezbollah Leader in Lebanon",
    "Three people killed in strike targeting Hezbollah chief of staff",
    "Airstrike targets senior Hezbollah commander and kills two bystanders",
])
def test_targeting_is_related_but_cannot_support_death(report):
    death = "Israel kills Hezbollah chief of staff"
    if report.endswith(("is alive", "survived")):
        assert claims.role(report, death) == "related"
        assert not summary_matches(report, death)
    assert claims.role(death, report) == "related"
    assert not claims.tells(death, death, report)
    assert not claims.tells(death, report, death)
    items = f.merge([article(0, death, "Paper A") | {"grade": "A1"}, article(1, report, "Paper B")], [], NOW)
    events = f.enrich(items, NOW)
    assert all(e["evidence"]["independentCount"] == 1 for e in events)
    assert not summary_matches(death, report)
    assert summary_matches(death, "The targeted Hezbollah chief of staff was killed in the strike.")


@pytest.mark.parametrize("text,aligned", json.loads(
    (Path(__file__).parents[1] / "tests" / "leader_outcomes.json").read_text()))
def test_passive_leader_death_summary(text, aligned):
    title = "Eisenkot Confirms Killing of Hamas West Bank Chief"
    assert summary_matches(title, text) == aligned
    assert bool(f.report_summary(text, title, "https://example.org/news")) == aligned


@pytest.mark.parametrize("refresh", ["retained", "same", "withdrawn", "headline", "replacement"])
def test_local_filter_does_not_create_a_source_correction(refresh):
    title = "Israel kills Hezbollah chief of staff"
    excerpt = "Israel targets Hezbollah chief of staff in a strike on Sunday."
    old = article(1, title) | {"summary": excerpt, "snippet": excerpt}
    old["sourceVersion"] = "old"
    old["approvedUpdate"] = {"kind": "publisher-excerpt", "text": excerpt}
    previous = {"at": f.iso(NOW-timedelta(hours=1)), "previousVersion": "earlier"}
    old["correction"] = previous
    latest = old.copy()
    if refresh == "withdrawn":
        latest["summary"] = ""
    if refresh == "headline":
        latest["title"] = "Israel says Hezbollah military chief killed in Beirut"
    if refresh == "replacement":
        latest["summary"] = "Israel killed Hezbollah chief of staff in an overnight air strike outside Beirut."
    filtered = set()
    items = f.merge([] if refresh == "retained" else [latest], [old], NOW, filtered_summaries=filtered)
    events = f.enrich(items, NOW)
    prepare(items, events, [old], [], f.iso(NOW), filtered_summaries=filtered)
    row, = items
    assert row["sourceVersion"] != old["sourceVersion"]
    if refresh in ("retained", "same"):
        assert not row["summary"] and "approvedUpdate" not in row
        assert row["updateRemovedAt"] == f.iso(NOW)
        assert row["correction"] == previous
    else:
        assert row["correction"] == {"at": f.iso(NOW), "previousVersion": "old"}


@pytest.mark.parametrize("incoming", ["identical", "absent", "different"])
def test_collect_tracks_filtered_description_through_winning_feed_row(monkeypatch, incoming):
    feed = next(x for x in f.FEEDS if x[0] == "Jordan News")
    title = "Israel kills Hezbollah chief of staff in Lebanon"
    excerpt = "Israel targeted Hezbollah chief of staff in a strike outside Beirut on Sunday."
    desc = {"identical": excerpt, "absent": "", "different": excerpt.replace("Sunday", "Monday")}[incoming]
    url = "https://www.jordannews.jo/Section-20/Middle-East/strike"
    old = article(1, title, feed[0]) | {"summary": excerpt, "snippet": excerpt, "url": url, "sourceVersion": "old"}
    entry = dict(title=title, link=url, date=old["t"], desc=desc, snippet=excerpt)
    monkeypatch.setattr(f, "FEEDS", [feed])
    monkeypatch.setattr(f, "get", lambda feed, cache: (feed, [entry], ""))
    fresh, _, _ = f.collect(NOW, {})
    assert len(fresh) == 1 and fresh[0]["summary"] == ""
    old = fresh[0] | old
    old.pop("_filteredSummary", None)
    filtered = set()
    items = f.merge(fresh, [old], NOW, filtered_summaries=filtered)
    events = f.enrich(items, NOW)
    prepare(items, events, [old], [], f.iso(NOW), filtered_summaries=filtered)
    row, = items
    assert "_filteredSummary" not in row and row["summary"] == ""
    assert ("correction" in row) == (incoming != "identical")
