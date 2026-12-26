from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refresh_risk as risk
import scenario_shadow as shadow
from sync_desk import apply_holds

NOW = datetime(2026, 12, 24, tzinfo=timezone.utc)
SCEN = {"method": "Cases are conditional on the Iran set's current base case.",
        "resolution": {"date": "2027-02-28", "criteria": {"a": "Seven days of closure", "b": "Open"},
                       "precedence": "Check closure first"},
        "cases": [{"id": "a", "prob": 50, "signposts": [{"status": "watch", "text": "Port reopens"}]},
                  {"id": "b", "prob": 50}]}
PARENT = {"iran": {"resolution": {"date": "2027-02-28", "criteria": {"base": "Restrictions persist"},
                                   "precedence": "Check armed escalation before stalemate"}}}
REPORTS = {i: {"id": i, "publisher": "Reuters", "title": "Port reopens", "note": "Traffic resumes",
               "publishedAt": risk.iso(NOW), "url": f"https://example.org/{i}", "grade": "A1", "label": ""}
           for i in range(1, 6)}


def draft():
    return {"cases": {"a": {"prob": 49, "refs": [1, 2, 3, 4], "note": "Port reopens"},
                      "b": {"prob": 51, "refs": [5], "note": "Traffic resumes"}},
            "signposts": [{"case": "a", "n": 1, "status": "seen", "refs": [5], "direction": "weakens"}]}


def publish(scen, result, parent=PARENT):
    review = {"method": 1, "generatedAt": risk.iso(NOW), "sets": {"redsea": result}}
    return risk.scenarios([["redsea", scen], *parent.items()], review, NOW)[0][1]


def test_prompts_and_review_are_bound_to_resolution():
    scen = deepcopy(SCEN)
    for prompt in [shadow.build_prompt("redsea", scen, [], PARENT), risk.scenario_text_prompt(scen, [], PARENT)]:
        for field in ["Restrictions persist", "Check armed escalation before stalemate", "Seven days of closure", "Check closure first", "2027-02-28", '"set": "iran"', '"outcome": "base"']:
            assert field in prompt
    result = shadow.review(scen, draft(), REPORTS, PARENT)
    scen["resolution"]["criteria"]["a"] = "Two days of closure"
    with pytest.raises(risk.DraftError):
        publish(scen, result)


def test_preserve_sources_by_move_and_honor_withdrawals():
    scen = publish(SCEN, shadow.review(SCEN, draft(), REPORTS, PARENT))
    assert scen["resolution"]["condition"] == {"set": "iran", "outcome": "base"}
    assert scen["cases"][0]["signposts"][0]["direction"] == "weakens"
    log = scen["changes"][-1]
    assert len(log["src"]) == 5
    assert log["moves"][1] == {"id": "b", "before": 50, "after": 51, "note": "Traffic resumes",
                              "src": [REPORTS[5]["url"]]}
    apply_holds({"cols": {"scenarios": [["redsea", scen]]}}, {REPORTS[4]["url"]})
    assert len(log["src"]) == 4 and len(log["moves"][0]["src"]) == 3


def test_invalid_direction_and_unsupported_change():
    proposal = draft()
    proposal["signposts"][0]["direction"] = "maybe"
    assert shadow.review(SCEN, proposal, REPORTS, PARENT)["signposts"][0]["direction"] == "unclear"
    proposal["cases"]["b"]["refs"] = []
    assert shadow.review(SCEN, proposal, REPORTS, PARENT)["proposed"] is None

def test_changed_or_missing_parent_blocks_publication():
    result = shadow.review(SCEN, draft(), REPORTS, PARENT)
    parent = deepcopy(PARENT)
    parent["iran"]["resolution"]["criteria"]["base"] = "Restrictions lifted"
    for sets in [parent, {}]:
        with pytest.raises(risk.DraftError):
            publish(SCEN, result, sets)
