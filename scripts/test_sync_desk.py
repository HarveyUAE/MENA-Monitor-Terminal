import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(__file__))
import sync_desk  # noqa: E402


def doc(updated, levels, extra=None):
    th = {k: {"level": v, "line": k} for k, v in levels.items()}
    for k, v in (extra or {}).items():
        th[k].update(v)
    return {"asOf": updated, "cols": {"snapshot": [["latest", {"updated": updated, "theatres": th}]]}}


class StampLevelChanges(unittest.TestCase):
    def test_records_previous_level_and_time(self):
        cur = doc("2026-11-29T05:00:00Z", {"iraq": 3, "sudan": 5})
        cand = doc("2026-11-29T07:00:00Z", {"iraq": 4, "sudan": 5})
        self.assertEqual(sync_desk.stamp_level_changes(cur, cand), 1)
        iraq = cand["cols"]["snapshot"][0][1]["theatres"]["iraq"]
        self.assertEqual((iraq["prev"], iraq["changedAt"]), (3, "2026-11-29T07:00:00Z"))
        self.assertNotIn("prev", cand["cols"]["snapshot"][0][1]["theatres"]["sudan"])

    def test_carries_last_change_forward_when_unchanged(self):
        cur = doc("2026-11-29T07:00:00Z", {"iraq": 4}, {"iraq": {"prev": 3, "changedAt": "2026-11-29T07:00:00Z"}})
        cand = doc("2026-11-29T09:00:00Z", {"iraq": 4})
        self.assertEqual(sync_desk.stamp_level_changes(cur, cand), 0)
        iraq = cand["cols"]["snapshot"][0][1]["theatres"]["iraq"]
        self.assertEqual((iraq["prev"], iraq["changedAt"]), (3, "2026-11-29T07:00:00Z"))

    def test_new_theatre_and_bad_levels_are_ignored(self):
        cur = doc("2026-11-29T07:00:00Z", {"iraq": 4})
        cand = doc("2026-11-29T09:00:00Z", {"iraq": 4, "nile": 2}, {"iraq": {"level": None}})
        self.assertEqual(sync_desk.stamp_level_changes(cur, cand), 0)

    def test_main_writes_stamps(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.getcwd()
            os.chdir(d)
            try:
                os.makedirs("data")
                json.dump(doc("2026-11-29T05:00:00Z", {"redsea": 4}), open("data/desk.json", "w"))
                json.dump(doc("2026-11-29T07:00:00Z", {"redsea": 5}), open("cand.json", "w"))
                sys.argv = ["sync_desk.py", "cand.json"]
                sync_desk.main()
                out = json.load(open("data/desk.json"))
                self.assertEqual(out["cols"]["snapshot"][0][1]["theatres"]["redsea"]["prev"], 4)
            finally:
                os.chdir(old)


class MergeAnalysis(unittest.TestCase):
    def test_equal_snapshot_preserves_coverage_and_recovers_newer_context(self):
        current = doc("2026-12-03T05:00:00Z", {})
        incoming = doc("2026-12-03T05:00:00Z", {})
        current["cols"]["context"] = [["theatres", {"asOf": "27 Nov 2026", "theatres": {
            "gulf": {"deskView": "Earlier", "actors": ["actor"]},
            "syria": {"deskView": "Syria context"},
        }}]]
        incoming["cols"]["context"] = [["theatres", {"asOf": "3 Dec 2026", "theatres": {
            "gulf": {"deskView": "New assessment"},
        }}]]
        merged = sync_desk.merge_desk(current, incoming)
        theatres = dict(merged["cols"]["context"])["theatres"]["theatres"]
        self.assertEqual(theatres["gulf"], {"deskView": "New assessment", "actors": ["actor"], "asOf": "3 Dec 2026"})
        self.assertEqual(theatres["syria"]["asOf"], "27 Nov 2026")
        self.assertEqual(sync_desk.merge_desk(merged, incoming), merged)

    def test_partial_country_release_cannot_refresh_full_scores(self):
        current = doc("2026-12-03T05:00:00Z", {})
        incoming = doc("2026-12-04T05:00:00Z", {})
        old = {"asOf": "27 Nov 2026", "countries": [{"id": "KW"}, {"id": "SA"}]}
        new = {"asOf": "4 Dec 2026", "countries": [{"id": "KW"}]}
        current["cols"]["scorecards"] = [["latest", old]]
        incoming["cols"]["scorecards"] = [["latest", new]]
        merged = sync_desk.merge_desk(current, incoming)
        self.assertEqual(dict(merged["cols"]["scorecards"])["latest"], old)
        new["countries"].append({"id": "SA"})
        merged = sync_desk.merge_desk(current, incoming)
        self.assertEqual(dict(merged["cols"]["scorecards"])["latest"], new)

    def test_independent_scenario_date_and_no_rollback(self):
        current = doc("2026-12-04T05:00:00Z", {})
        incoming = doc("2026-12-04T03:00:00Z", {})
        current["cols"]["scenarios"] = [["iran", {"asOf": "2 Dec 2026"}], ["redsea", {"asOf": "3 Dec 2026"}]]
        incoming["cols"]["scenarios"] = [["iran", {"asOf": "4 Dec 2026"}], ["redsea", {"asOf": "1 Dec 2026"}]]
        merged = sync_desk.merge_desk(current, incoming)
        self.assertEqual(merged["asOf"], current["asOf"])
        self.assertEqual(dict(merged["cols"]["scenarios"]), {
            "iran": {"asOf": "4 Dec 2026"}, "redsea": {"asOf": "3 Dec 2026"},
        })


if __name__ == "__main__":
    unittest.main()
