from datetime import datetime, timedelta, timezone

import archive_briefings
import fetch_feeds as f
import publisher_dates as pd
from digest_quality import digest_eligible, family

NOW = datetime(2026, 12, 27, 6, tzinfo=timezone.utc)
GN = "https://news.google.com/rss/articles/"
TITLE = "Iran: US launches fresh strikes as hostilities flare again"
PAGE = '<script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","headline":"Israel strikes Lebanon","datePublished":"2026-12-26T10:00:00Z"},{"@type":"NewsArticle","headline":"%s","datePublished":"2026-09-01T18:48:00Z"}]}</script>' % TITLE


def row(gid="abc", title=TITLE, source="DW (via Google News)", at="2026-12-26T22:30:29Z", **more):
    return {"url": GN + gid, "title": title, "source": source, "t": at, "publishedAt": at, "label": "global", "grade": "C3", **more}


def test_dates_come_from_the_address_or_from_the_article_itself():
    assert pd.from_url("https://www.reuters.com/world/oil-slips-2026-12-30/").date().isoformat() == "2026-12-30"
    assert pd.from_url("https://english.alarabiya.net/News/2026/12/30/x").date().isoformat() == "2026-12-30"
    assert pd.from_url("https://www.dw.com/en/x/a-78655364") is None and pd.from_url("https://x.com/2026/13/45/a") is None
    assert pd.from_page(PAGE, TITLE) == datetime(2026, 9, 1, 18, 48, tzinfo=timezone.utc)
    assert pd.from_page(PAGE, "Something else entirely happened") is None   # dates of other articles do not count
    assert pd.from_page('<meta property="article:published_time" content="2026-12-30T15:53:00+0300">', "") == datetime(2026, 12, 30, 12, 53, tzinfo=timezone.utc)


def test_an_old_article_that_google_dates_as_new_leaves_the_wire():
    links, dates = pd.look_up([row()], {"abc": "https://www.dw.com/en/x/a-78655364"}, {}, fetch=lambda url, **k: PAGE.encode())
    assert dates == {"abc": "2026-09-01T18:48:00Z"}
    assert pd.redate([row()], dates)[0]["publishedAt"] == "2026-09-01T18:48:00Z"
    assert f.merge(pd.redate([row()], dates), [], NOW) == [] and len(f.merge([row()], [], NOW)) == 1
    kept = archive_briefings.wire_archive({"items": [], "publisherDates": dates}, {"items": [row()]}, NOW, frozenset())
    assert kept["items"] == []


def test_a_publisher_is_asked_once_and_a_refusal_is_remembered():
    asked = []

    def refuse(url, **k):
        asked.append(url)
        raise OSError("403")
    links = {"abc": "https://apnews.com/article/x"}
    _, dates = pd.look_up([row()], links, {}, fetch=refuse)
    assert dates == {"abc": ""} and len(asked) == 1
    _, dates = pd.look_up([row()], links, dates, fetch=refuse)
    assert len(asked) == 1 and pd.redate([row()], dates) == [row()]


def test_a_small_difference_and_a_direct_row_keep_their_date():
    assert pd.redate([row()], {"abc": "2026-12-26T04:00:00Z"}) == [row()]
    direct = row() | {"url": "https://gulfnews.com/a"}
    assert pd.redate([direct], {"abc": "2026-09-01T00:00:00Z"}) == [direct]


def test_google_cannot_date_an_article_after_the_wire_first_carried_it():
    first = row(at="2026-12-26T22:30:29Z", firstSeenAt="2026-12-26T23:00:00Z")
    again, = f.merge([row(at="2026-12-27T05:00:00Z")], [first], NOW)
    assert again["t"] == again["publishedAt"] == "2026-12-26T23:00:00Z"


def test_a_serious_report_that_nobody_can_date_or_confirm_is_not_evidence():
    alone, minor = row(severity=5), row("low", severity=2)
    two = [row("x", severity=5), row("y", source="Reuters (via Google News)", severity=5)]
    pd.mark_undated([[alone], [minor], two], {}, family)
    assert not digest_eligible(alone) and digest_eligible(minor) and all(map(digest_eligible, two))
    pd.mark_undated([[alone]], {"abc": "2026-12-26T20:00:00Z"}, family)
    assert digest_eligible(alone) and "undated" not in alone


def test_the_wire_marks_it_while_ranking():
    rows = f.merge([row(title="US launches air strikes on Iran, dozens killed in Tehran")], [], NOW)
    event, = f.enrich(f.group_stories(rows), NOW, dates={})
    assert rows[0]["severity"] >= 4 and rows[0]["undated"] and event["digestEligible"] is False
    event, = f.enrich(f.group_stories(rows), NOW, dates={"abc": "2026-12-26T22:00:00Z"})
    assert event["digestEligible"] is True
