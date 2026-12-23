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


class CurrentAircraft(unittest.TestCase):
    def test_old_positions_and_parked_aircraft_are_not_counted(self):
        self.assertTrue(gps_scan.current({"alt_baro": 30000, "seen_pos": 60}))
        self.assertFalse(gps_scan.current({"alt_baro": 30000, "seen_pos": 61}))
        self.assertFalse(gps_scan.current({"alt_baro": 30000, "seen": 300}))
        self.assertFalse(gps_scan.current({"alt_baro": "ground", "seen_pos": 1}))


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


def ac(hex_id, nic=8, lat=26.5, lon=52.5, **extra):
    return {"hex": hex_id, "type": "adsb_icao", "nic": nic, "lat": lat, "lon": lon, "alt_baro": 30000, **extra}


class Dedupe(unittest.TestCase):
    """An aircraft that several scans or overlapping circles see counts once."""

    def cell(self, bad_ids, all_ids):
        return [len(all_ids), len(bad_ids), list(bad_ids), list(all_ids)]

    def test_the_same_aircraft_in_many_scans_counts_once_for_total_and_degraded(self):
        ids = ["a1", "a2", "a3", "a4", "a5", "a6"]
        scans = [scan_at(NOW, {"10,20": self.cell(["a1", "a2"], ids)}) for _ in range(12)]
        (feature,) = gps_scan.features(scans)
        props = feature["properties"]
        self.assertEqual((props["total"], props["bad"], props["ratio"]), (6, 2, 33))

    def test_repeat_sightings_no_longer_dilute_the_ratio_or_pass_the_minimum_alone(self):
        # Two aircraft seen in 12 scans is 24 observations but only 2 aircraft: below MIN_AIRCRAFT.
        scans = [scan_at(NOW, {"10,20": self.cell(["a1", "a2"], ["a1", "a2"])}) for _ in range(12)]
        self.assertEqual(gps_scan.features(scans), [])

    def test_different_aircraft_across_scans_add_up(self):
        scans = [scan_at(NOW, {"10,20": self.cell(["a1"], ["a1", "a2", "a3"])}),
                 scan_at(NOW, {"10,20": self.cell(["b1"], ["b1", "b2", "b3"])})]
        (feature,) = gps_scan.features(scans)
        self.assertEqual((feature["properties"]["total"], feature["properties"]["bad"]), (6, 2))

    def test_old_and_new_scan_formats_mix_without_error(self):
        scans = [scan_at(NOW, {"10,20": [3, 1]}), scan_at(NOW, {"10,20": [3, 1, ["x1"]]}),
                 scan_at(NOW, {"10,20": self.cell(["a1"], ["a1", "a2", "a3"])})]
        (feature,) = gps_scan.features(scans)
        self.assertEqual((feature["properties"]["total"], feature["properties"]["bad"]), (9, 3))

    def test_a_degraded_count_can_never_exceed_the_total(self):
        (feature,) = gps_scan.features([scan_at(NOW, {"1,1": [0, 5, ["a", "b", "c", "d", "e"]]})])
        self.assertEqual(feature["properties"]["total"], 5)
        self.assertLessEqual(feature["properties"]["ratio"], 100)

    def test_distinct_aircraft_across_the_window(self):
        scans = [scan_at(NOW, {"1,1": self.cell([], ["a", "b"]), "2,2": self.cell(["c"], ["c"])}),
                 scan_at(NOW, {"1,1": self.cell([], ["b", "d"])}), {"at": gps_scan.iso(NOW), "aircraft": 7, "cells": {"3,3": [2, 0]}}]
        self.assertEqual(gps_scan.distinct_aircraft(scans), 4 + 7)

    def test_scan_counts_an_aircraft_once_across_overlapping_circles_and_skips_bad_records(self):
        rows = [ac("aaaaaa", nic=5), ac("bbbbbb"), ac("cccccc"), ac("dddddd"),
                {"type": "adsb_icao", "nic": 5, "lat": 26.5, "lon": 52.5, "alt_baro": 30000},  # no hex
                ac("eeeeee", type="mlat"), ac("ffffff", alt_baro="ground")]
        rows[4].pop("hex", None)
        calls = []

        def fake_fetch(point):
            calls.append(point)
            return rows  # every circle reports the same aircraft

        with mock.patch.object(gps_scan, "fetch", fake_fetch), mock.patch("time.sleep"):
            reached, aircraft, cells = gps_scan.scan()
        self.assertEqual((reached, aircraft), (len(gps_scan.POINTS), 4))
        self.assertGreater(len(calls), 1)
        total, bad, bad_ids, all_ids = cells["52,26"]
        self.assertEqual((total, bad, bad_ids, sorted(all_ids)), (4, 1, ["aaaaaa"], ["aaaaaa", "bbbbbb", "cccccc", "dddddd"]))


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
        self.assertEqual(self.run_main((0, 0, {})), 1)
        self.assertEqual(self.out.read_text(encoding="utf-8"), before)

    def test_zero_areas_and_no_file_writes_nothing(self):
        self.run_main((0, 0, {}))
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
