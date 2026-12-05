import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from measure_situation_pilot import duplicate_report, observe_endpoint, report, timing

NOW = datetime(2026, 12, 1, tzinfo=timezone.utc)
GAP = timedelta(minutes=7)
RECORD = {"source": "ofac", "url": "https://ofac.treasury.gov/recent-actions/20261201",
          "publishedAt": "2026-12-01", "precision": "day", "title": "Iran-related designations"}


def check(minute, records=None, *, failed=False):
    started = NOW + timedelta(minutes=minute)
    bounds = {"start": started.isoformat(), "end": (started + timedelta(seconds=1)).isoformat()}
    return {**bounds, "error": "unavailable"} if failed else {**bounds, "records": records or {}}


class SituationPilotMeasurementTests(unittest.TestCase):
    def test_timing_distinguishes_absence_late_and_uncertain(self):
        previous = check(0)
        first = check(5, {"x": RECORD})
        for pages, expected in (
            ([check(5, {"x": RECORD})], "within_10m"),
            ([check(10), check(15, {"x": RECORD})], "uncertain"),
            ([check(16), check(20, {"x": RECORD})], "observed_late"),
            ([check(16)], "absent_after_deadline"),
        ):
            self.assertEqual(timing("x", previous, first, pages, GAP)["outcome"], expected)

    def test_report_requires_unbroken_coverage_and_excludes_baselines(self):
        batches = []
        for minute in range(0, 1456, 5):
            direct = {"new": RECORD, "baseline": RECORD} if minute >= 5 else {}
            public = {"baseline": RECORD} | ({"new": RECORD} if minute >= 5 else {})
            batches.append({"pages": check(minute, public), "ukmto": check(minute),
                            "ofac": check(minute, direct)})
        result = report(batches, 1, GAP)
        self.assertEqual(result["result"], "met")
        self.assertEqual(result["cohortSize"], 1)
        self.assertEqual(result["baselineExcludedBySource"]["ofac"]["additionalPagesRecords"], 1)
        self.assertEqual(result["records"][0]["clockLabel"], "Action date")
        self.assertEqual(result["records"][0]["publishedAt"], "2026-12-01")

        batches[22]["ofac"] = check(110, failed=True)
        result = report(batches, 1, GAP)
        self.assertEqual(result["result"], "unknown")
        self.assertEqual(result["coverage"]["ofac"], {"bounded": False, "failures": 1})
        self.assertEqual(result["cohortSize"], 1)

    def test_observer_records_failed_read(self):
        with patch("measure_situation_pilot.utcnow", return_value=NOW):
            observed = observe_endpoint(lambda: int("unavailable"))
        self.assertIn("error", observed)
        self.assertNotIn("records", observed)

    def test_duplicate_slots_count_repeated_links_and_require_all_labels(self):
        rows = [{"slot": str(i), "url": f"https://example.com/{i}", "group": str(i)}
                for i in range(1, 21)]
        self.assertEqual(duplicate_report(rows)["result"], "met")
        rows[-1].update(url=rows[0]["url"], group=rows[0]["group"])
        self.assertEqual(duplicate_report(rows)["result"], "missed")
        rows[-1]["group"] = ""
        self.assertEqual(duplicate_report(rows)["result"], "unknown")


if __name__ == "__main__":
    unittest.main()
