"""Edition replays through the production milestones, identity and index steps."""
from copy import deepcopy

import news_index
from news_evidence import prepare

FIRST = "2026-12-27T12:00:00Z"
NEXT = "2026-12-27T13:00:00Z"


def report(n, title, **fields):
    return dict(eventKey="one", title=title, t=f"2026-12-27T11:{n:02}:00Z",
                url=f"https://paper.example/{n}", source=f"Newsroom {n}", **fields)


A = report(1, "Israeli strike kills 3 in Gaza")
B = report(2, "Israeli strike kills 8 in Gaza")


def edition(rows, prior=None, at=NEXT, confirmed=False):
    prior = prior or {}
    rows = deepcopy(rows)
    event = dict(key="one", title=rows[0]["title"], items=[r["url"] for r in rows],
                 evidence={"status":"confirmed" if confirmed else "reported",
                           "independentCount":2 if confirmed else 1})
    news_index.annotate_event(event, rows)
    prepare(rows, [event], prior.get("items", []), prior.get("events", []), at)
    return {"events":[event], "items":rows, "checkedAt":at}


def changes(feed):
    return feed["events"][0].get("changeLog", [])


def test_cited_delta_does_not_return_when_baseline_or_count_leaves():
    start = edition([A], at=FIRST)
    assert not changes(start)
    second = edition([A, B], start)
    change, = changes(second)
    assert change == dict(kind="number-change", delta="deaths 3 to 8", at=NEXT,
                          sourceId=second["items"][1]["sourceId"])
    assert news_index.build(second)["events"][0]["changeLog"] == [change]
    for latest in ([A], [B]):
        lost = edition(latest, second)
        assert not changes(lost)
        assert not changes(edition([A, B], lost))


def test_replay_and_publisher_timestamp_edits_preserve_the_observation():
    second = edition([A, B], edition([A], at=FIRST))
    later = edition([A, dict(B, t=NEXT)], second, at="2026-12-27T14:00:00Z")
    assert changes(later) == changes(second)
    assert not changes(edition([A, dict(B, claimRole="related")], later))


def test_same_url_revisions_reopen_only_on_explicit_changes():
    start = edition([A], at=FIRST)
    assert not changes(edition([dict(A, summary="More detail on the same event.")], start))
    revised = edition([dict(A, title="Israeli strike kills 2 in Gaza")], start)
    change, = changes(revised)
    assert change["kind"] == "number-change" and "delta" not in change
    amended = edition([dict(A, title="Correction: Israeli strike kills 2 in Gaza")], start)
    assert [c["kind"] for c in changes(amended)] == ["correction"]
    assert not changes(edition([dict(A, title="Israeli strike kills 3 in Gaza on 27 December")], start))


def test_confirmation_and_fact_can_arrive_together_but_copies_do_not_confirm():
    start = edition([A], at=FIRST)
    confirmed = edition([A, B], start, confirmed=True)
    assert [c["kind"] for c in changes(confirmed)] == ["number-change", "confirmation"]
    unconfirmed = edition([A, B], confirmed, confirmed=False)
    assert [c["kind"] for c in changes(unconfirmed)] == ["number-change"]
    assert not changes(edition([A, dict(B, title=A["title"], source=A["source"])], start))
    assert not changes(edition([A, dict(B, claimRole="reacts")], start))


def test_new_direct_official_source_is_cited_once():
    notice = dict(B, title=A["title"], source="UKMTO", label="official",
                  url="https://www.ukmto.org/recent-incidents?incident=abc")
    first = edition([A], at=FIRST)
    second = edition([A, notice], first)
    assert [c["kind"] for c in changes(second)] == ["official"]
    assert not changes(edition([A, dict(notice, url="https://example.org/news")], first))


def test_amended_official_notice_replaces_previous_correction():
    notice = dict(A, title="UKMTO #267 · Attack · Gulf of Oman", source="UKMTO", label="official",
                  url="https://www.ukmto.org/recent-incidents?incident=267")
    current = edition([notice], at=FIRST)
    for n in ("001", "002"):
        latest = dict(notice, summary=f"UPDATE {n}: UKMTO has confirmed that the tanker was not struck.")
        current = edition([latest], current)
        assert [(c["kind"], c.get("delta")) for c in changes(current)] == [("correction", "UKMTO update "+n)]


def test_withdrawn_review_stays_visible_when_an_excerpt_takes_its_place():
    from story_changes import still_supported
    excerpt = dict(A, approvedUpdate={"kind":"publisher-excerpt","text":"Publisher report"})
    removal = {"kind":"withdrawal"}
    assert still_supported(removal, excerpt, excerpt, {}, False)
    assert not still_supported(removal, excerpt, dict(excerpt,title="New story"), {}, False)
    assert not still_supported(removal, excerpt, dict(excerpt,approvedUpdate={"kind":"reviewed-claim"}), {}, False)


def test_named_origin_through_google_can_confirm_but_an_aggregator_cannot():
    start = edition([A], at=FIRST)
    for source, expected in (("Independent Daily (via Google News)", True), ("Headline aggregator", False)):
        feed = edition([A, dict(B, label="aggregator", source=source)], start, confirmed=True)
        assert any(c["kind"] == "confirmation" for c in changes(feed)) == expected
