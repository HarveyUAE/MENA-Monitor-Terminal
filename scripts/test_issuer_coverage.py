import json
import sys
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import issuer_coverage as metric
import financial_records as f
import refresh_risk as risk
from test_financial_records import NOW, fetch, BH_URL


def baseline():
    return dict(asOf=f.iso(NOW), countries=[dict(id=country) for country in sorted(risk.COUNTRIES)])


def test_coverage_requires_a_verified_dimension_citation():
    doc = f.collect({}, NOW, set(), fetch)
    score = baseline()
    bh = next(c for c in score["countries"] if c["id"] == "BH")
    packets = risk.country_reports(dict(items=list(f.reports(doc, NOW, set()))), dict(items=[]), NOW, set(), {})
    report = packets["BH"][0]
    ref = risk.source(report)
    assert ref["issuerId"] == "bh"
    bh.update(reviewSources=[ref], src={"credit": BH_URL})
    result = metric.build(doc, score, {}, NOW, set())
    assert result["history"][0]["unknown"] == 120
    assert result["cells"]["BH"]["eligible"] == ["credit"]
    assert not result["cells"]["BH"]["cited"]
    entry = dict(status="cited", lastSource=ref, reviewedOn=f.iso(NOW)[:10], supportedOn=ref["publishedAt"][:10])
    bh.update(dimensionEvidence={"credit": entry}, reviewSources=[])

    def cited(holds=set()):
        return metric.build(doc, score, {}, NOW, holds)["cells"]["BH"]["cited"]

    assert cited() == ["credit"]
    assert not cited({BH_URL})
    for field, value in (("issuerId", "kw"), ("issuerDimension", "macro"), ("publisher", "Wire"),
                         ("url", BH_URL + "spoof"), ("title", "Bahrain · Ratings firm raises outlook")):
        entry["lastSource"] = dict(ref, **{field: value})
        assert not cited()
    entry["lastSource"] = ref
    for state in ("carried", "withdrawn", "uncited"):
        entry["status"] = state
        assert not cited()


def test_daily_metrics_never_invent_outage_days_or_keep_raw_evidence():
    doc = f.collect({}, NOW, set(), fetch)
    first = metric.build(doc, baseline(), {}, NOW, set())
    same = metric.build(doc, baseline(), first, NOW + timedelta(minutes=1), {BH_URL})
    assert len(same["history"]) == 1
    assert same["history"][0]["eligible"] == 0
    assert "https://" not in json.dumps(same)
    assert len(metric.build(doc, baseline(), same, NOW + timedelta(hours=15), set())["history"]) == 2
    with pytest.raises(ValueError):
        metric.build(doc, baseline(), first, NOW + timedelta(hours=25), set())
    with pytest.raises(ValueError):
        metric.build(doc, dict(baseline(), countries=[]), first, NOW, set())


def test_issuer_registry_covers_every_country_and_matches_reader():
    page = (f.PATH.parents[1] / "index.html").read_text()
    assert set(f.COUNTRY) == risk.COUNTRIES == {s.country for s in f.SOURCES.values()}
    for key, module in f.ADAPTERS.items():
        spec = f.SOURCES[key]
        assert json.dumps(key) + ':["' + spec.publisher + '","' + spec.prefix[8:] + '"' in page
        assert module.LINKS[spec.country][1] in page


def test_bdl_circular_uses_exact_record_and_never_the_related_decision():
    body = b"""<tr><td class='circular-date'>15/12/2026</td><td class='circular-number'>13957</td>
    <td class='circular-number'>789</td><td class='circular-title'>Electronic Settlement of Fresh Funds</td>
    <td><a href='intermediatecirc_detail.php?id=12444&amp;langid=EN' class='doc-link doc-link-view'>View</a>
    <a href='basiccircular_detail.php?id=7254&amp;langid=EN' class='related-decision-link'>13548</a></td></tr>"""
    doc = f.collect({}, NOW, set(), lambda url: body if url == f.SOURCES["lb"].url else fetch(url))
    record, = [r for r in doc["records"] if r["sourceId"] == "lb"]
    assert record["url"].endswith("id=12444&langid=EN")
    assert not f.issuer_dimension("lb", record)
    record["url"] += "&redirect=bad"
    assert not any(f.cached(doc, "lb", NOW))


def test_short_draft_crossing_midnight_keeps_only_current_evidence():
    doc = f.collect({}, NOW, set(), fetch)
    row = risk.country_reports(dict(items=list(f.reports(doc, NOW, set()))), dict(items=[]), NOW, set(), {})["BH"][0]
    ref = risk.source(row)
    entry = dict(status="cited", lastSource=ref, reviewedOn="2026-12-26", supportedOn="2026-12-21")
    card = dict(id="BH", src={"credit": BH_URL}, dimensionEvidence={"credit": entry})
    midnight = NOW.replace(hour=1)
    assert metric.cited(card, "credit", midnight, set())
    assert not metric.cited(card, "credit", NOW, set())
    entry["supportedOn"] = ref["publishedAt"] = "2022-01-01"
    assert not metric.cited(card, "credit", midnight, set())
