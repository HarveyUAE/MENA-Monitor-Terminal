"""An extra publisher is not automatically another reporting origin."""
from datetime import datetime, timezone
from itertools import permutations

import fetch_feeds as f
from digest_quality import independent_sources
from news_index import confirmation_eligible
from theatre_levels import evidence_ok, supported

NOW = datetime(2026, 12, 27, 14, tzinfo=timezone.utc)
TITLE = "Two tankers burn near Strait of Hormuz"
SHORT = "Iran says two tankers are on fire"
LONG = "Fire swept through the engine room on Sunday as rescue crews worked for hours to evacuate sailors from the vessel."


def report(source, title=TITLE, summary="", **extra):
    return dict({"source":source, "title":title, "summary":summary, "t":f.iso(NOW), "_ts":NOW,
                 "url":"https://example.org/" + source, "eventKey":"k", "grade":"B2",
                 "label":"regional", "theatre":"hormuz", "severity":3, "tag":"Shipping"}, **extra)


def event(*rows):
    result, = f.build_events([{"members":list(rows), "identity":None}], NOW)
    counted = [r for r in rows if r.get("evidenceRole") == "counted"]
    assert len(counted) == result["evidence"]["independentCount"]
    assert all(confirmation_eligible(r) == (r in counted) for r in rows)
    return result


def test_mixed_excerpts_and_reprints_do_not_multiply_coverage():
    for summaries in [(SHORT, SHORT), ("", SHORT), ("", LONG), (SHORT, LONG)]:
        rows = [report(str(i), summary=text) for i, text in enumerate(summaries)]
        e = event(*rows)
        assert e["evidence"]["independentCount"] == 1
        assert e["evidence"]["status"] != "confirmed"
        assert not any(s["kind"] == "confirmation" for s in e["timeline"])
        assert {r["evidenceRole"] for r in rows} == {"counted", "shared"}
    assert len(independent_sources([report("a", summary=LONG), report("b", "Engine room gutted by fire", LONG)])) == 1


def test_distinct_articles_do_not_become_a_third_source_through_a_republisher():
    rows = [report("AP News"), report("Reuters", "Two vessels in flames at Hormuz"),
            report("Host"), report("Host", "Two vessels in flames at Hormuz")]
    for ordered in permutations(rows):
        assert set(independent_sources(ordered)) == {"Associated Press", "Reuters"}
    assert len(independent_sources(rows + [report("Host", "Rescuers describe fire damage in engine room")])) == 3


def test_independence_gate_also_applies_to_risk_levels():
    rows = [dict(title=TITLE, grade="C3", note=SHORT, origin=o, publishedAt=f"2026-12-2{i}T00:00:00Z")
            for i, o in enumerate(("Daily One", "Daily Two"))]
    assert not evidence_ok(rows)
    assert supported(4, rows) < 4
    rows[1]["title"] = "Fire engulfs vessels near Hormuz"
    assert not evidence_ok(rows)
    rows[1]["note"] = "Our correspondent witnessed evacuation by local rescue vessels."
    assert evidence_ok(rows) and supported(4, rows) == 4


def test_public_record_and_secondary_coverage_are_not_independent_newspapers():
    notice = report("UKMTO", label="official", url="https://www.ukmto.org/notice")
    e = event(notice)
    assert e["evidence"]["official"] and not e["evidence"]["independentCount"]
    assert notice["evidenceRole"] == "official"
    lead = report("BBC News", "Turkey protects Hamas chief, Palestinian official tells BBC", grade="A1")
    other = report("Local", "Turkey protects Hamas chief from Israeli attack - report")
    proof = event(lead, other)["evidence"]
    assert proof["speaker"] == "Palestinian official" and proof["status"] == "attributed"
    assert proof["confirmers"] == ["BBC News"] and other["evidenceRole"] == "secondary"


def test_compound_casualty_headline_cannot_borrow_support_for_every_figure():
    lead = report("Daily", "Three Indian sailors injured and two missing after attack on tanker off Oman", grade="A1")
    other = report("Weekly", "Two Indian crew missing after tankers struck off Oman coast")
    proof = event(lead, other)["evidence"]
    assert proof["status"] == "reported"
    assert proof["unverifiedFigures"] == ["injured"]
    assert not f.unsupported_counts(lead, [lead, other, report("Wire", "Tanker attack leaves three injured and two missing off Oman")])


def test_named_account_in_lead_excerpt_limits_confirmation():
    lead = report("Daily", "Coalition downs two drones in Saudi Arabia",
                  "The Saudi-led coalition says it destroyed two drones over western Saudi Arabia.", grade="A1")
    other = report("Weekly", "Saudi Arabia intercepts two Houthi drones over western region")
    proof = event(lead, other)["evidence"]
    assert proof["status"] == "attributed" and proof["speaker"] == "Saudi-led coalition"


def test_an_agency_citation_is_neither_a_byline_nor_a_second_origin():
    from digest_quality import secondary_report
    original = report("AFP", "Sudan goldmine collapse kills 43 in East Nile", grade="A2")
    citation = report("Arab News (via Google News)", "43 dead in Sudan goldmine collapse: witnesses to AFP")
    proof = event(original, citation)["evidence"]
    assert proof["status"] != "confirmed" and proof["confirmers"] == ["AFP"]
    assert citation["evidenceRole"] == "secondary"
    for title in ("Gold mine collapse kills 43 according to Associated Press",
                  "Sudan mine shuts after collapse, Reuters reveals",
                  "43 dead in gold mine, judicial source to AFP"):
        assert secondary_report(report("Daily", title))
    assert not secondary_report(report("AP News", "Survivors tell AP what happened"))


def test_matching_short_excerpts_under_different_titles_do_not_confirm_an_account():
    a = report("One", summary=SHORT)
    b = report("Two", "Two oil tankers on fire near Hormuz", SHORT)
    proof = event(a, b)["evidence"]
    assert proof["independentCount"] == 1
    assert proof["status"] != "confirmed"
    assert not evidence_ok([dict(origin="A", publisher="The Spectator Index (via Google News)",
                                 grade="A2", label="aggregator", title=TITLE)])


def test_shared_reporting_does_not_issue_a_confirmation_alert():
    from news_evidence import prepare
    first = report("One", summary=SHORT)
    before = event(first)
    prepare([first], [before], checked_at=f.iso(NOW))
    now = [dict(first), report("Two", "Two oil tankers on fire near Hormuz", SHORT)]
    after = event(*now)
    prepare(now, [after], [first], [before], "2026-12-27T15:00:00Z")
    assert not any(c["kind"] == "confirmation" for c in after.get("changeLog", []))
