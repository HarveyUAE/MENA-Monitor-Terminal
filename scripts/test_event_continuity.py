"""Multi-edition replay of wire identity, revision cursors and official amendments."""
from copy import deepcopy
from datetime import datetime, timezone

from fetch_feeds import enrich, group_stories, tidy
from news_evidence import prepare

NOW = "2026-12-27T11:46:11Z"


def edition(groups, prior=([], []), titles=None, **kwargs):
    titles = titles or {}
    items = [{"title": titles.get(ref, "School closure in Cairo " + ref), "url": "https://example.org/" + ref,
              "source": ref, "eventKey": key, "t": NOW} for key, sources in groups.items() for ref in sources]
    events = [{"key": key, "title": next(x["title"] for x in items if x["eventKey"] == key), "score": 1}
              for key in groups]
    prepare(items, events, *prior, checked_at=NOW, **kwargs)
    keys = {e["key"]: e["eventId"] for e in events}
    assert len(keys) == len(set(keys.values())) == len(events)
    assert all(keys[r["eventKey"]] == r["eventId"] for r in items)
    for event in events:
        for route in [event["key"], event["eventId"], *event["aliases"]]:
            assert sum(route in [e["key"], e["eventId"], *e["aliases"]] for e in events) == 1
    return items, events


def test_returning_root_cannot_take_a_surviving_story_or_its_read_cursor():
    first = edition({"a": "abc"})
    moved = edition({"b": "bc"}, first)
    assert moved[1][0]["eventId"] == "a"
    for groups in [{"a": "a", "b": "bc"}, {"b": "bc", "a": "a"}]:
        next_feed = edition(groups, moved)
        for _ in range(3):
            by_ref = {r["source"]:r["eventId"] for r in next_feed[0]}
            assert by_ref["b"] == by_ref["c"] == "a" != by_ref["a"]
            assert next_feed == edition(groups, next_feed)
            next_feed = edition(groups, next_feed)


def test_split_follows_surviving_lead_and_reserves_old_alias():
    moved = edition({"b": "abc"}, edition({"a": "abc"}))
    split = edition({"c": "a", "b": "bc"}, moved)
    lead, others = split[1]
    assert lead["eventId"] == "a" and "b" in lead["aliases"]
    assert "b" not in (others["key"], others["eventId"])
    assert others["peakReports"] == 2 and lead["peakReports"] == 3


def test_equal_merge_and_repurposed_url_do_not_inherit_context():
    first = edition({"a":"a", "b":"b"})
    merged = edition({"a":"ab"}, first)
    assert merged[1][0]["eventId"] not in {"a", "b"}
    recycled = edition({"a":"a"}, first, {"a":"Oil tanker sinks off Yemen"})
    assert recycled[1][0]["eventId"] != "a"
    assert recycled == edition({"a":"a"}, recycled, {"a":"Oil tanker sinks off Yemen"})


def test_rank_departure_keeps_identity_while_sources_remain():
    first = edition({"a":"ab"})
    items = deepcopy(first[0])
    prepare(items, [], *first, checked_at=NOW)
    assert all(r["eventId"] == "a" and "evidenceRevision" not in r for r in items)
    assert edition({"b":"ab"}, (items, []))[1][0]["eventId"] == "a"


def test_live_markers_do_not_rotate_and_headline_only_denials_advance_once():
    groups = {"a": [str(i) for i in range(32)]}
    old = edition(groups)
    for r in old[0]:
        r["summary"] = "Initial text"
    current = edition(groups, old)
    assert len(current[1][0]["materialMarkers"]) == 32
    for _ in range(3):
        assert current == edition(groups, current)
    updated = deepcopy(current)
    updated[1][0]["timeline"] = [{"kind":"development","title":"Minister denies closure","delta":"Denial"}]
    prepare(*updated, *current, checked_at=NOW)
    assert updated[1][0]["materialRevision"] != current[1][0]["materialRevision"]
    assert edition(groups, updated)[1][0]["materialRevision"] == updated[1][0]["materialRevision"]


def test_metadata_only_does_not_mark_a_correction_and_withdrawal_never_republishes_text():
    first = edition({"a":"a"})
    first[0][0]["label"] = "wire"
    first[0][0]["approvedUpdate"] = {"text":"No longer supported","kind":"publisher-excerpt"}
    current = edition({"a":"a"}, first, blocked={"https://example.org/a"})
    assert "correction" not in current[0][0]
    assert current[0][0]["updateRemovedAt"] == NOW
    assert "No longer supported" not in str(current)
    assert current[1][0]["materialRevision"] != first[1][0]["materialRevision"]


def test_numbered_notice_correction_stays_out_of_roundup_through_both_cluster_passes():
    base = dict(t="2026-12-24T09:56:38Z", grade="A1", source="UKMTO", label="official",
                title="UKMTO #267 · Attack · Gulf of Oman", url="https://www.ukmto.org/recent-incidents?incident=267",
                summary="UPDATE 001: UKMTO has confirmed that the tanker was not struck. A tug was hit.")
    news = dict(base, source="gCaptain", label="regional", url="https://gcaptain.com/oman", summary="",
                title="Two Tankers Attacked Off Oman, UKMTO Says")
    items = group_stories(tidy([base,news]))
    for item in items:
        item["story"] = "reused"
    events = enrich(items, datetime(2026,12,24,11,tzinfo=timezone.utc))
    assert len(events) == 2
    notice = next(e for e in events if e["title"].startswith("UKMTO"))
    assert notice["size"] == 1 and notice["timeline"][0]["kind"] == "correction"
    assert notice["timeline"][0]["delta"] == "UKMTO update 001"


def test_recycled_root_cannot_reclaim_a_retired_route_after_multiple_editions():
    prior = ([], [])
    ids = set()
    for title in ["School closures Cairo", "Oil tanker sinks Yemen", "Parliament approves budget Tunisia",
                  "School closures Cairo"]:
        prior = edition({"a":"a"}, prior, {"a":title})
        assert prior[1][0]["eventId"] not in ids
        ids.add(prior[1][0]["eventId"])
        assert prior == edition({"a":"a"}, prior, {"a":title})


def test_changed_headline_does_not_hide_equal_merge_or_repeated_split():
    first = edition({"a":"a","b":"b"})
    merged = edition({"a":"ab"}, first, {"b":"School closure in Cairo revised"})
    assert merged[1][0]["eventId"] not in {"a","b"}
    split = edition({"a":"a","b":"b"}, merged)
    again = edition({"a":"ab"}, split)
    assert again[1][0]["eventId"] not in {"a","b",merged[1][0]["eventId"]}


def test_unchanged_legacy_correction_does_not_alert_on_upgrade():
    from news_evidence import digest, terms_key
    old = edition({"a":"a"})
    row, event = old[0][0], old[1][0]
    row["correction"] = {"at":NOW, "previousVersion":"old"}
    event["materialMarkers"] = [digest([terms_key(row["title"]), "", NOW])]
    assert edition({"a":"a"}, old)[1][0]["materialRevision"] == event["materialRevision"]
