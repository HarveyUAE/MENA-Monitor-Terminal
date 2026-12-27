"""Reports of displacement can cite the same agency over different periods and areas."""
from datetime import datetime, timezone

import fetch_feeds as feeds
import news_index

NOW = datetime(2026, 12, 27, 15, tzinfo=timezone.utc)
BROAD = "Thousands flee Sudan’s Gallabat as army, RSF battle near Ethiopia border"
LOCAL = "More than 6,000 flee Sudan’s Gallabat areas after RSF attack, IOM says"


def report(source, title, summary, hour, grade):
    at = NOW.replace(hour=hour)
    return dict(title=title, source=source, summary=summary, t=feeds.iso(at), _ts=at,
                url=f"https://example.org/{hour}", eventKey="k", theatre="sudan",
                label="regional", tag="Conflict", grade=grade, severity=3)


def test_shared_migration_agency_credit_never_counts_as_independent_verification():
    town = report("Al Jazeera English", BROAD,
                  "UN migration agency says 5,000 people flee the town in a single day.", 8, "B2")
    area = report("Sudan Tribune", LOCAL,
                  "December 27, 2026 (BASUNDA) – The U.N. International Organization for Migration (IOM) "
                  "said on Sunday that more than 6,000 people have fled the Gallabat areas.", 13, "C3")
    assert feeds.account_of(town) == feeds.account_of(area) == "IOM"
    assert feeds.account_of(dict(area, title=BROAD)) == "IOM"
    event, = feeds.build_events([{"members": [town, area], "identity": None}], NOW)
    assert event["title"] == BROAD
    proof = event["evidence"]
    assert proof["status"] == "attributed" and proof["speaker"] == "IOM"
    assert proof["independentCount"] == 2
    timeline = news_index.milestone_timeline(event, [town, area])
    assert not any(s["kind"] in {"confirmation", "number-change"} for s in timeline)


def test_different_displacement_scopes_do_not_establish_a_count_or_revision():
    town = report("Daily", "5,000 flee Gallabat town in a day", "", 8, "B2")
    area = report("Regional", LOCAL, "", 13, "C3")
    placeholder = dict(town, title=BROAD)
    assert news_index.stated_counts(BROAD) == {}
    assert news_index.stated_counts("Three displaced people killed in Sudan") == {"deaths": 3}
    assert news_index.stated_counts(LOCAL) == {"displaced": 6000}
    assert feeds.unsupported_counts(area, [area, town, placeholder]) == ["displaced"]
    marks = news_index.milestones([town, area], BROAD)
    assert all(kind != "number-change" for kind, _ in marks.values())


def test_passing_mentions_are_not_credits():
    assert not feeds.account_of({"title": BROAD, "summary": "Families fled the town. IOM said it was sending help."})
    assert feeds.account_of({"title": "Sudan says thousands flee Gallabat", "summary": "IOM said it was sending help."}) == "Sudan"


def test_agency_colon_lead_does_not_corroborate_another_iom_account():
    for name in ("IOM", "UN migration agency", "International Organization for Migration"):
        first = report("First", name + ": 5,000 flee Sudan’s Gallabat", "", 8, "B2")
        second = report("Second", "5,000 flee Sudan’s Gallabat, IOM says", "", 9, "C3")
        event, = feeds.build_events([{"members": [first, second], "identity": None}], NOW)
        assert event["evidence"]["status"] != "confirmed"
        assert feeds.account_of(first) == "IOM"
