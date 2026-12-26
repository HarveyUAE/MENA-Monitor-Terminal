import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from refresh_risk import update_country
from sync_desk import apply_holds

ROW = dict(id=1, url="https://example.org/fx", title="Currency holds", publisher="Wire",
           publishedAt="2026-12-10T20:00:00Z", note="")
OPINION = dict(note="Currency steady.", refs=[1], changes={})


def review(card, holds, day="2026-12-14"):
    update_country(card, {**OPINION, "holds": holds}, [ROW], "2026-12-01", day)
    return card["dimensionEvidence"]


def withdraw(card):
    doc = {"cols": {"scorecards": [["latest", {"countries": [card]}]]}}
    apply_holds(doc, {ROW["url"]})
    assert ROW["url"] not in json.dumps(doc)


def test_uncited_holds_keep_historical_support_without_counting_it_again():
    card = {"fx": 2, "why": {}, "confidence": "moderate"}
    evidence = review(card, {"fx": {"why": "Currency steady.", "ref": 1}})
    assert card["evidenceCoverage"] == {"cited": 1, "total": 6}
    assert evidence["fx"]["supportedOn"] == "2026-12-10"
    evidence = review(card, {"fx": {"why": "No change."}}, "2026-12-19")
    assert "confidence" not in card
    assert card["evidenceCoverage"]["cited"] == 0 and "fx" not in card["src"]
    assert evidence["fx"]["reviewedOn"] == "2026-12-19"
    assert evidence["fx"]["status"] == "uncited"
    assert card["basisDates"]["fx"] == evidence["fx"]["supportedOn"] == "2026-12-10"
    assert evidence["fx"]["lastSource"]["url"] == ROW["url"]
    withdraw(card)
    assert "supportedOn" not in evidence["fx"] and card["why"]["fx"] == "No change."


def test_legacy_dates_are_never_mistaken_for_publication_dates():
    card = {"fx": 2, "why": {}, "src": {"fx": ROW["url"], "credit": "https://example.org/legacy"},
            "basisDates": {"fx": "2026-12-12", "credit": "2026-12-12"}, "reviewSources": [ROW]}
    evidence = review(card, {})
    assert evidence["fx"]["status"] == "carried"
    assert evidence["fx"]["supportedOn"] == "2026-12-10"
    assert "supportedOn" not in evidence["credit"]
    assert "supportedOn" not in evidence["macro"]
    assert card["evidenceCoverage"]["cited"] == 0


def test_changed_dimension_loses_coverage_when_source_withdrawn():
    card = {"fx": 2, "why": {}}
    update_country(card, {**OPINION, "changes": {"fx": {"value": 3, "ref": 1, "why": "Exposure persists."}}},
                   [ROW], "2026-12-01", "2026-12-14")
    assert card["evidenceCoverage"]["cited"] == 1
    withdraw(card)
    assert card["dimensionEvidence"]["fx"]["status"] == "withdrawn"
    assert card["evidenceCoverage"]["cited"] == 0
