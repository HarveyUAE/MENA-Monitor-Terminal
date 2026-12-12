import pytest

from editorial_gate import editorial, score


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


def test_seven_day_coverage_passes_only_when_complete():
    data = {"version": 1, "cases": accepted()}
    rows = {f"2026-12-{i}": {"topEvents": 10, "withUpdate": 8} for i in range(12, 19)}
    assert score(data, {"gate": {"complete": True}, "days": rows})["passed"]
    assert not score(data, {"gate": {"complete": False}, "days": rows})["passed"]
    rows["2026-12-12"]["withUpdate"] = 7
    assert not score(data, {"gate": {"complete": True}, "days": rows})["passed"]
