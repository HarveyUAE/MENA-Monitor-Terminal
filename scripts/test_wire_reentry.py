"""A capped edition may forget a report without making its return new."""
from datetime import datetime, timedelta, timezone

import archive_briefings as archive
import fetch_feeds as feeds


NOW = datetime(2026, 12, 27, 12, tzinfo=timezone.utc)
FIRST = feeds.iso(NOW - timedelta(hours=5))
REPORT = dict(title="Iran and Oman reopen regional trade talks", source="Reuters",
              url="https://wire.example/oman?id=7", t=feeds.iso(NOW - timedelta(hours=6)),
              grade="B3", label="regional")
PAST = dict(REPORT, firstSeenAt=FIRST)


def arrivals(*rows, holds=(), **fields):
    doc = {"version": 1, "items": list(rows), **fields}
    return feeds.archive_arrivals(doc, NOW, holds)


def test_reentry_recovers_arrival_only_after_an_empty_edition():
    old = dict(PAST, approvedUpdate={"text": "Obsolete"}, summary="Obsolete",
               eventId="old-event", sourceVersion="old-version")
    initial = archive.wire_archive({"items": [old]}, {}, NOW - timedelta(hours=4), set())
    gap = archive.wire_archive({"items": []}, initial, NOW - timedelta(hours=2), set())
    times = feeds.archive_arrivals(gap, NOW, set())
    assert not feeds.merge([], [], NOW, arrivals=times)
    fresh = dict(REPORT, url=REPORT["url"] + "&utm_source=rss#top", t=feeds.iso(NOW))
    result, = feeds.merge([fresh], [], NOW, arrivals=times)
    assert result["firstSeenAt"] == result["storyFirstSeenAt"] == FIRST
    assert result["t"] == fresh["t"] and result["url"] == fresh["url"]
    assert not result["summary"]
    assert not {"approvedUpdate", "eventId", "sourceVersion"}.intersection(result)
    updated = archive.wire_archive({"items": [result]}, gap, NOW, set())
    assert updated["items"][0]["firstSeenAt"] == FIRST


def test_reentry_requires_exact_report_identity_but_continuing_urls_keep_their_clock():
    for changed in (dict(PAST, title="Iran and Oman suspend regional trade talks"),
                    dict(PAST, source="AP"), dict(PAST, url="https://wire.example/oman?id=8")):
        result, = feeds.merge([REPORT], [], NOW, arrivals=arrivals(changed))
        assert result["firstSeenAt"] == feeds.iso(NOW)
    previous = dict(PAST, title="Iran and Oman suspend regional trade talks",
                    firstSeenAt=feeds.iso(NOW - timedelta(hours=1)))
    result, = feeds.merge([REPORT], [previous], NOW, arrivals=arrivals(PAST))
    assert result["firstSeenAt"] == previous["firstSeenAt"]


def test_reentry_skips_held_stale_invalid_and_future_archive_data():
    assert not arrivals(PAST, holds={REPORT["url"]})
    assert not arrivals(PAST, curatedOnly=True)
    assert not arrivals(PAST, moderationRevision="withdrawn")
    assert not arrivals(PAST, version=2)
    assert not feeds.archive_arrivals(None, NOW, set())
    assert not feeds.archive_arrivals({"version": 1, "items": None}, NOW, set())
    for field in ("t", "firstSeenAt"):
        for stamp in (None, 123, "invalid", "2026-12-26", feeds.iso(NOW - timedelta(days=7, seconds=1)),
                      feeds.iso(NOW + timedelta(seconds=1))):
            assert not arrivals(dict(PAST, **{field: stamp}))
    assert arrivals(None, {}, dict(PAST, source=[]), PAST) == arrivals(PAST)
