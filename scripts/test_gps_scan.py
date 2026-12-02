import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

import gps_scan

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def scan_at(moment, cells):
    return {"at": gps_scan.iso(moment), "aircraft": 0, "cells": cells}


class FeatureThresholds(unittest.TestCase):
    def flagged(self, total, bad):
        return gps_scan.features([scan_at(NOW, {"10,20": [total, bad]})])

    def test_min_aircraft_edge(self):
        self.assertEqual(self.flagged(gps_scan.MIN_AIRCRAFT - 1, 4), [])
        self.assertEqual(len(self.flagged(gps_scan.MIN_AIRCRAFT, 5)), 1)

    def test_min_degraded_edge(self):
        self.assertEqual(self.flagged(100, gps_scan.MIN_DEGRADED - 1), [])
        self.assertEqual(len(self.flagged(100, gps_scan.MIN_DEGRADED)), 1)

    def test_two_percent_edge(self):
        self.assertEqual(self.flagged(200, 3), [])  # 1.5 percent
        self.assertEqual(len(self.flagged(100, 2)), 1)  # exactly 2 percent

    def test_ten_percent_level_edge(self):
        self.assertEqual(self.flagged(100, 10)[0]["properties"]["level"], "medium")
        self.assertEqual(self.flagged(100, 11)[0]["properties"]["level"], "high")

    def test_sums_across_scans_and_builds_polygon(self):
        out = gps_scan.features([scan_at(NOW, {"10,20": [3, 1]}), scan_at(NOW, {"10,20": [3, 1]})])
        self.assertEqual(len(out), 1)
        props = out[0]["properties"]
        self.assertEqual((props["total"], props["bad"], props["ratio"], props["id"]), (6, 2, 33, "g10,20"))
        self.assertEqual(out[0]["geometry"]["coordinates"][0][0], [10, 20])


class Degraded(unittest.TestCase):
    def test_rules(self):
        self.assertTrue(gps_scan.degraded({"nic": 6}))
        self.assertFalse(gps_scan.degraded({"nic": 7}))
        self.assertTrue(gps_scan.degraded({"nic": 8, "gpsOkBefore": 1}))


class MainRun(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name) / "layers" / "gps.json"
        patcher = mock.patch.object(gps_scan, "OUT", self.out)
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_previous(self, scans):
        self.out.parent.mkdir(parents=True)
        data = {"generatedAt": scans[-1]["at"], "areas": "13/13", "scans": scans, "features": []}
        self.out.write_text(json.dumps(data), encoding="utf-8")
        return self.out.read_text(encoding="utf-8")

    def run_main(self, scan_result):
        with mock.patch.object(gps_scan, "scan", return_value=scan_result):
            return gps_scan.main(now=NOW)

    def test_window_pruning(self):
        old = scan_at(NOW - gps_scan.WINDOW - timedelta(minutes=1), {"1,1": [9, 9]})
        recent = scan_at(NOW - gps_scan.WINDOW + timedelta(minutes=1), {"2,2": [9, 9]})
        self.write_previous([old, recent])
        self.run_main((13, 7, {"3,3": (7, 0)}))
        data = json.loads(self.out.read_text(encoding="utf-8"))
        self.assertEqual([s["cells"].keys() for s in data["scans"]][0], recent["cells"].keys())
        self.assertEqual(len(data["scans"]), 2)
        self.assertEqual(data["generatedAt"], gps_scan.iso(NOW))
        self.assertEqual(data["areas"], "13/13")

    def test_zero_areas_reached_leaves_file_untouched(self):
        before = self.write_previous([scan_at(NOW - timedelta(hours=1), {"2,2": [9, 9]})])
        self.assertEqual(self.run_main((0, 0, {})), 0)
        self.assertEqual(self.out.read_text(encoding="utf-8"), before)

    def test_zero_areas_and_no_file_writes_nothing(self):
        self.run_main((0, 0, {}))
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
