"""Exercise the issuer boundary through actual review packet construction."""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import financial_records as records
import refresh_risk as risk
import tcmb_detail as tr
from fetch_feeds import evidence_of
from news_index import direct_official, milestone_timeline, primary_records
from test_financial_records import NOW, fetch, BH_FEED, BH_URL, rss


def test_issuer_scope_and_precision_survive_both_review_paths():
    doc = records.collect({}, NOW, set(), fetch)
    for r in doc["records"]:
        if r["sourceId"] == "ae-news":
            r["title"] = "CBUAE Raises the Base Rate by 25 Basis Points"
        if r["sourceId"] == "bh":
            r["summary"] = "Government Treasury Bills oversubscribed by 173%."
    items = list(records.reports(doc, NOW, set()))
    assert {r["country"] for r in items} == {"AE", "BH"}
    for meta in ({}, None):
        packet = risk.country_reports({"items": items}, {"items": []}, NOW, set(), meta)
        assert {k for k, v in packet.items() if v} == {"AE", "BH"}
        assert packet["AE"][0]["publishedAt"] == "2026-12-23"
        assert packet["BH"][0]["url"] == BH_URL
        if meta is not None:
            row = packet["BH"][0]
            assert row["official"] and risk.dimension_match("credit", row, "Treasury issue", "BH")
            assert not risk.dimension_match("political", row, "Government crisis", "BH")
    assert not list(records.reports(doc, NOW + timedelta(hours=25), set()))
    assert not any(r["country"] == "BH" for r in records.reports(doc, NOW, {BH_URL}))
    for s in doc["sources"]:
        s["status"] = "retained"
    assert not list(records.reports(doc, NOW, set()))


def test_conflicts_foreign_actions_and_notices_cannot_enter_scores():
    title, stamp = "CBB Treasury Bills Oversubscribed", "Mon, 21 Dec 2026 10:35:18 +0000"
    for other in ("CBB Treasury Bills Oversubscribed 500%", "CBB hosts meeting"):
        body = rss((title, BH_URL, stamp), (other, BH_URL, stamp))
        doc = records.collect({}, NOW, set(), lambda url: body if url == BH_FEED else fetch(url))
        assert not any(r["url"] == BH_URL for r in doc["records"])
    doc = records.collect({}, NOW, set(), fetch)
    row = next(r for r in doc["records"] if r["country"] == "BH")
    for title in ("CBB announces event as Fed cuts interest rates", "Ratings firm affirms credit rating"):
        row["title"] = title
        assert not list(records.reports(doc, NOW, set()))


def test_turkish_observation_requires_matching_series_period_units_and_unique_text():
    title, stamp = tr.FX + " (October 2026)", "2026-12-22T11:30:00Z"
    sentence = ("According to the table of " + tr.FX + " as of October 2026, assets increased by USD 1,434 million "
                "while liabilities decreased by USD 793 million, compared to September 2026.")
    text = tr.FX + " |October 2026 " + sentence
    assert tr.observation(title, stamp, text) == sentence
    assert tr.valid_observation(title, stamp, sentence)
    for bad in (text + text, text.replace("October", "November"), text.replace("USD", "TRY"), text.replace("September", "June")):
        assert not tr.observation(title, stamp, bad)
    cpi = "In December 2026, 12-month-ahead annual inflation expectations, compared to the previous month, increased by 0.07 points to 24.11 percent for market participants"
    assert tr.valid_observation(tr.CPI + " (December 2026)", stamp, cpi)
    assert not tr.valid_observation(tr.CPI + " (November 2026)", stamp, cpi)


def test_indirect_official_coverage_cannot_claim_the_issuer_milestone():
    first = dict(source="Reuters", label="regional", grade="B2", title="Egypt loan",
                 url="https://www.reuters.com/loan", t="2026-12-21T00:00:00Z")
    issuer = dict(first, source="IMF", label="official", url="https://www.imf.org/loan", t="2026-12-21T02:00:00Z")
    indirect = dict(issuer, url="https://news.google.com/articles/abc", t="2026-12-21T01:00:00Z")
    assert not direct_official(dict(issuer, url="https://www.imf.org.example.com/loan"))
    assert not evidence_of([indirect], indirect, 1)["official"]
    rows = [first, indirect, issuer]
    assert [r["url"] for r in primary_records(rows)] == [issuer["url"]]
    marks = milestone_timeline(dict(timeline=rows), rows)
    assert [r["url"] for r in marks if r["kind"] == "official"] == [issuer["url"]]
