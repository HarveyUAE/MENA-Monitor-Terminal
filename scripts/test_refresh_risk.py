import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refresh_risk as risk
from sync_desk import apply_holds, merge_desk

NOW = datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
OLD = "2026-11-27"
ROW = dict(title="Reports of attacks in Iran", url="https://example.com/report", id=1, grade="A1", label="",
           publishedAt=risk.iso(NOW), publisher="Reuters", origin="Reuters", note="Air strikes reported")


def fixture(tmp_path, monkeypatch):
    snap = dict(updated=OLD, theatres={k: dict(level=3) for k in risk.levels.THEATRE_IDS})
    cards = [dict(id=k, name=k, why={}, **dict.fromkeys(risk.DIMS, 4)) for k in sorted(risk.COUNTRIES)]
    score = dict(asOf=OLD, countries=cards, anchors={}, weights=dict.fromkeys(risk.DIMS, 1/6))
    doc = dict(cols=dict(snapshot=[["latest", snap]], scorecards=[["latest", score]]))
    for name, obj in [('desk', doc), ('feed', dict(lastSuccessfulCheck=risk.iso(NOW))),
                      ('wire-archive', {}), ('situation', {})]:
        (tmp_path / (name+'.json')).write_text(json.dumps(obj))
    monkeypatch.setattr(risk.levels, 'gather_evidence', lambda *args: dict.fromkeys(snap["theatres"], [ROW]))
    monkeypatch.setattr(risk, 'country_reports', lambda *args: dict.fromkeys(risk.COUNTRIES, [ROW]))
    reply = dict(theatres=dict.fromkeys(snap["theatres"], dict(level=4, criterion="Attack", refs=[1])),
                 countries=dict.fromkeys(risk.COUNTRIES, dict(note="Hold", refs=[1], changes={})))
    return reply


def test_clocks_and_retry(tmp_path, monkeypatch):
    reply = fixture(tmp_path, monkeypatch)
    del reply["countries"]["AE"]
    model = Mock()
    model.complete.return_value = json.dumps(reply), "test"
    with pytest.raises(risk.DraftError, match="countries"):
        risk.refresh(tmp_path, model, NOW, set())
    read = lambda: json.loads((tmp_path / 'desk.json').read_text())
    snap = risk.levels.snapshot_of(read())
    assert snap['updated'] == OLD
    assert snap['levelsAssessedAt'] == snap['theatres']['iran']['changedAt'] == risk.iso(NOW)
    assert read()['cols']['scorecards'][0][1]['asOf'] == OLD
    reply["countries"]["AE"] = dict(note="Hold", refs=[], changes={})
    model.complete.return_value = json.dumps(reply), "test"
    model.reset_mock()
    risk.refresh(tmp_path, model, NOW, set())
    scores = read()['cols']['scorecards'][0][1]
    assert scores['asOf'] == risk.iso(NOW)
    assert scores['countries'][0]['basisDates']['energy'] == OLD
    assert scores['countries'][0]['confidence'] == "low"
    assert model.complete.call_count == 4
    risk.refresh(tmp_path, model, NOW + timedelta(minutes=30), set())
    assert model.complete.call_count == 4
    with pytest.raises(risk.DraftError, match="stale"):
        risk.refresh(tmp_path, model, NOW + timedelta(days=7), set())
    incoming = dict(asOf="2026-12-20", cols=dict(snapshot=[["latest", dict(updated="2026-12-19")]]))
    merged = merge_desk(read(), incoming)
    assert risk.levels.snapshot_of(merged)['levelsAssessedAt'] == risk.iso(NOW)
    assert risk.levels.snapshot_of(merged)['updated'] == "2026-12-19"


def test_moves_require_valid_citations_and_bounded_steps():
    card = dict(energy=4, why={})
    for value, ref, why in [(6, 1, "Supply"), (5, 9, "Supply"), (5, 1, "Lost 700 ships"), (5, 1, "Supply")]:
        risk.update_country(card, dict(note="Review", refs=[], changes=dict(
            energy=dict(value=value, ref=ref, why=why))), [ROW], OLD)
        assert card['energy'] == (5 if (value, ref, why) == (5, 1, "Supply") else 4)
    assert card['basisDates']['energy'] == '2026-12-20'
    doc = dict(cols=dict(scorecards=[["latest", dict(countries=[card])]]))
    assert apply_holds(doc, {ROW["url"]}) == 2
    assert ROW["url"] not in json.dumps(card)


def test_empty_evidence_does_not_reset_clock(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    model = Mock()
    model.complete.return_value = json.dumps(dict(theatres=dict.fromkeys(
        risk.levels.THEATRE_IDS, dict(level=5, refs=[99], criterion="Claim")))), "test"
    path = tmp_path / 'desk.json'
    old = path.read_bytes()
    with pytest.raises(risk.DraftError, match="regional, countries"):
        risk.refresh(tmp_path, model, NOW, set())
    assert path.read_bytes() == old


def scenario_set(**extra):
    return dict(asOf="19 Dec 2026", method="Desk assessment by Claude from the cited sources; probabilities are "
                "judgments. Cases are conditional on the Iran set's current base case.",
                review=dict(by="Desk (Claude)"), currentState="Old state.",
                history=[dict(d="2026-12-19", p=dict(base=46, esc=38, settle=16))],
                changes=[dict(d="2026-12-19", text="No change.")],
                cases=[dict(id="base", name="Armed stalemate", prob=46, signposts=[dict(text="Talks", status="watch")]),
                       dict(id="esc", name="Escalation", prob=38), dict(id="settle", name="Settlement", prob=16)], **extra)


def scenario_review(made=NOW - timedelta(hours=1), published=None, proposed=None, **extra):
    ref = dict(title="Report", url="https://example.com/r", publisher="Reuters", publishedAt=risk.iso(NOW))
    return dict(method=1, generatedAt=risk.iso(made), model="google/gemini-flash-latest", sets=dict(iran=dict(
        published=published or dict(base=46, esc=38, settle=16), proposed=proposed or dict(base=43, esc=41, settle=16),
        cases=dict(esc=dict(note="Reuters reports strikes spread.", refs=[ref])),
        signposts=[dict(case="base", n=1, proposed="seen", refs=[ref])],
        state=dict(text="Strikes spread to Basra.", refs=[ref]), **extra)))


def test_scenario_review_publishes_gemini_odds():
    rows = [["iran", scenario_set()]]
    out = risk.scenarios(rows, scenario_review(), NOW)
    scen = out[0][1]
    assert [c["prob"] for c in scen["cases"]] == [43, 41, 16]
    assert [c["trend"] for c in scen["cases"]] == ["down", "up", "flat"]
    assert scen["cases"][0]["signposts"][0]["status"] == "seen"
    assert scen["changes"][-1]["text"].startswith("Armed stalemate 46\u219243; Escalation 38\u219241; Settlement unchanged at 16.")
    assert "Reuters reports strikes spread." in scen["changes"][-1]["text"]
    assert scen["history"][-1] == dict(d="2026-12-20", p=dict(base=43, esc=41, settle=16))
    assert scen["currentState"] == "Strikes spread to Basra."
    assert "Claude" not in scen["method"] and "conditional on the Iran set" in scen["method"]
    assert scen["review"]["by"].startswith("google/") and scen["asOf"] == "20 Dec 2026"
    assert rows[0][1]["cases"][0]["prob"] == 46                      # pure: input untouched
    again = risk.scenarios(out, scenario_review(published=dict(base=43, esc=41, settle=16),
                                               proposed=dict(base=43, esc=41, settle=16)), NOW)
    assert len(again[0][1]["history"]) == 2 and again[0][1]["changes"][-1]["text"].startswith("No change (43/41/16)")


def test_scenario_review_needs_a_fresh_matching_result():
    rows = [["iran", scenario_set()]]
    with pytest.raises(risk.DraftError):
        risk.scenarios(rows, scenario_review(made=NOW - timedelta(hours=9)), NOW)
    with pytest.raises(risk.DraftError):                              # made against other published odds
        risk.scenarios(rows, scenario_review(published=dict(base=50, esc=34, settle=16)), NOW)
    with pytest.raises(risk.DraftError):                              # rules failed in the review
        risk.scenarios(rows, scenario_review(proposed=None) | dict(sets=dict(iran=dict(proposed=None))), NOW)


def test_refresh_publishes_scenarios_daily(tmp_path, monkeypatch):
    reply = fixture(tmp_path, monkeypatch)
    doc = json.loads((tmp_path / 'desk.json').read_text())
    doc["cols"]["scenarios"] = [["iran", scenario_set()]]
    (tmp_path / 'desk.json').write_text(json.dumps(doc))
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps(scenario_review()))
    model = Mock()
    model.complete.return_value = json.dumps(reply), "test"
    risk.refresh(tmp_path, model, NOW, set())
    read = lambda: json.loads((tmp_path / 'desk.json').read_text())['cols']['scenarios'][0][1]
    assert read()["cases"][0]["prob"] == 43 and read()["assessedAt"] == risk.iso(NOW)
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps(scenario_review(
        made=NOW + timedelta(hours=5), published=dict(base=43, esc=41, settle=16), proposed=dict(base=40, esc=44, settle=16))))
    fresh = lambda at: (tmp_path / 'feed.json').write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(at))))
    fresh(NOW + timedelta(hours=6))
    risk.refresh(tmp_path, model, NOW + timedelta(hours=6), set())
    assert read()["cases"][0]["prob"] == 43                           # once a day
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps({}))
    fresh(NOW + timedelta(days=1))
    risk.refresh(tmp_path, model, NOW + timedelta(days=1), set())    # no usable review is not a failure
    assert read()["cases"][0]["prob"] == 43
