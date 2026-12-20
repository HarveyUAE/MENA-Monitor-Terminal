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
