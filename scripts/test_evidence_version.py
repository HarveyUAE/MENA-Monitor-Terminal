import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai_drafts
import fetch_feeds


def rows(n, title="Saudi Arabia intercepts  Houthi missile"):
    return [{"eventKey": "k", "source": f"S{i}", "title": f"{title} {i}", "summary": "",
             "url": f"https://x.example/{i}", "t": f"2026-12-16T{i:02d}:00:00Z"} for i in range(n)]


def test_evidence_version_matches_the_story_card_version():
    # 14 reports: only the newest 10 count, and odd whitespace in a title is normalised by both functions.
    feed = {"events": [{"key": "k", "title": "t", "severity": 4, "score": 9}], "items": rows(14)}
    story = ai_drafts.story_candidates(feed, frozenset())[0]
    assert fetch_feeds.evidence_version(feed["items"]) == story["evidenceVersion"]
    assert len(story["reports"]) == fetch_feeds.STORY_EVIDENCE_REPORTS == ai_drafts.STORY_REPORTS


def test_evidence_version_changes_when_a_new_report_arrives():
    base = rows(5)
    assert fetch_feeds.evidence_version(base) != fetch_feeds.evidence_version(base + rows(6)[5:])


def test_build_events_publishes_the_version():
    now = fetch_feeds.datetime(2026, 12, 16, 13, tzinfo=fetch_feeds.timezone.utc)
    items = [{"t": "2026-12-16T11:00:00Z", "title": "Houthi missile hits tanker off Hodeidah", "source": "Reuters",
              "url": "https://r.example/1", "theatre": "redsea", "tag": "Conflict", "grade": "B3", "label": "regional",
              "summary": "", "weight": 1}]
    events = fetch_feeds.enrich(items, now)
    assert events and events[0]["evidenceVersion"] == fetch_feeds.evidence_version(items)


def _cluster_sizes(titles):
    import copy
    gaz = fetch_feeds.load_gazetteer()
    now = fetch_feeds.datetime(2026, 12, 16, 13, tzinfo=fetch_feeds.timezone.utc)
    items = [{"t": f"2026-12-16T{10 + i % 3:02d}:00:00Z", "title": t, "source": f"S{i}", "url": f"https://x.example/{i}",
              "theatre": "levant", "tag": "Other", "grade": "B3", "label": "regional", "summary": "", "weight": 1}
             for i, t in enumerate(titles)]
    fetch_feeds.enrich(items, now, gaz)
    return len({x["eventKey"] for x in items})


def test_neighbouring_stories_that_share_a_country_stay_apart():
    pairs = [
        ("EU's Kallas condemns West Bank settler violence, calls for new PA elections",
         "Israeli settlers chop down olive trees in southern West Bank village"),
        ("What Losing Office Means for Netanyahu's Legal Cases",
         "What Israel's new Eisenkot government means for the region and the world"),
        ("Nearly 4 million Syrians return home two years after political transition",
         "Two Years After the Fall of the Assad Regime: How Do Syrians See Their Safety and Security?"),
    ]
    for a, b in pairs:
        assert _cluster_sizes([a, b]) == 2, (a, b)
