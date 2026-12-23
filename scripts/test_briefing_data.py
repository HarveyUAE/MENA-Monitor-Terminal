import unittest
from datetime import date, datetime, timezone
from unittest.mock import patch

from archive_briefings import situation_archive, wire_archive
from fetch_feeds import moderation_url
from refresh_commodities import collect, parse_prices

NOW = datetime(2026, 12, 2, 12, tzinfo=timezone.utc)


class PriceSeries(unittest.TestCase):
    def test_csv_preserves_negative_prices_and_skips_missing_observations(self):
        body = b"observation_date,DCOILWTICO\n2026-11-25,.\n2026-11-24,-3.5\n2026-11-26,0\n"
        self.assertEqual(parse_prices(body, "DCOILWTICO", date(2026, 1, 1), NOW.date()),
                         [("2026-11-24", -3.5), ("2026-11-26", 0)])

    def test_upstream_failure_keeps_last_success_and_observations(self):
        previous = {"lastSuccessAt": "2026-12-01T10:00:00Z", "observations": [["2026-11-28", 90]]}
        with patch("refresh_commodities.fetch", side_effect=OSError("unavailable")):
            data = collect("brent-spot", previous, NOW)
        self.assertEqual(data["status"], "retained")
        self.assertEqual(data["observations"], previous["observations"])
        self.assertEqual(data["lastSuccessAt"], previous["lastSuccessAt"])

    def test_dollar_rates_are_published_in_percent_with_their_own_source(self):
        start = date(2023, 12, 2)
        rows = "".join(f"{date.fromordinal(start.toordinal() + i)},{4.5 if i < 900 else 3.75}\n" for i in range(1000))
        with patch("refresh_commodities.fetch", return_value=("observation_date,IORB\n" + rows).encode()):
            data = collect("iorb", {}, NOW)
        self.assertEqual((data["status"], data["unit"], data["type"]), ("ok", "%", "Policy rate"))
        self.assertEqual(data["sourceLabel"], "Federal Reserve via FRED")
        self.assertEqual(data["seriesUrl"], "https://fred.stlouisfed.org/series/IORB")
        self.assertEqual(data["observations"][-1][1], 3.75)

    def test_oil_keeps_its_unit_and_source(self):
        with patch("refresh_commodities.fetch", side_effect=OSError("unavailable")):
            data = collect("wti-spot", {}, NOW)
        self.assertEqual((data["unit"], data["sourceLabel"], data["status"]), ("USD/bbl", "EIA via FRED", "unavailable"))


class BriefingArchives(unittest.TestCase):
    def test_wire_retains_an_article_after_rotation_and_removes_held_items(self):
        first = {"title": "Terminals reopen", "url": "https://example.com/terminals", "t": "2026-11-28T12:00:00Z"}
        held = {"title": "Example", "url": "https://example.com/held?utm_source=news", "t": first["t"]}
        expired = {"title": "Old", "url": "https://example.com/old", "t": "2026-11-01T12:00:00Z"}
        prior = {"items": [first, held, expired]}
        data = wire_archive({}, prior, NOW, {moderation_url("https://example.com/held")})
        self.assertTrue(data["curatedOnly"])
        self.assertEqual(data["items"], [first])

    def test_pilot_keeps_identity_and_replaces_evidence_when_available(self):
        event = {"id": "a" * 20, "latestReportAt": "2026-11-22T12:00:00Z",
                 "reports": [{"url": "https://example.com/report"}], "evidenceVersion": "prior"}
        prior = {"events": [event]}
        self.assertEqual(situation_archive({}, prior, NOW, set())["events"], [event])
        latest = {**event, "evidenceVersion": "new"}
        self.assertEqual(situation_archive({"events": [latest]}, prior, NOW, set())["events"], [latest])
        self.assertEqual(situation_archive({}, prior, NOW, {"https://example.com/report"})["events"], [])
