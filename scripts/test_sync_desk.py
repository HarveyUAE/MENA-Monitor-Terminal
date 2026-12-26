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


class DeskClocks(unittest.TestCase):
    def test_new_envelope_does_not_roll_back_independent_collections(self):
        current = doc("2026-12-19T10:00:00Z", {"iraq": 4})
        current["cols"]["briefs"] = [["2026-12-21", {"generatedAt": "2026-12-21T12:00:00Z"}]]
        incoming = doc("2026-12-18T10:00:00Z", {"iraq": 2})
        incoming["asOf"] = "2026-12-22T10:00:00Z"
        incoming["cols"]["briefs"] = [["2026-12-21", {"generatedAt": "2026-12-21T09:00:00Z"}]]
        result = sync_desk.merge_desk(current, incoming)
        self.assertEqual(result["asOf"], incoming["asOf"])
        self.assertEqual(result["cols"]["snapshot"], current["cols"]["snapshot"])
        self.assertEqual(result["cols"]["briefs"], current["cols"]["briefs"])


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
    def test_later_desk_keeps_checked_indices_while_refreshing_gulf_aggregates(self):
        current = doc("2026-12-21T11:00:00Z", {})
        incoming = doc("2026-12-21T12:00:00Z", {})
        checked = "2026-12-21T11:16:04Z"
        indices = [{"id": key, "closeStatus": "closed", "preWarAnchor": ["2026-02-26", 100],
                    "previousDate": "2026-12-17", "previousClose": 102, "value": 103}
                   for key in ("tasi", "dfm", "fadgi", "qe", "egx30", "kw_premier", "kw_all", "bhb", "msx30")]
        current["cols"]["markets"] = [["gulf", {"asOf": "21 Dec 2026", "indices": indices,
                                               "autoCheckedAt": checked, "aggregates": ["old"]}]]
        candidate = {"asOf": "21 Dec 2026", "indices": [{"id": "tasi", "value": 99}], "aggregates": ["fresh"]}
        incoming["cols"]["markets"] = [["gulf", candidate]]
        merged = sync_desk.merge_desk(current, incoming)
        gulf = dict(merged["cols"]["markets"])["gulf"]
        self.assertEqual(gulf["indices"], indices)
        self.assertEqual(gulf["autoCheckedAt"], checked)
        self.assertEqual(gulf["aggregates"], ["fresh"])
        self.assertNotIn("autoCheckedAt", candidate)
        candidate.update(indices=[{**row, "value": 104} for row in indices], autoCheckedAt="2026-12-21T11:59:00Z")
        newer = sync_desk.merge_desk(current, incoming)
        self.assertEqual(dict(newer["cols"]["markets"])["gulf"], candidate)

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


class ScenarioHolds(unittest.TestCase):
    def test_withdrawal_preserves_question_and_history_but_blocks_adjudication(self):
        held = "https://example.org/held"
        clean = "https://example.org/clean"
        resolution = {"outcome": "esc", "date": "2027-02-28", "knownOn": "2027-02-01",
                      "evidenceUrl": held + "#outcome", "criteria": {"esc": "Escalation"}}
        case = {"id": "esc", "prob": 40, "signposts": [
            {"text": "Held assertion", "status": "seen", "url": held},
            {"text": "Other observation", "status": "seen", "url": clean}]}
        assumption = {"text": "No closure", "note": "Held assertion", "status": "strained", "url": held}
        indicator = {"threshold": ">20", "current": "Held assertion", "status": "red", "source": held}
        scen = {"resolution": resolution, "cases": [case], "keyAssumptions": [assumption],
                "indicators": [indicator], "stateRefs": [{"url": held}, {"url": clean}],
                "currentState": "Held assertion", "asWritten": {"text": "Held assertion"}}
        desk = {"cols": {"scenarios": [["iran", scen]]}}
        self.assertEqual(sync_desk.apply_holds(desk, {held}), 5)
        self.assertNotIn(held, json.dumps(desk))
        self.assertNotIn("Held assertion", json.dumps(desk))
        self.assertEqual(resolution["outcome"], "esc")
        self.assertEqual(resolution["criteria"], {"esc": "Escalation"})
        self.assertEqual(case["prob"], 40)
        self.assertEqual(case["signposts"], [{"text": "Other observation", "status": "seen", "url": clean}])
        self.assertEqual(scen["stateRefs"], [{"url": clean}])
        self.assertEqual(assumption["status"], "withdrawn")
        self.assertEqual(indicator["status"], "withdrawn")
        self.assertEqual(indicator["threshold"], ">20")
        self.assertEqual(assumption["text"], "No closure")

    def test_latest_change_does_not_repeat_a_withdrawn_note(self):
        held, clean = "https://example.org/held", "https://example.org/clean"
        moves = [{"id": "a", "note": "Held assertion", "src": [held, clean]},
                 {"id": "b", "note": "Other assessment", "src": [clean]}]
        change = {"text": "Held assertion in combined assessment", "src": [clean], "moves": moves}
        cases = [{"id": m["id"], "lastNote": m["note"]} for m in moves]
        desk = {"cols": {"scenarios": [["iran", {"changes": [change], "cases": cases}]]}}
        self.assertEqual(sync_desk.apply_holds(desk, {held}), 1)
        self.assertNotIn("Held assertion", json.dumps(desk))
        self.assertIn("withdrawn", change["text"])
        self.assertEqual(moves[0]["src"], [clean])
        self.assertEqual(sync_desk.apply_holds(desk, {held}), 0)
        self.assertEqual(cases[1]["lastNote"], "Other assessment")


class BriefArchive(unittest.TestCase):
    NOW = sync_desk.datetime(2026, 12, 19, tzinfo=sync_desk.timezone.utc)

    def brief_doc(self, dates):
        return {"cols": {"briefs": [[d, {"date": d, "bottomLine": f"Brief {d}"}] for d in dates]}}

    def test_keeps_newest_briefs_and_archives_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "archive.json")
            desk = self.brief_doc(["2026-12-10", "2026-12-19", "2026-12-18", "2026-12-17", "2026-12-14"])
            moved = sync_desk.archive_old_briefs(desk, path=path, keep=3, now=self.NOW)
            self.assertEqual(moved, 2)
            self.assertEqual([k for k, _ in desk["cols"]["briefs"]], ["2026-12-19", "2026-12-18", "2026-12-17"])
            archive = json.load(open(path))
            self.assertEqual([k for k, _ in archive["briefs"]], ["2026-12-14", "2026-12-10"])

    def test_archive_grows_without_repeating_desk_editions(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "archive.json")
            json.dump({"version": 1, "briefs": [["2026-12-18", {"bottomLine": "old copy"}],
                                                ["2026-12-01", {"bottomLine": "Brief 2026-12-01"}]]}, open(path, "w"))
            desk = self.brief_doc(["2026-12-19", "2026-12-18", "2026-12-17", "2026-12-16"])
            sync_desk.archive_old_briefs(desk, path=path, keep=3, now=self.NOW)
            archive = dict((k, v) for k, v in json.load(open(path))["briefs"])
            self.assertEqual(sorted(archive), ["2026-12-01", "2026-12-16"])

    def test_old_and_held_editions_leave_the_archive(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "archive.json")
            held = "https://example.com/held"
            json.dump({"version": 1, "briefs": [["2026-07-01", {"bottomLine": "too old"}],
                                                ["2026-12-02", {"sources": [{"t": "Held", "url": held}]}],
                                                ["2026-12-01", {"bottomLine": "kept"}]]}, open(path, "w"))
            desk = self.brief_doc(["2026-12-19"])
            sync_desk.archive_old_briefs(desk, holds={held}, path=path, keep=3, now=self.NOW)
            self.assertEqual([k for k, _ in json.load(open(path))["briefs"]], ["2026-12-01"])

    def test_desk_without_briefs_is_left_alone(self):
        with tempfile.TemporaryDirectory() as d:
            path = os.path.join(d, "archive.json")
            desk = {"cols": {"news": []}}
            self.assertEqual(sync_desk.archive_old_briefs(desk, path=path, now=self.NOW), 0)
            self.assertNotIn("briefs", desk["cols"])
            self.assertFalse(os.path.exists(path))

    def test_main_trims_the_published_desk_even_from_an_older_candidate(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.getcwd()
            os.chdir(d)
            try:
                os.makedirs("data")
                published = doc("2026-12-19T07:00:00Z", {"iraq": 4})
                published["cols"]["briefs"] = self.brief_doc(
                    ["2026-12-19", "2026-12-18", "2026-12-17", "2026-12-16", "2026-12-15"])["cols"]["briefs"]
                json.dump(published, open("data/desk.json", "w"))
                json.dump(doc("2026-12-18T07:00:00Z", {"iraq": 4}), open("cand.json", "w"))
                sys.argv = ["sync_desk.py", "cand.json"]
                sync_desk.main()
                out = json.load(open("data/desk.json"))
                self.assertEqual(len(out["cols"]["briefs"]), sync_desk.BRIEFS_KEPT)
                archived = [k for k, _ in json.load(open(sync_desk.BRIEF_ARCHIVE_PATH))["briefs"]]
                self.assertEqual(archived, ["2026-12-16", "2026-12-15"])
            finally:
                os.chdir(old)
