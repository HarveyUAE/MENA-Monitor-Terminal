"""Score review, as distinct from the profile reader's chronological source pool."""
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refresh_risk as risk

NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)


def report(i, title=None, **extra):
    return dict(title=title or f"Iraq government meets minister from delegation {i}",
                publishedAt=risk.iso(NOW - timedelta(minutes=i)), url=f"https://example.org/news/{i}",
                source="Wire", label="regional", severity=1, grade="B2", eventKey=f"k{i}") | extra


def choose(rows, archive=(), holds=(), events=()):
    meta = {}
    pool = risk.country_reports(dict(items=rows, events=events), dict(items=list(archive)), NOW, set(holds), meta)
    return pool["IQ"], meta["IQ"]


def test_reproducible_selection_protects_severe_official_and_omitted_channels():
    rows = [report(i) for i in range(14)]
    late = [report(15, "Iraq drone attack reported", severity=5),
            report(16, "Iraq issues new economic forecast", label="official", source="IMF", url="https://www.imf.org/news/16"),
            report(17, "Iraq halts oil exports at Basra port", source="A"),
            report(18, "Iraq oil exports continue after disruption", source="B"),
            report(19, "Iraq currency depreciates", source="C"),
            report(20, "Iraq debt rating cut", source="D")]
    result, meta = choose(rows, late)
    assert (result, meta) == choose(late[::-1], rows[::-1])
    assert (meta["eligible"], meta["selected"], meta["omitted"]) == (20, 12, 8)
    assert {r["url"] for r in late} <= {r["url"] for r in result}
    assert result[0]["severity"] == 5 and meta["official"] == 1
    assert [r["id"] for r in result] == list(range(1, 13))
    profile = risk.country_reports({"items": rows}, {"items": late}, NOW, set())
    # The weekly profile retains feed order, reserving both conflicting accounts of the export disruption.
    assert [r["url"] for r in profile["IQ"]] == [r["url"] for r in [*rows[:10], late[2], late[3]]]


def test_eligibility_precedes_diversification_and_duplicate_removal():
    rows = [report(1), report(2, eventKey="k1"), report(3, url=report(1)["url"]),
            report(4, grade="C1"), report(5, label="partisan"), report(6, digestEligible=False),
            report(7), report(8, firstSeenAt=risk.iso(NOW + timedelta(hours=1))),
            report(9), report(10, label="analysis"), report(11, publishedAt="2026-12-10T12:00:00Z"),
            report(12, publishedAt="2026-12-26T13:00:00Z"), report(13, title="Egypt issues new bonds")]
    result, meta = choose(rows, holds=[report(7)["url"]], events=[dict(key="k9", digestEligible=False)])
    assert meta["eligible"] == 1
    assert result[0]["url"] == report(1)["url"]


def test_direct_change_must_match_country_and_dimension():
    for title, allowed in [("Egypt condemns a foreign attack", False), ("Iraq debt default", False),
                           ("Egypt sovereign debt rating downgraded", True)]:
        c = dict(id="EG", credit=4, why={})
        proposed = dict(changes=dict(credit=dict(value=5, ref=1, why="Debt stress has intensified.")), note="News")
        risk.update_country(c, proposed, [dict(report(1, title), id=1, publisher="Wire", note="")],
                            "2026-12-20", "2026-12-26")
        e = c["dimensionEvidence"]["credit"]
        assert e["before"] == 4 and e["after"] == c["credit"] == (5 if allowed else 4)


COUNTRY_NAMES = {"AE": "UAE", "SA": "Saudi Arabia", "QA": "Qatar", "KW": "Kuwait", "OM": "Oman", "BH": "Bahrain", "EG": "Egypt", "IQ": "Iraq", "JO": "Jordan", "IR": "Iran", "IL": "Israel", "TR": "Turkey", "LB": "Lebanon", "SD": "Sudan", "YE": "Yemen", "SY": "Syria", "LY": "Libya", "TN": "Tunisia", "DZ": "Algeria", "MA": "Morocco"}


def batch():
    cards = [dict(id=k, name=k, why={}, **dict.fromkeys(risk.DIMS, 4)) for k in sorted(risk.COUNTRIES)]
    base = dict(countries=cards, weights=dict.fromkeys(risk.DIMS, 1/6), anchors={}, asOf="2026-12-15")
    reports = {k: [dict(report(1, COUNTRY_NAMES[k]+" currency crisis"), publisher="Wire", id=1, note="")] for k in risk.COUNTRIES}
    selection = {k: {"method": risk.SCORE_SELECTION} for k in risk.COUNTRIES}
    reply = {"countries": {k: dict(note="Hold", refs=[1], changes={}, holds=dict(fx=dict(why="Currency stable.", ref=1)))
                           for k in risk.COUNTRIES}}
    return base, reports, selection, reply


def test_general_references_cannot_replace_dimension_support():
    base, reports, selection, reply = batch()
    model = Mock()
    model.complete.return_value = json.dumps(reply), "model"
    out = risk.countries(base, reports, model, NOW, selection=selection)
    assert out["history"][-1]["dimensions"]["AE"]["fx"] == 4
    assert out["history"][-1]["weights"] == base["weights"]
    assert out["evidenceCoverage"] == dict(countriesWithReports=20, countriesWithCitations=20, cited=20, total=120)
    for k in sorted(risk.COUNTRIES)[:6]:
        reply["countries"][k]["holds"] = {}
    model.complete.return_value = json.dumps(reply), "model"
    with pytest.raises(risk.DraftError, match="Insufficient country evidence"):
        risk.countries(base, reports, model, NOW, selection=selection)


def test_partial_batch_expires_and_rechecks_current_sources_and_scores():
    base, reports, selection, reply = batch()
    model = Mock()
    model.complete.side_effect = [(json.dumps(reply), "model"), risk.NoReply("stopped")]
    with pytest.raises(risk.NoReply) as stopped:
        risk.countries(base, reports, model, NOW, selection=selection)
    kept = stopped.value.kept
    valid = lambda when: risk.country_draft_valid(kept, kept["schema"], reports, when)
    assert valid(NOW) and not valid(NOW + timedelta(hours=7)) and not valid(NOW - timedelta(hours=1))
    assert not risk.country_draft_valid(kept, {**kept["schema"], "method": "old"}, reports, NOW)
    reports["AE"] = []
    assert not valid(NOW)
    base["weights"]["credit"] = 0.8
    with pytest.raises(risk.DraftError, match="schema"):
        risk.countries(base, reports, model, NOW, kept, selection)


def test_published_score_cannot_silently_change_weight_shares():
    base, reports, selection, _ = batch()
    base["dims"] = list(risk.DIMS)
    base["weights"] = {**risk.PUBLISHED_WEIGHTS, "credit": .10, "energy": .20}
    with pytest.raises(risk.DraftError, match="schema"):
        risk.countries(base, reports, Mock(), NOW, selection=selection)


def test_merge_rejects_duplicate_wrong_model_and_invalid_first_release():
    from copy import deepcopy
    from sync_desk import merge_desk
    release, *_ = batch()
    release.update(dims=list(risk.DIMS), weights=dict(risk.PUBLISHED_WEIGHTS))
    candidate = deepcopy(release)
    candidate["asOf"] = "2026-12-25"
    desk = lambda row: {"cols": {"scorecards": [["latest", row]]}}
    prior = desk(release)
    assert merge_desk(prior, desk(candidate))["cols"]["scorecards"][0][1] == candidate
    for corrupt in (lambda c: c["countries"].append(c["countries"][0]),
                    lambda c: c["countries"][0].update(energy=0),
                    lambda c: c["countries"][0].update(credit=True),
                    lambda c: c["countries"][0].update(security=5.5),
                    lambda c: c["countries"][0].update(id="XX"),
                    lambda c: c["dims"].append("credit"),
                    lambda c: c["weights"].update(credit=.10, energy=.20),
                    lambda c: c.pop("weights")):
        bad = deepcopy(candidate)
        corrupt(bad)
        assert merge_desk(prior, desk(bad))["cols"]["scorecards"][0][1] == release
        assert merge_desk({"cols": {}}, desk(bad))["cols"]["scorecards"] == []

def test_association_cannot_move_or_substantiate_country_risk():
    row = dict(report(1, "Sudan war: Drone strikes damage Blue Nile youth centre and historic sports club"),
               id=1, publisher="Wire", note="")
    for action in ("holds", "changes"):
        card = dict(id="EG", security=5, why={})
        proposal = {"note": "Sudan", "changes": {}, action: {"security": dict(
            value=6, ref=1, why="Drone strikes threaten Egyptian security.")}}
        risk.update_country(card, proposal, [row], "2026-12-20", "2026-12-26")
        assert card["security"] == 5 and not card["evidenceCoverage"]["cited"]


def test_hold_scrubs_draft_and_recounts_global_coverage():
    from sync_desk import apply_holds
    ref = {"url": "https://example.org/report"}
    card = dict(reviewSources=[ref], dimensionEvidence={"fx": dict(status="cited", lastSource=ref)})
    scores = dict(countries=[card], evidenceCoverage={"cited": 1})
    doc = dict(cols={"scorecards": [["latest", scores]]}, reviewDrafts={"countries": [ref]})
    assert apply_holds(doc, {ref["url"]}) > 0
    assert "reviewDrafts" not in doc and scores["evidenceCoverage"]["cited"] == 0


def test_one_event_preserves_both_sides_of_export_disruption():
    rows = [report(71, "Iraq halts oil exports at Basra port", eventKey="oil"),
            report(11, "Iraq oil exports continue after disruption", eventKey="oil")]
    chosen, meta = choose([report(i) for i in range(12, 29)] + rows)
    assert {r["title"] for r in rows} <= {r["title"] for r in chosen}
    assert meta["eligible"] == 19


def test_weekly_profile_preserves_competing_export_reports_and_blocks_unqualified_conclusion():
    rows = [report(i) for i in range(1, 16)] + [
        report(18, "Iraq halts oil exports at Basra port", eventKey="basra"),
        report(17, "Iraq oil exports continue despite disruption", eventKey="basra")]
    packet = risk.country_reports({"items": rows}, {"items": []}, NOW, set())["IQ"]
    assert len(packet) == 12 and [r["title"] for r in packet[-2:]] == [r["title"] for r in rows[-2:]]
    assert not risk.supported_exposure("high: Iraq halts oil exports", [packet[-2]])
    assert not risk.supported_exposure("low: Iraq exports continue", [packet[-1]])
    assert risk.supported_exposure("high: Basra export volumes uncertain", packet[-2:])
    assert not risk.update_profile({"id": "IQ"}, {"summary": "Iraq halts oil exports", "refs": [11]}, packet, NOW, "m")


@pytest.mark.parametrize("response", [
    "Iraq denies halt to oil exports at Basra port",
    "Iraq oil exports have not stopped at Basra",
    "Iraq oil exports continue despite disruption",
])
def test_counterclaim_survives_shared_key_and_stops_stale_assertions(response):
    rows = [report(1, "Iraq halts oil exports at Basra port", eventKey="terminal"),
            report(2, response, eventKey="terminal")]
    packet = risk.country_reports({"items": rows}, {"items": []}, NOW, set())["IQ"]
    assert len(packet) == 2 and all(i["competingExportReports"] for i in packet)
    prior = {"id": "IQ", "exposure": {"hormuz": "high: Iraq halts oil exports."}}
    for claim in ("Iraq halts oil exports.", "Iraq has stopped exporting oil.", "Iraq stopped shipping crude."):
        assert not risk.update_profile(prior, {"summary": claim, "refs": [1]}, packet, NOW, "m")
        assert not risk.supported_exposure(claim, [packet[0]])
    assert risk.update_profile(prior, {"summary": "Basra volumes remain uncertain.", "refs": [1]}, packet, NOW, "m")
    assert prior["exposureEvidence"]["hormuz"]["status"] == "unavailable"
    assert "hormuz" not in prior["exposure"]


def interrupted_scores():
    base, reports, selection, reply = batch()
    ae = next(c for c in base["countries"] if c["id"] == "AE")
    ae["dimensionEvidence"] = {"credit": {"status": "withdrawn"}}
    ae["why"]["credit"] = "Source withdrawn pending review."
    ae["src"] = {"energy": "https://example.org/old"}
    reply["countries"]["AE"]["holds"]["macro"] = {"why": "Growth outlook remains uncertain."}
    model = Mock()
    model.complete.side_effect = [(json.dumps(reply), "model"), risk.NoReply("interrupted")]
    with pytest.raises(risk.NoReply) as interrupted:
        risk.countries(base, reports, model, NOW, selection=selection)
    kept = interrupted.value.kept
    assert risk.country_draft_valid(kept, kept["schema"], reports, NOW)
    return base, reports, selection, reply, kept


@pytest.mark.parametrize("field,dim,value", [
    ("supportedOn", "fx", "2099-01-01"), ("supportedOn", "fx", "2026-12-25"),
    ("reviewedOn", "fx", "2099-01-01"), ("reviewedOn", "fx", "2026-02-31"),
    ("reviewedOn", "fx", "2026-12-25"), ("reviewedOn", "fx", None),
    ("src", "fx", "https://example.org/wrong"), ("why", "fx", "Currency fell by 987654%"),
    ("why", "fx", "The government held talks."), ("status", "fx", "unknown"),
    ("status", "credit", "carried"), ("src", "credit", "https://example.org/held"),
    ("lastSource", "credit", {"url": "https://example.org/held"}),
    ("why", "energy", "A different judgment."), ("supportedOn", "energy", "2026-12-26"),
    ("lastSource", "energy", {"url": "https://example.org/swapped"}),
    ("src", "macro", "https://example.org/new"), ("why", "macro", "Growth rose by 1234%."),
])
def test_tampered_dimension_draft_restarts_all_batches(field, dim, value):
    base, reports, selection, reply, kept = interrupted_scores()
    card = kept["cards"]["AE"]["card"]
    if field in ("src", "why"):
        card[field][dim] = value
    else:
        card["dimensionEvidence"][dim][field] = value
    assert not risk.country_draft_valid(kept, kept["schema"], reports, NOW)
    model = Mock()
    model.complete.return_value = json.dumps(reply), "model"
    result = risk.countries(base, reports, model, NOW, kept, selection)
    assert model.complete.call_count == 4
    ae = next(c for c in result["countries"] if c["id"] == "AE")
    assert ae["why"]["fx"] == "Currency stable."
    assert ae["dimensionEvidence"]["credit"]["status"] == "withdrawn"


@pytest.mark.parametrize("title", ["Egypt currency crisis", "UAE hosts diplomatic talks"])
def test_selected_source_still_requires_country_and_topic_when_resuming(title):
    _, reports, _, _, kept = interrupted_scores()
    card = kept["cards"]["AE"]["card"]
    reports["AE"][0]["title"] = title
    card["reviewSources"][0]["title"] = title
    card["dimensionEvidence"]["fx"]["lastSource"]["title"] = title
    assert not risk.country_draft_valid(kept, kept["schema"], reports, NOW)


def test_valid_partial_review_reuses_only_unchanged_published_evidence():
    base, reports, selection, reply, kept = interrupted_scores()
    model = Mock()
    model.complete.return_value = json.dumps(reply), "model"
    risk.countries(base, reports, model, NOW, kept, selection)
    assert model.complete.call_count == 3
    next(c for c in base["countries"] if c["id"] == "AE")["src"].clear()
    model.complete.reset_mock()
    risk.countries(base, reports, model, NOW, kept, selection)
    assert model.complete.call_count == 4


@pytest.mark.parametrize("field,value", [
    ("note", "Currency fell by 987654%"), ("note", " "), ("note", None),
    ("up", ["Unreviewed trigger"]), ("down", ["Edited in transit"]), ("name", "Wrong country"),
])
def test_resumption_checks_summary_and_frozen_fields(field, value):
    base, reports, selection, reply, kept = interrupted_scores()
    kept["cards"]["AE"]["card"][field] = value
    model = Mock()
    model.complete.return_value = json.dumps(reply), "model"
    result = risk.countries(base, reports, model, NOW, kept, selection)
    assert model.complete.call_count == 4
    assert next(c for c in result["countries"] if c["id"] == "AE").get(field) != value

def recent_selection(rows, cutoff="2026-12-26T10:05:00Z"):
    meta = {}
    packet = risk.country_reports({"items": rows, "events": []}, {"items": []}, NOW, set(), meta,
                                  assessed_at=cutoff)
    return packet["IQ"], meta["IQ"]


def test_recent_direct_title_can_displace_an_older_same_topic_without_expanding_packet():
    rows = [report(i, "Iraq treasury bond sale " + str(i), severity=3, source="Wire")
            for i in range(120, 132)]
    rows.append(report(110, "Iraq central bank to auction new treasury bills", severity=1))
    # Ensure policy-rate diversity does not itself force the candidate into the first sample.
    for r in rows[:-1]:
        r["title"] = "Iraq central bank " + r["title"]
    initial, old = recent_selection(rows, None)
    packet, meta = recent_selection(rows)
    assert rows[-1]["url"] not in {r["url"] for r in initial}
    assert rows[-1]["url"] in {r["url"] for r in packet}
    assert [r["id"] for r in packet] == list(range(1, 13))
    assert (packet, meta) == recent_selection(rows[::-1], "2026-12-26T14:05:00+04:00")
    assert old["origins"] <= meta["origins"] and set(old["topics"]) <= set(meta["topics"])
    assert meta["omitted"] == 1
    for invalid in ["invalid", "2026-12-26", "2099-01-01T00:00:00Z", "2026-12-26T10:10:00Z"]:
        assert recent_selection(rows, invalid)[0] == initial


@pytest.mark.parametrize("mode", ["official", "severe", "origins", "ceremonial", "withdrawn"])
def test_recent_pass_preserves_protected_evidence(mode):
    rows = [report(i, "Iraq government statement " + str(i), severity=3) for i in range(120, 132)]
    new = report(110, "Iraq cabinet reshuffle announced")
    if mode == "official":
        new["source"] = "IMF"  # same origin so the diversity pass cannot select it first
        for r in rows:
            r.update(label="official", source="IMF", url=r["url"].replace("example.org", "www.imf.org"))
    if mode == "severe":
        for r in rows:
            r["severity"] = 4
    if mode == "origins":
        for i,r in enumerate(rows):
            r["source"] = "Wire" + str(i)
        # A swap must remove the only representative of a distinct topic or lose an origin.
        rows[0]["title"] += " on sanctions"
        new["source"] = "Wire0"
    if mode == "ceremonial":
        new["title"] = "Iraq president sends Christmas greetings"
    if mode == "withdrawn":
        new["digestEligible"] = False
    prior, _ = recent_selection(rows+[new], None)
    assert new["url"] not in {r["url"] for r in prior}
    assert recent_selection(rows+[new])[0] == prior
