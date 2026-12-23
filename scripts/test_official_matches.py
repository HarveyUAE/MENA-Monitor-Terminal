import unittest
from datetime import datetime, timedelta, timezone

import official_matches as o

NOW = datetime(2026, 12, 23, 18, tzinfo=timezone.utc)
KUWAIT = ["Saudi Arabia slams repeated Iranian attacks on Kuwait", "Jordan Condemns Repeated Iranian Attacks on Kuwait",
          "Arab Parliament Condemns Repeated Iranian Attacks on Kuwait"]


def event(*headlines, first=NOW - timedelta(hours=10)):
    return {"eventId": "event_001", "first": first, "last": NOW, "headlines": list(headlines)}


class MatchTest(unittest.TestCase):
    """Headlines are from the 23 December 2026 shadow run and the official feeds that day."""

    def test_same_statement(self):
        for title, headline in (
            ("Saudi Arabia Strongly Condemns Repeated Iranian Attacks on Kuwait", KUWAIT[0]),
            ("Kuwait foils Al-Qaeda terrorist plot targeting vital facility",
             "Kuwait Foils Al-Qaeda Plot Targeting Vital Facility, Kuwaiti Arrested"),
            ("Saudi Arabia Provides over SAR224 Million in New Budget Support for Yemen",
             "Saudi Arabia Provides Over SAR224 Million in New Budget Support for Yemen"),
        ):
            with self.subTest(title=title):
                self.assertGreaterEqual(o.match(event(headline), title, NOW), o.MIN_SHARE)

    def test_adjacent_stories_are_rejected(self):
        for title, headlines in (
            ("MWL Condemns Repeated Iranian Attacks on Kuwait", KUWAIT),
            ("GCC Secretary-General Condemns Repeated Iranian Attacks on Kuwait", KUWAIT),
            ("Arab Interior Ministers Council Condemns Repeated Iranian Attacks on Kuwait", KUWAIT),
            ("UAE Strongly Condemns Houthi Attack on Jazan Port",
             ["UAE strongly condemns Iranian missile and drone attack on Kuwait"]),
            ("Italian Defense Minister Receives Saudi Defense Minister",
             ["Türkiye, Saudi Arabia seek closer defense ties through joint production"]),
            ("World Bank Helps Bangladesh Improve Health Emergency Preparedness and Digital Connectivity",
             ["Egypt outlines five-pillar plan to upgrade digital infrastructure across universities"]),
            ("Jordan intercepts missile, two drones", ["Saudi air defenses intercept Houthi cruise missile, two drones"]),
        ):
            with self.subTest(title=title):
                self.assertIsNone(o.match(event(*headlines), title, NOW))

    def test_time_window_and_missing_date(self):
        title = "Saudi Arabia Strongly Condemns Repeated Iranian Attacks on Kuwait"
        self.assertIsNone(o.match(event(*KUWAIT), title, None))
        self.assertIsNone(o.match(event(*KUWAIT), title, NOW - timedelta(hours=47)))
        self.assertIsNone(o.match(event(*KUWAIT), title, NOW + timedelta(hours=25)))

    def test_only_english(self):
        self.assertTrue(o.english("Türkiye condemns attack"))
        for title in ("沙特外交部", "عام / إصابة ناقلة", "", None):
            self.assertFalse(o.english(title))

    def test_state_agencies_are_not_official_records(self):
        self.assertEqual({h for h, (_q, kind) in o.SOURCES.items() if kind == "state"},
                         {"spa.gov.sa", "wam.ae", "kuna.net.kw"})

    def test_collect_reports_failures_and_attach_keeps_one_per_source(self):
        title = "Saudi Arabia Strongly Condemns Repeated Iranian Attacks on Kuwait"

        def read(host):
            if host == "wam.ae":
                raise OSError("private detail")
            return [(title, NOW, "https://news.google.com/1"), (title, NOW, "https://news.google.com/2")] \
                if host == "spa.gov.sa" else []

        records, failed = o.collect(read)
        self.assertEqual(failed, ["wam.ae"])
        matches = o.attach([event(*KUWAIT)], records)["event_001"]
        self.assertEqual([(m["host"], m["kind"]) for m in matches], [("spa.gov.sa", "state")])


if __name__ == "__main__":
    unittest.main()
