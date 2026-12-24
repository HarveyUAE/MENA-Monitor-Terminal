from copy import deepcopy
from datetime import datetime, timedelta, timezone

from archive_briefings import wire_archive
from evidence_quality import audit_sample, record_day
from fetch_feeds import news_url_allowed, to_utc
from news_evidence import prepare, wire_source_version
from reviewed_evidence import select_reviews

NOW = datetime(2026, 12, 12, 7, 40, tzinfo=timezone.utc)
URL = "https://example.org/report"
DOC = "https://example.gov/vote"
ROW = {"url": URL, "title": "House vote reported", "summary": "", "source": "Example",
       "t": "2026-12-12T07:00:00Z", "eventKey": "event"}
EVENT = {"key": "event", "title": ROW["title"], "theatre": "iran", "timeline": [{"url": URL}]}
REVIEW = {
    "id": "example", "decision": "approve",
    "anchor": {"url": URL, "version": wire_source_version(ROW), "leadTitles": [EVENT["title"]]},
    "reviewedAt": NOW.isoformat(), "expiresAt": (NOW + timedelta(days=1)).isoformat(),
    "status": "official-statement", "stage": "vote", "scope": "House vote",
    "text": "The House passed the resolution on 12 December. This was a House vote.",
    "sources": [{"url": DOC, "title": "Roll call", "publisher": "House Clerk",
                 "language": "en", "access": "public-record"}],
}


def decision(reviews, now=NOW, holds=()):
    return select_reviews(reviews, now, lambda ref: news_url_allowed(ref, holds), to_utc)


def test_review_binds_to_original_record_and_keeps_separate_citation():
    approved, blocked = decision([REVIEW])
    row, event = deepcopy((ROW, EVENT))
    prepare([row], [event], reviews=approved, blocked=blocked)
    update = row["approvedUpdate"]
    assert update["kind"] == "reviewed-claim"
    assert update["citations"][0]["url"] == DOC
    assert update["sourceVersion"] == row["sourceVersion"]
    correction = {**row, "summary": "Source corrected the action."}
    prepare([correction], [EVENT.copy()], [row], [event], reviews=approved)
    assert "approvedUpdate" not in correction


def test_hold_on_citation_suppresses_current_and_archive_claims():
    approved, blocked = decision([REVIEW], holds={DOC})
    assert not approved and blocked == {URL}
    row = deepcopy(ROW)
    prepare([row], [EVENT.copy()], reviews=decision([REVIEW])[0])
    snapshot = wire_archive({}, {"items": [row]}, NOW, {DOC})
    assert len(snapshot["items"]) == 1
    assert "approvedUpdate" not in snapshot["items"][0]


def test_expiry_duplicate_and_unreviewed_language_require_fallback():
    assert not decision([REVIEW], NOW + timedelta(days=1))[0]
    assert decision([REVIEW, REVIEW]) == ({}, {URL})
    foreign = deepcopy(REVIEW)
    foreign["sources"][0]["language"] = "ar"
    assert not decision([foreign])[0]
    foreign["translation"] = {"decision": "checked", "checks": ["actor", "number", "unit", "negation", "modality", "attribution"]}
    assert URL in decision([foreign])[0]


def test_daily_gate_counts_only_distinct_healthy_dubai_days_and_audit_deduplicates():
    row, event = deepcopy((ROW, EVENT))
    prepare([row], [event], reviews=decision([REVIEW])[0])
    t = NOW.isoformat()
    feed = {"items": [row], "events": [event], "newsEvidenceSchema": 2,
            "checkedAt": t, "lastSuccessfulCheck": t}
    ledger = record_day({}, feed)
    assert ledger["days"]["2026-12-12"]["latest"]["withReviewedUpdate"] == 1
    assert not ledger["gate"]["complete"]
    assert record_day(ledger, feed) == ledger
    later = (NOW + timedelta(hours=1)).isoformat()
    weaker = {**feed, "items": [], "checkedAt": later, "lastSuccessfulCheck": later}
    day = record_day(ledger, weaker)["days"]["2026-12-12"]
    assert day["latest"]["withUpdate"] == 0
    assert day["sampleCount"] == 2 and day["lowest"]["withUpdate"] == 0
    assert record_day({}, {**feed, "lastSuccessfulCheck": None})["days"]["2026-12-12"]["sampleCount"] == 0
    assert len(audit_sample([feed, feed])) == 1


def test_model_opinion_stays_a_proposal():
    from claim_review_packet import assess

    task = {"reports": [{"id": "1", "excerpt": "The House passed a vote."}]}
    class Models:
        responses = iter([('{"claim":"The House passed a vote.","refs":["1"]}', "draft"),
                          ('{"support":"yes","reason":"Same stage."}', "check")])
        def complete(self, prompt, max_tokens, task):
            return next(self.responses)
    result = assess(task, Models())
    assert result["decision"] == "editorial-review-required"
    assert "approvedUpdate" not in result


def test_house_correction_guard_uses_acting_chamber_and_exact_roll():
    from structured_evidence import house_vote

    data = b"""<rollcall-vote><vote-metadata><chamber>U.S. House of Representatives</chamber>
      <rollcall-num>354</rollcall-num><legis-num>H CON RES 126</legis-num><vote-result>Passed</vote-result>
      <action-date>10-Dec-2026</action-date><action-time time-etz="17:38"/>
      <vote-totals><totals-by-vote><yea-total>213</yea-total><nay-total>208</nay-total>
      <present-total>0</present-total><not-voting-total>11</not-voting-total></totals-by-vote></vote-totals>
      </vote-metadata></rollcall-vote>"""
    row=house_vote({"year": 2026,"number": 354},lambda *a,**k:data)
    assert row["stage"] == "vote" and row["totals"]["yea"] == 213
    import pytest
    with pytest.raises(ValueError, match="identity"):
        house_vote({"year": 2026,"number": 355},lambda *a,**k:data)


def test_oman_ministry_requires_explicit_link_to_the_original():
    import pytest
    from structured_evidence import oman_pair

    entry = {"english": 67330, "arabic": 67326}
    html = b'<p class="ar-translation-link"><a href="/ar/67326/">Arabic</a></p>'
    record = oman_pair(entry, lambda *args, **kwargs: html)
    assert record["language"] == "ar"
    assert record["publisher"] == record["origin"]
    assert record["translations"][0]["status"] == "unofficial-publisher-translation"
    for mismatch in (html.replace(b"67326", b"67325"), html.replace(b"ar-translation-link", b"related")):
        with pytest.raises(ValueError, match="registered original"):
            oman_pair(entry, lambda *args, **kwargs: mismatch)


def test_ukmto_records_keep_updates_and_match_only_exact_wire_references():
    from claim_review_packet import build
    from structured_evidence import ukmto_notices

    guid = "c0669d58-b4c1-401c-bfbe-b4bd876b4871"
    link = "https://www.ukmto.org/recent-incidents#" + guid
    report = {
        "source": "ukmto", "kind": "official", "url": link, "recordId": "ukmto:" + guid,
        "notice": "ukmto:240:2026", "publishedAt": "2026-12-12T00:22:16Z",
        "eventAt": "2026-12-11T15:35:00Z", "noticeFacts": {"type": "Attack", "text": "A report was received."},
    }
    update = {**report, "recordId": report["recordId"][:-1] + "2", "url": link[:-1] + "2"}
    unrelated = {**report, "url": "https://www.example.org/#" + guid}
    records = ukmto_notices({"events": [{"reports": [report, unrelated]}, {"reports": [report, update]}]})
    assert len(records) == 2
    assert records[0]["publishedAt"] != records[0]["eventAt"]
    assert all("noticeFacts" not in record for record in records)
    feed = {
        "events": [{"key": "exact", "title": "Maritime alert"}, {"key": "other", "title": "Maritime alert"}],
        "items": [{"eventKey": "exact", "url": "https://www.ukmto.org/#" + guid},
                  {"eventKey": "other", "url": "https://www.ukmto.org/recent-incidents"}],
    }
    tasks = build(feed, structured={"records": records})["tasks"]
    assert tasks[0]["primaryRecordIds"] == ["ukmto:" + guid]
    assert tasks[1]["primaryRecordIds"] == []


def test_archive_command_entrypoints(tmp_path, monkeypatch):
    import json
    import sys
    import archive_briefings as archive
    monkeypatch.setattr(archive, "DATA", tmp_path)
    monkeypatch.setattr(archive, "held_news_urls", lambda: frozenset())
    for kind, source in (("wire","feed"), ("situation","situation")):
        (tmp_path / f"{source}.json").write_text("{}")
        monkeypatch.setattr(sys, "argv", ["archive_briefings.py", kind])
        archive.main()
        result=json.loads((tmp_path / f"{kind}-archive.json").read_text())
        assert result["version"] == 1
        assert result["items" if kind=="wire" else "events"] == []


def test_review_follows_same_lead_after_recluster_but_not_a_different_development():
    reviews, blocked = decision([REVIEW])
    old = deepcopy(ROW)
    renamed = {**old, "eventKey": "new-cluster"}
    prepare([renamed], [{**EVENT, "key": "new-cluster"}], reviews=reviews, blocked=blocked)
    assert renamed["approvedUpdate"]["kind"] == "reviewed-claim"
    moved = {**old}
    prepare([moved], [{**EVENT, "title": "President implements the measure"}], reviews=reviews)
    assert "approvedUpdate" not in moved


def test_same_day_feed_restamp_preserves_review_without_marking_a_correction():
    from news_evidence import review_anchor_version

    checked = deepcopy(REVIEW)
    checked["anchor"]["contentVersion"] = review_anchor_version(ROW)
    approved, blocked = decision([checked])
    first, original_event = deepcopy((ROW, EVENT))
    prepare([first], [original_event], reviews=approved, blocked=blocked)
    for date, summary, remains in (
        ("2026-12-12T07:42:00Z", "", True),
        ("2026-12-13T01:42:00Z", "", False),
        ("2026-12-12T07:42:00Z", "Vote result corrected.", False),
    ):
        row, event = deepcopy((ROW, EVENT))
        row.update(t=date, summary=summary)
        prepare([row], [event], [first], [original_event], NOW.isoformat(), approved, blocked)
        assert bool(row.get("approvedUpdate")) is remains
        assert bool(row.get("correction")) is not remains
        assert row["sourceVersion"] != first["sourceVersion"]
        if remains:
            assert event["materialRevision"] == original_event["materialRevision"]


def test_expiry_is_carried_to_archive_and_removed_at_cutoff():
    row = deepcopy(ROW)
    prepare([row], [EVENT.copy()], reviews=decision([REVIEW])[0])
    assert row["approvedUpdate"]["expiresAt"] == REVIEW["expiresAt"]
    prior = wire_archive({"items": [row]}, {}, NOW, set())
    assert prior["items"][0]["approvedUpdate"]["reviewId"] == REVIEW["id"]
    expired = wire_archive({}, prior, to_utc(REVIEW["expiresAt"]), set())
    assert "approvedUpdate" not in expired["items"][0]
    assert expired["items"][0]["url"] == URL


def test_expired_note_does_not_enter_new_draft():
    from ai_drafts import wire_note
    review = deepcopy(REVIEW)
    review["sources"][0]["url"] = URL
    row = deepcopy(ROW)
    prepare([row], [EVENT.copy()], reviews=decision([review])[0])
    assert wire_note(row, set(), NOW) == review["text"]
    assert wire_note(row, set(), to_utc(review["expiresAt"])) == ""
    row["approvedUpdate"]["expiresAt"] = "invalid"
    assert wire_note(row, set(), NOW) == ""
