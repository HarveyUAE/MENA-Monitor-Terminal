import io
import json
from pathlib import Path

import pytest

import refresh_country_indicators as ind

OUTLOOK = "World Economic Outlook (October 2026)"


def replies(value=2.04, source=OUTLOOK, countries=None):
    codes = [code for code, _, _ in ind.INDICATORS.values()]
    rows = {iso3: {"2026": value} for iso3 in (countries or ind.CODES.values())}
    return ({"indicators": {code: {"source": source} for code in codes}},
            {code: {"values": {code: dict(rows)}} for code in codes})


def test_build_dates_and_rounds_every_indicator():
    labels, series = replies()
    doc = ind.build(labels, series, 2026, "2026-12-24T00:00:00Z")
    assert doc["vintage"] == "2026-10" and doc["year"] == 2026
    assert set(doc["indicators"]) == {"growth", "inflation", "debt", "currentAccount"}
    assert doc["indicators"]["growth"]["values"]["AE"] == 2.0
    assert all(row["sourceUrl"].startswith("https://www.imf.org/") for row in doc["indicators"].values())


def test_a_country_without_a_projection_stays_absent():
    labels, series = replies()
    series["NGDP_RPCH"]["values"]["NGDP_RPCH"]["LBN"] = {"2025": 1.0}
    values = ind.build(labels, series, 2026, "")["indicators"]["growth"]["values"]
    assert "LB" not in values and len(values) == len(ind.CODES) - 1


def test_mixed_outlooks_and_thin_replies_are_refused():
    labels, series = replies()
    labels["indicators"]["PCPIPCH"]["source"] = "World Economic Outlook (April 2026)"
    with pytest.raises(ValueError, match="different outlooks"):
        ind.build(labels, series, 2026, "")
    labels, series = replies(countries=["ARE", "SAU"])
    with pytest.raises(ValueError, match="covers only"):
        ind.build(labels, series, 2026, "")
    with pytest.raises(ValueError, match="unrecognised"):
        ind.vintage("Fiscal Monitor (October 2026)")


def test_published_file_matches_the_collector():
    doc = json.loads((Path(ind.__file__).resolve().parents[1] / "data" / "country-indicators.json").read_text())
    assert doc["version"] == 1 and set(doc["indicators"]) == set(ind.INDICATORS)
    for row in doc["indicators"].values():
        assert set(row["values"]) <= set(ind.CODES)


def test_requests_do_not_claim_to_be_a_browser(monkeypatch):
    seen = []

    class Reply(io.BytesIO):
        headers = {}

    monkeypatch.setattr(ind, "open_url", lambda request, timeout: seen.append(request) or Reply(b"{}"))
    ind.fetch("indicators")
    assert not seen[0].has_header("User-agent")
