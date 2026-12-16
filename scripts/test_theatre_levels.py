import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sync_desk
import theatre_levels as tl
from ai_drafts import DraftError, iso

NOW = datetime(2026, 12, 3, 12, tzinfo=timezone.utc)


def ago(**delta):
    return iso(NOW - timedelta(**delta))


def row(rid, grade="B2", label="", origin="Reuters", title="Strike reported", note="", published=None):
    return {"id": rid, "grade": grade, "label": label, "origin": origin, "title": title, "note": note,
            "publishedAt": published or ago(hours=2), "url": f"https://example.com/{rid}", "publisher": origin}


def claim(level, refs=(1,), **extra):
    return {"level": level, "criterion": "Met.", "refs": list(refs), **extra}


def prior(level, met_days=30):
    return {"level": level, "since": ago(days=met_days),
            "lastMet": {str(n): ago(days=met_days) for n in range(1, level + 1)}}


class DecideTests(unittest.TestCase):
    def decide(self, before, proposal, rows, floor=0):
        return tl.decide(before, proposal, {r["id"]: r for r in rows}, floor, NOW)

    def test_raise_with_strong_source(self):
        result = self.decide(prior(3), claim(4), [row(1)])
        self.assertEqual(result["level"], 4)
        self.assertEqual(result["lastMet"]["4"], ago(hours=2))
        self.assertIn("criterion 4 met", result["reasons"])

    def test_evidence_rule(self):
        self.assertEqual(self.decide(prior(3), claim(5), [row(1, "C3")])["level"], None)
        two = [row(1, "C3", origin="A"), row(2, "C3", origin="B")]
        self.assertEqual(self.decide(prior(3), claim(5, (1, 2)), two)["level"], 5)
        partisan = [row(1, "C3", "partisan", "A"), row(2, "C3", "state", "B")]
        self.assertEqual(self.decide(prior(3), claim(5, (1, 2)), partisan)["level"], None)
        # A report belonging to another theatre is not in rows_by_id and cannot support a claim.
        self.assertEqual(self.decide(prior(3), claim(5, (99,)), [row(1)])["level"], None)

    def test_fourteen_day_hold(self):
        held = self.decide(prior(5, met_days=10), claim(3), [row(1)])
        self.assertEqual(held["level"], 5)
        self.assertTrue(held["reasons"][0].startswith("held at 5"))
        self.assertEqual(self.decide(prior(5, met_days=15), claim(3), [row(1)])["level"], 3)
        self.assertEqual(self.decide(prior(5, met_days=15), None, [])["level"], None)

    def test_floor_and_since(self):
        result = self.decide(prior(4), claim(2), [row(1)], floor=4)
        self.assertEqual(result["level"], 4)
        self.assertEqual(result["since"], ago(days=30))
        self.assertIn("chokepoint floor 4", result["reasons"])

    def test_chokepoint_floor(self):
        snap = {"chokepoints": {"hormuz": {"ladder": "Restricted"}, "babelmandeb": {"ladder": "Conditional"},
                                "suez": {"ladder": "Open"}}}
        self.assertEqual(tl.chokepoint_floor("hormuz", snap), 4)
        self.assertEqual(tl.chokepoint_floor("redsea", snap), 3)
        self.assertEqual(tl.chokepoint_floor("iraq", snap), 0)

    def test_optional_fields_need_grounded_numbers(self):
        rows = {1: row(1, title="12 ships delayed")}
        good = claim(3, trend="up", line="Reuters reports 12 ships delayed.",
                     gulf={"channel": "shipping", "text": "Delays could spread.", "refs": [1]})
        self.assertEqual(tl.optional_fields(good, rows)["line"], good["line"])
        bad = claim(3, trend="sideways", line="40 ships delayed.",
                    gulf={"channel": "shipping", "text": "99 ships could wait.", "refs": [1]})
        out = tl.optional_fields(bad, rows)
        self.assertEqual((out["trend"], out["line"], out["gulf"]), (None, "", None))


def item(url, title, hours=2, theatre="gulf", story=None, grade="B2"):
    return {"url": url, "title": title, "source": "Reuters", "publishedAt": ago(hours=hours),
            "theatre": theatre, "story": story, "grade": grade}


class EvidenceTests(unittest.TestCase):
    def test_multi_label_holds_cutoff_story_cap_and_ids(self):
        feed = {"items": [
            item("https://example.com/a", "Houthi missile aimed at Saudi city"),
            item("https://example.com/held", "Saudi budget"),
            item("https://example.com/old", "Saudi budget older", hours=24 * 8),
            *[item(f"https://example.com/s{n}", f"Iraq talks {n}", theatre="iraq", story="x") for n in range(4)],
        ]}
        evidence = tl.gather_evidence(feed, {}, {}, {"https://example.com/held"}, NOW)
        urls = lambda key: [r["url"] for r in evidence[key]]
        self.assertIn("https://example.com/a", urls("redsea"))
        self.assertEqual(urls("gulf"), ["https://example.com/a"])
        self.assertEqual(len(evidence["iraq"]), 2)
        ids = [r["id"] for rows in evidence.values() for r in rows]
        self.assertEqual(len(ids), len(set(ids)))


class FakeModels:
    def __init__(self, reply):
        self.reply, self.calls = reply, 0

    def complete(self, prompt, max_tokens):
        self.calls += 1
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply, "test/model"


class RunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.dir = Path(self.temp.name)
        snapshot = {"updated": ago(days=1), "theatres": {key: {"level": 3} for key in tl.THEATRE_IDS},
                    "chokepoints": {"hormuz": {"ladder": "Restricted"}}}
        self.write("desk.json", {"cols": {"snapshot": [["latest", snapshot]]}})
        self.write("feed.json", {"items": [item("https://example.com/a", "Iraq clashes", theatre="iraq")]})
        evidence = tl.gather_evidence(json.loads((self.dir / "feed.json").read_text()), {}, {}, set(), NOW)
        self.reply = json.dumps({"theatres": {"iraq": claim(4, (evidence["iraq"][0]["id"],)), "libya": {"level": None}}})

    def write(self, name, data):
        (self.dir / name).write_text(json.dumps(data), encoding="utf-8")

    def run_check(self, reply=None, now=NOW, **kwargs):
        with redirect_stdout(StringIO()):
            return tl.run(FakeModels(reply or self.reply), now, self.dir, **kwargs)

    def test_writes_comparison_and_history_without_touching_desk(self):
        desk = (self.dir / "desk.json").read_bytes()
        self.assertEqual(self.run_check(), "written")
        out = json.loads((self.dir / "theatre-levels.json").read_text())
        self.assertEqual(set(out["theatres"]), set(tl.THEATRE_IDS))
        self.assertEqual(out["theatres"]["iraq"]["level"], 4)
        self.assertEqual(out["summary"], {"agree": 0, "higher": 2, "lower": 0, "unassessed": 14})  # iraq claim, hormuz floor
        self.assertEqual(out["history"], [])  # a first rating is not a change
        self.assertEqual((self.dir / "desk.json").read_bytes(), desk)

    def test_fresh_force_and_failure(self):
        self.run_check()
        before = (self.dir / "theatre-levels.json").read_bytes()
        later = NOW + timedelta(hours=1)
        self.assertEqual(self.run_check(now=later), "fresh")
        for reply in (DraftError("quota"), "not json", '{"theatres": {}}'):
            with self.assertRaises(DraftError):
                self.run_check(reply, now=later, force=True)
        self.assertEqual((self.dir / "theatre-levels.json").read_bytes(), before)
        self.assertEqual(self.run_check(now=later, force=True), "written")


class DeltaTests(unittest.TestCase):
    ref = {"title": "Drone strike hits Basra depot", "url": "https://example.com/new", "publisher": "Reuters"}

    def result(self, level, refs=(), reasons=(), criterion="c"):
        return {"level": level, "refs": list(refs), "reasons": list(reasons), "criterion": criterion}

    def test_delta_sentences_are_deterministic(self):
        old = {"level": 3, "refs": [{"url": "https://example.com/old"}], "criterion": "c"}
        self.assertEqual(tl.make_delta(old, self.result(4, [self.ref])),
                         "Raised from 3 to 4. New: Reuters, Drone strike hits Basra depot.")
        self.assertEqual(tl.make_delta(old, self.result(2)), "Lowered from 3 to 2.")
        self.assertIn("held by the 14-day rule", tl.make_delta(old, self.result(3, reasons=["held at 3: x"])))
        self.assertEqual(tl.make_delta(old, self.result(3, [{"url": "https://example.com/old"}])),
                         "Unchanged at level 3. No new reports cited.")
        self.assertIn("Basis reworded", tl.make_delta(old, self.result(3, [{"url": "https://example.com/old"}], criterion="d")))
        self.assertEqual(tl.make_delta({"level": None}, self.result(4)), "First assessment: level 4.")
        self.assertEqual(tl.make_delta(old, self.result(None)), "No assessment this run; was level 3.")

    def test_run_writes_a_delta_for_every_theatre(self):
        run = RunTests("test_writes_comparison_and_history_without_touching_desk")
        run.setUp()
        try:
            run.run_check()
            out = json.loads((run.dir / "theatre-levels.json").read_text())
            self.assertTrue(all(isinstance(t["delta"], str) and t["delta"] for t in out["theatres"].values()))
            self.assertTrue(out["theatres"]["iraq"]["delta"].startswith("First assessment: level 4."))
        finally:
            run.temp.cleanup()


class HistoryTests(unittest.TestCase):
    def test_ledger_seeds_appends_and_dedupes(self):
        def desk(level, previous, at):
            snap = {"theatres": {"gulf": {"level": level, "prev": previous, "changedAt": at}, "iraq": {"level": 3}}}
            return {"cols": {"snapshot": [["latest", snap]]}}
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / "history.json")
            read = lambda: json.loads(Path(path).read_text())["changes"]
            sync_desk.record_level_history(desk(4, 3, ago(days=2)), path, NOW)
            sync_desk.record_level_history(desk(4, 3, ago(days=2)), path, NOW)
            self.assertEqual(len(read()), 1)
            sync_desk.record_level_history(desk(5, 4, ago(hours=1)), path, NOW)
            self.assertEqual([r["to"] for r in read()], [5, 4])


class ReplyTests(unittest.TestCase):
    def test_wrapper_is_optional_and_failures_describe_the_reply(self):
        for text in ('{"theatres": {"iraq": {"level": 3}}}', '{"iraq": {"level": 3}}'):
            self.assertEqual(tl.read_reply(text, ("iraq",))["iraq"]["level"], 3)
        with self.assertRaisesRegex(DraftError, "characters; starts"):
            tl.read_reply('{"theatres": {"iraq": {"level": 3', ("iraq",))


class IndependenceTests(unittest.TestCase):
    def test_prompt_carries_no_prior_levels(self):
        prompt = tl.build_prompt({key: [] for key in tl.THEATRE_IDS})
        self.assertNotIn("published level", prompt)
        self.assertNotIn("previous automated", prompt)


class DriftTests(unittest.TestCase):
    def test_criteria_match_the_page(self):
        page = (tl.ROOT / "index.html").read_text(encoding="utf-8")
        levels = json.loads(re.search(r"^const LVDEF=(\[.*\]);$", page, re.M).group(1))
        self.assertEqual(tuple(levels[1:]), tl.CRITERIA)


if __name__ == "__main__":
    unittest.main()
