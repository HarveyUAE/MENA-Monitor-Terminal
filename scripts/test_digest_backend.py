from datetime import datetime, timezone, timedelta
from unittest.mock import MagicMock
from urllib.error import HTTPError

import fetch_feeds as f
from news_evidence import prepare, extract_update

NOW = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
FEED = ("Doha News", "https://dohanews.co/feed/", "regional", "B3")


def test_conditional_request_reuses_snapshot_then_forces_full_parse(monkeypatch):
    response = MagicMock()
    response.__enter__.return_value = response
    response.geturl.return_value = FEED[1]
    response.headers = {"ETag": '"123"'}
    response.read.return_value = b"<rss><channel><item><title>Qatar</title></item></channel></rss>"
    requests = []

    def serve(request, timeout):
        requests.append(request)
        if request.has_header("If-none-match"):
            raise HTTPError(FEED[1], 304, "Not Modified", {}, None)
        return response

    monkeypatch.setattr(f, "FEEDS", [FEED])
    monkeypatch.setattr(f, "open_url", serve)
    health = {}
    for minutes in (0, 15, 60):
        assert f.collect(NOW + timedelta(minutes=minutes), health)[1:] == (1, 1)
        assert health[f.feed_key(FEED)]["unchanged"] == (minutes == 15)
    assert response.read.call_count == 2
    assert requests[1].get_header("If-none-match") == '"123"'


def test_partial_section_coverage_preserves_distinct_discovery():
    original = {"source": "Doha News", "title": "Qatar announces new budget"}
    copy = dict(original, source="Doha News (via Google News)")
    other = dict(copy, title="Qatar resumes ceasefire talks")
    assert f.prefer_direct([original, copy, other], {"Doha News"}) == [original, other]


def test_nearby_incidents_keep_separate_evidence():
    rows = [dict(title=title, t=f.iso(NOW), source="BBC News", grade="B2", theatre="hormuz",
                 tag="Shipping", url=f"https://bbc.com/{i}") for i, title in enumerate([
        "Tanker struck by unidentified projectile in Strait of Hormuz",
        "Tanker struck by naval mine in Strait of Hormuz",
        "Tanker struck by unknown projectile in Strait of Hormuz"])]
    grouped = f.group_stories(rows)
    f.enrich(grouped, NOW)
    assert rows[0]["eventKey"] == rows[2]["eventKey"] != rows[1]["eventKey"]


def test_shared_blog_deck_fails_closed_and_split_preserves_unique_ids():
    first = dict(url="https://www.newarab.com/news/a", source="The New Arab", eventKey="a",
                 title="Iran shuts schools and offices",
                 summary="Authorities in Iran closed schools and offices for the second time in a week.")
    second = dict(first, url="https://www.newarab.com/news/b", title="Iran shuts schools during shortages")
    assert extract_update(first)[0]
    assert not extract_update(dict(first, contentOnly=True))[0]
    prior = {"key": "a"}
    prepare([first, second], [prior])
    assert all("approvedUpdate" not in r for r in (first, second))
    second["eventKey"] = "b"
    events = [{"key": "b"}, {"key": "a"}]
    prepare([first, second], events, previous_events=[prior])
    assert [e["eventId"] for e in events] == ["b", "a"]
    prepare([first, second], [])
    assert "eventId" not in first and "evidenceRevision" not in second


def test_short_report_joins_on_shared_facility_actor_and_toll_only():
    def group(title):
        return {"identity": None, "toks": f.title_tokens(title), "countries": {"YE"},
                "members": [{"_ts": NOW, "title": title, "_toks": f.title_tokens(title),
                             "countries": ["YE"], "entities": ["Houthis"], "theatre": "redsea"}]}

    def merge_count(other):
        a = group("Houthi news agency reports 55 killed in Yemen strike")
        a["toks"] |= {"prison"}  # another report in the first group names the facility
        return len(f._join_split_clusters([a, group(other)], lambda *args, **kwargs: 0))

    assert merge_count("Houthis say 55 killed in prison strike") == 1
    assert merge_count("Houthis say 55 killed in hospital strike") == 2
    assert merge_count("Houthis say 35 killed in prison strike") == 2
