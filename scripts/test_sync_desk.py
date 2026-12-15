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


class ProfileMerge(unittest.TestCase):
    def test_invalid_country_does_not_replace_valid_profile(self):
        old = {"id": "KW", "asOf": "2026-11-27", "economy": {"debt": "20%"}}
        for patch in [{"id": "BH"}, {"economy": []}]:
            new = {**old, "asOf": "2026-12-01", **patch}
            def with_profile(row):
                return {"cols": {"profiles": [["KW", row]]}}
            merged = sync_desk.merge_desk(with_profile(old), with_profile(new))
            self.assertEqual(merged["cols"]["profiles"], [["KW", old]])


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


class PartialCollections(unittest.TestCase):
    """A newer candidate that is missing, empties or mangles a collection must not wipe the published one."""

    def published(self):
        current = doc("2026-12-04T05:00:00Z", {"iraq": 3})
        current["cols"].update({
            "news": [["n1", {"t": "Headline"}]],
            "tv": [["now", {"channels": {"BBC": {"lead": "x"}}}]],
            "regwire": [["r1", {"title": "Reg item"}]],
            "briefs": [["2026-12-04", {"bottomLine": "Brief"}]],
            "markets": [["gulf", {"asOf": "4 Dec 2026", "indices": [1]}]],
            "context": [["theatres", {"asOf": "27 Nov 2026", "theatres": {"gulf": {"deskView": "Kept"}}}]],
        })
        return current

    def test_missing_collections_keep_prior_data(self):
        incoming = doc("2026-12-05T05:00:00Z", {"iraq": 4})
        merged = sync_desk.merge_desk(self.published(), incoming)
        for key in ("news", "tv", "regwire", "briefs", "markets"):
            self.assertEqual(merged["cols"][key], self.published()["cols"][key], key)
        self.assertEqual(dict(merged["cols"]["context"])["theatres"]["theatres"]["gulf"]["deskView"], "Kept")
        self.assertEqual(merged["asOf"], "2026-12-05T05:00:00Z")
        self.assertEqual(merged["cols"]["snapshot"][0][1]["theatres"]["iraq"]["level"], 4)

    def test_empty_or_malformed_collections_keep_prior_data(self):
        incoming = doc("2026-12-05T05:00:00Z", {"iraq": 4})
        incoming["cols"].update({"news": [], "tv": "oops", "regwire": None, "briefs": [["bad"]],
                                 "markets": {"not": "rows"}, "context": [["theatres", "broken"]]})
        merged = sync_desk.merge_desk(self.published(), incoming)
        for key in ("news", "tv", "regwire", "briefs", "markets"):
            self.assertEqual(merged["cols"][key], self.published()["cols"][key], key)
        self.assertEqual(dict(merged["cols"]["context"])["theatres"]["theatres"]["gulf"]["deskView"], "Kept")

    def test_a_usable_newer_collection_still_replaces_the_old_one(self):
        incoming = doc("2026-12-05T05:00:00Z", {"iraq": 4})
        incoming["cols"]["news"] = [["n2", {"t": "Newer"}]]
        merged = sync_desk.merge_desk(self.published(), incoming)
        self.assertEqual(merged["cols"]["news"], [["n2", {"t": "Newer"}]])

    def test_older_candidate_fills_a_collection_the_published_desk_lacks(self):
        current = doc("2026-12-05T05:00:00Z", {})
        incoming = doc("2026-12-04T05:00:00Z", {})
        incoming["cols"]["tv"] = [["now", {"channels": {}}]]
        merged = sync_desk.merge_desk(current, incoming)
        self.assertEqual(merged["asOf"], "2026-12-05T05:00:00Z")
        self.assertEqual(merged["cols"]["tv"], [["now", {"channels": {}}]])

    def test_published_desk_without_usable_cols_does_not_crash(self):
        for bad in ({"asOf": "2026-12-01T00:00:00Z"}, {"asOf": "2026-12-01T00:00:00Z", "cols": []}):
            merged = sync_desk.merge_desk(bad, doc("2026-12-05T05:00:00Z", {"iraq": 4}))
            self.assertEqual(merged["cols"]["snapshot"][0][1]["theatres"]["iraq"]["level"], 4)

    def test_main_keeps_main_when_candidate_is_only_partial(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.getcwd()
            os.chdir(d)
            try:
                os.makedirs("data")
                json.dump(self.published(), open("data/desk.json", "w"))
                cand = doc("2026-12-05T05:00:00Z", {"iraq": 3})
                cand["cols"]["news"] = []
                json.dump(cand, open("cand.json", "w"))
                sys.argv = ["sync_desk.py", "cand.json"]
                sync_desk.main()
                out = json.load(open("data/desk.json"))
                self.assertEqual(out["cols"]["news"], [["n1", {"t": "Headline"}]])
                self.assertEqual(out["cols"]["tv"], self.published()["cols"]["tv"])
            finally:
                os.chdir(old)


if __name__ == "__main__":
    unittest.main()
