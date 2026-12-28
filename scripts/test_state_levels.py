"""One scale for the map and the theatres: countries are rated on the theatre criteria and theatres follow them."""
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

import refresh_risk as risk
import theatre_levels as levels

NOW = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)


def feed(*rows):
    return {"items": [{"title": title, "url": f"https://example.org/{n}", "source": "Reuters", "t": risk.iso(NOW - timedelta(days=age)),
                       "grade": "B2", "label": "global", "theatre": theatre, "severity": 4} for n, (title, theatre, age) in enumerate(rows)]}


def test_each_country_gets_reports_on_its_own_soil():
    rows = levels.gather_evidence(feed(
        ("Two killed by missile debris in Riyadh", "gulf", 1), ("Kuwait air defences intercept drones", "gulf", 2),
        ("Tanker hit by projectile off Oman in Gulf of Oman", "hormuz", 1), ("Air strike kills eleven in Taiz market, Yemen", "redsea", 1),
    ), {}, {}, frozenset(), NOW, None, True)
    titles = {key: [r["title"] for r in rows[key]] for key in levels.STATE_IDS}
    assert "Riyadh" in titles["SA"][0] and "Kuwait" in titles["KW"][0] and "Taiz" in titles["YE"][0]
    assert not titles["OM"], "a ship hit at sea is not an attack on Oman"
    ids = [r["id"] for bucket in rows.values() for r in bucket]
    assert len(ids) == len(set(ids))
    assert set(levels.gather_evidence(feed(), {}, {}, frozenset(), NOW)) == set(levels.THEATRE_IDS), "other reviews are unchanged"


def test_a_theatre_takes_its_worst_country():
    theatres = {"gulf": {"level": 5}, "redsea": {"level": 3}, "iran": {"level": 4}}
    levels.roll_up(theatres, {"SA": {"level": 4}, "KW": {"level": 4}, "OM": {"level": 2}, "YE": {"level": 5}})
    assert (theatres["gulf"]["level"], theatres["gulf"]["drivers"]) == (4, ["SA", "KW"])
    assert (theatres["redsea"]["level"], theatres["redsea"]["drivers"]) == (5, ["YE"])
    assert theatres["iran"] == {"level": 4}


def test_red_sea_keeps_its_own_level_when_the_strait_is_worse():
    theatres = {"redsea": {"level": 5}}
    levels.roll_up(theatres, {"YE": {"level": 4}})
    assert (theatres["redsea"]["level"], theatres["redsea"]["drivers"]) == (5, [])


def rows(key, start, severity=4):
    return [{"id": start + n, "title": f"{('Missile strike', 'Drones intercepted', 'Power station burns')[n]} in {key}", "url": f"https://example.org/{key}{n}", "publisher": "Reuters", "origin": o, "note": "",
             "publishedAt": risk.iso(NOW - timedelta(days=n)), "grade": "B2", "label": "global", "severity": severity} for n, o in enumerate(("Reuters", "AP", "BBC"))]


def review(old=None, skip=(), quiet=()):
    evidence = {key: rows(key, 1 + 10 * n, 2 if key in quiet else 4) for n, key in enumerate(levels.STATE_IDS)}
    reply = {key: {"level": 5, "criterion": "Strikes on most days", "refs": [r["id"] for r in evidence[key]]}
             for key in levels.STATE_IDS if key not in (*skip, *quiet)}
    model = Mock()
    model.complete.return_value = json.dumps({"theatres": reply}), "test"
    return risk.state_levels({"states": old or {}}, evidence, model, NOW, [], {})


def test_levels_changes_and_quiet_countries(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    out = review({"SA": {"level": 4, "lastMet": {}}, "KW": {"level": 5, "prev": 3, "changedAt": "2026-12-20T00:00:00Z"}}, skip=("AE",), quiet=("BH",))
    assert (out["SA"]["level"], out["SA"]["prev"], out["SA"]["changedAt"], out["SA"]["trend"]) == (5, 4, risk.iso(NOW), "up")
    assert (out["KW"]["prev"], out["KW"]["changedAt"], out["KW"]["trend"]) == (3, "2026-12-20T00:00:00Z", "flat")
    assert out["BH"]["level"] == 1
    assert "AE" not in out, "serious reports and no rating is not calm"


def test_too_few_ratings_keep_the_prior_review(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    with pytest.raises(risk.DraftError):
        review(skip=("AE", "QA", "OM"))
