from datetime import datetime, timedelta, timezone

import pytest

from editorial_gate import editorial, score
from evidence_quality import DUBAI, INTERVAL, OBSERVATIONS_PER_DAY, record_day, score_window


def accepted(n=100):
    return [{"revision": str(i), "reviewed": True, "outcome": "published",
             "clauses": [{"support": "supported", "citations": [True]}]} for i in range(n)]


def test_headline_checks_do_not_pad_clause_support():
    cases = accepted(1) + [{"revision": "headline", "reviewed": True, "outcome": "headline-only",
                             "falseOmission": True}]
    result = editorial(cases)
    assert result["clausesReviewed"] == 1
    assert result["falseOmissions"] == 1
    assert not result["passed"]


def test_support_floor_and_critical_flags():
    cases = accepted()
    for row in cases[:2]:
        row["clauses"][0]["support"] = "uncertain"
    assert editorial(cases)["passed"]
    cases[2]["clauses"][0]["support"] = "unsupported"
    assert not editorial(cases)["passed"]
    cases = accepted()
    cases[0]["critical"] = ["wrong-legal-stage"]
    assert not editorial(cases)["passed"]


def test_exact_citation_resolution_and_unique_cases():
    cases = accepted()
    cases[0]["clauses"][0]["citations"] = [True, False]
    assert not editorial(cases)["passed"]
    with pytest.raises(ValueError, match="duplicate"):
        editorial([cases[0], cases[0]])


def reading(stamp, with_update):
    return {"checkedAt": stamp.isoformat(), "lastSuccessfulCheck": stamp.isoformat(),
            "newsEvidenceSchema": 2, "events": [{"key": str(i)} for i in range(10)],
            "items": [{"eventKey": str(i), "sourceVersion": str(i),
                       "approvedUpdate": {"sourceVersion": str(i)}} for i in range(with_update)]}


def test_a_strong_opening_cannot_mask_low_latest_and_minimum():
    stamp = datetime(2026, 12, 12, 7, 47, tzinfo=timezone.utc)
    ledger = {}
    for i, count in enumerate((10, 4, 6)):
        ledger = record_day(ledger, reading(stamp + i * INTERVAL, count))
    day = ledger["gate"]["daily"]["2026-12-12"]
    assert day["latest"]["withUpdate"] == 6 and day["latest"]["topEvents"] == 10
    assert day["lowest"]["withUpdate"] == 4 and day["lowest"]["topEvents"] == 10
    assert day["sampleCount"] == 3 and day["observationsMeetingTarget"] == 1
    assert day["missingObservations"] + day["pendingObservations"] + 3 == OBSERVATIONS_PER_DAY
    assert not day["meetsTarget"]
    next_day = score_window(ledger["days"], stamp + timedelta(days=1))
    assert next_day["accruedDays"] == 1 and next_day["pendingDays"] == 6
    assert not next_day["daily"]["2026-12-12"]["meetsTarget"]


def test_seven_day_coverage_counts_scheduled_slots_and_requires_accrued_days():
    results = {"version": 1, "cases": accepted()}
    start = datetime(2026, 12, 12, tzinfo=DUBAI)
    close = start + timedelta(days=7)
    days = {}
    for day_index in range(7):
        day = start + timedelta(days=day_index)
        daily_readings = {}
        for slot in range(77):
            stamp = (day + slot * INTERVAL).isoformat()
            daily_readings[stamp] = {"checkedAt": stamp, "topEvents": 10, "withUpdate": 8}
        days[day.date().isoformat()] = {"readings": daily_readings}
    assert not score(results, {"version": 1, "gate": {"complete": True}, "days": days})["passed"]
    assert not score(results, {"version": 2, "gate": score_window(days, close - INTERVAL)})["passed"]
    assert score(results, {"version": 2, "gate": score_window(days, close)})["passed"]
    last_day = days["2026-12-18"]["readings"]
    for _ in range(2):
        last_day.popitem()
    gate = score_window(days, close)
    assert gate["complete"] and not gate["passed"]
    assert len(gate["daily"]) == 7 and gate["daysMeetingTarget"] == 6
    assert gate["daily"]["2026-12-18"]["missingObservations"] == 21
    assert not score(results, {"version": 2, "gate": gate})["passed"]
