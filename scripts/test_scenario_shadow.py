import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import scenario_shadow as ss
from ai_drafts import iso

NOW = datetime(2026, 12, 10, 12, tzinfo=timezone.utc)


def row(rid, grade="B2", origin="Reuters", title="Strike on tanker reported", note="", label=""):
    return {"id": rid, "grade": grade, "label": label, "origin": origin, "title": title, "note": note,
            "publishedAt": iso(NOW - timedelta(hours=3)), "url": f"https://example.com/{rid}", "publisher": origin}


SCENARIO = {"title": "US-Iran war", "question": "Escalate, stall or settle?", "cases": [
    {"id": "base", "name": "Stalemate", "prob": 48, "signposts": [{"text": "Escorted transits rise", "status": "watch"}]},
    {"id": "esc", "name": "Escalation", "prob": 36, "signposts": []},
    {"id": "settle", "name": "Settlement", "prob": 16, "signposts": [{"text": "Talks scheduled", "status": "absent"}]},
]}


def proposal(base, esc, settle, refs=(1,), **extra):
    return {"cases": {cid: {"prob": p, "refs": list(refs), "note": "Reuters reports a strike."}
                      for cid, p in (("base", base), ("esc", esc), ("settle", settle))}, **extra}


class ReviewRules(unittest.TestCase):
    def review(self, prop, rows):
        return ss.review(SCENARIO, prop, {r["id"]: r for r in rows})

    def test_supported_move_is_kept_with_its_sources(self):
        result = self.review(proposal(40, 44, 16), [row(1)])
        self.assertEqual(result["proposed"], {"base": 40, "esc": 44, "settle": 16})
        self.assertEqual(result["cases"]["esc"]["refs"][0]["url"], "https://example.com/1")
        self.assertEqual(result["reasons"], [])

    def test_probabilities_must_add_up_to_100(self):
        result = self.review(proposal(48, 36, 20), [row(1)])
        self.assertIsNone(result["proposed"])
        self.assertIn("add up to 104", result["reasons"][0])

    def test_large_or_unsupported_moves_are_refused(self):
        too_far = self.review(proposal(30, 54, 16), [row(1)])
        self.assertIsNone(too_far["proposed"])
        self.assertIn("more than 15", " ".join(too_far["reasons"]))
        weak = self.review(proposal(40, 44, 16), [row(1, grade="C3")])
        self.assertIsNone(weak["proposed"])
        self.assertIn("evidence rule", " ".join(weak["reasons"]))
        # Small adjustments still require a report on undated sets.
        small = self.review(proposal(46, 38, 16, refs=()), [row(1)])
        self.assertIsNone(small["proposed"])
        self.assertIn("without a report", small["reasons"][0])

    def test_state_line_needs_evidence_and_grounded_numbers(self):
        good = self.review(proposal(46, 38, 16, state={"text": "Strikes hit a tanker.", "refs": [1]}), [row(1)])
        self.assertEqual(good["state"]["text"], "Strikes hit a tanker.")
        self.assertEqual(good["state"]["refs"][0]["url"], "https://example.com/1")
        weak = self.review(proposal(46, 38, 16, state={"text": "Strikes hit a tanker.", "refs": [1]}), [row(1, grade="C3")])
        self.assertNotIn("state", weak)
        made_up = self.review(proposal(46, 38, 16, state={"text": "Strikes hit 9 tankers.", "refs": [1]}), [row(1)])
        self.assertNotIn("state", made_up)

    def test_an_estimate_cannot_move_the_odds_or_a_signpost(self):
        count = row(1, grade="", label="estimate")
        self.assertIsNone(self.review(proposal(38, 46, 16), [count])["proposed"])
        self.assertIsNone(self.review(proposal(45, 39, 16), [count])["proposed"])   # small steps add up
        self.assertIsNone(self.review(proposal(45, 39, 16, refs=()), [count])["proposed"])   # nor by citing nothing
        self.assertIsNotNone(self.review(proposal(48, 36, 16), [count])["proposed"])
        self.assertIsNotNone(self.review(proposal(45, 39, 16, refs=(1, 2)), [count, row(2)])["proposed"])
        posts = [{"case": "settle", "n": 1, "status": "seen", "refs": [1]}]
        self.assertEqual(self.review(proposal(48, 36, 16, signposts=posts), [count])["signposts"], [])

    def test_estimates_are_never_crowded_out(self):
        reports = [dict(row(i), publishedAt=iso(NOW)) for i in range(2, 60)]
        count = dict(row(1, grade="", label="estimate"), publishedAt=iso(NOW - timedelta(days=2)))
        picked = ss.evidence_for("iran", {"hormuz": [*reports, count]})
        self.assertEqual((picked[0]["id"], len(picked)), (1, ss.PER_SET + 1))
        prompt = ss.build_prompt("iran", SCENARIO, picked)
        self.assertIn("more than 15 points", prompt)
        self.assertNotIn("{", prompt.split("Using only these reports")[1].split("Reply as")[0])

    def test_signpost_changes_need_evidence(self):
        posts = [{"case": "settle", "n": 1, "status": "seen", "refs": [1]},
                 {"case": "base", "n": 1, "status": "seen", "refs": [2]}]
        result = self.review(proposal(48, 36, 16, signposts=posts), [row(1), row(2, grade="C4")])
        self.assertEqual([(p["case"], p["proposed"]) for p in result["signposts"]], [("settle", "seen")])

    def test_note_with_unsupported_numbers_is_dropped(self):
        prop = proposal(40, 44, 16)
        prop["cases"]["esc"]["note"] = "Twelve tankers hit, 40% of traffic stopped."
        prop["cases"]["base"]["note"] = "40% of traffic stopped."
        rows = [row(1, title="Strikes stop 40% of traffic")]
        result = self.review(prop, rows)
        self.assertEqual(result["cases"]["base"]["note"], "40% of traffic stopped.")
        prop["cases"]["base"]["note"] = "55% of traffic stopped."
        self.assertEqual(self.review(prop, rows)["cases"]["base"]["note"], "")


class FakeModels:
    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def complete(self, prompt, max_tokens, task):
        self.prompts.append(prompt)
        return json.dumps(self.reply), "google/test"


class RunTests(unittest.TestCase):
    def test_writes_a_shadow_comparison_without_touching_the_desk(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            desk = {"cols": {"scenarios": [["iran", SCENARIO]]}}
            (data / "desk.json").write_text(json.dumps(desk))
            item = {"title": "US strikes Iranian port", "url": "https://example.com/a", "source": "Reuters",
                    "publishedAt": iso(NOW - timedelta(hours=2)), "grade": "B2", "theatre": "iran"}
            (data / "feed.json").write_text(json.dumps({"items": [item]}))
            models = FakeModels(proposal(40, 44, 16))
            self.assertEqual(ss.run(models, NOW, data, force=True), "written")
            out = json.loads((data / "scenario-shadow.json").read_text())
            self.assertEqual((out["mode"], out["summary"]["differ"]), ("shadow", 1))
            self.assertEqual(out["sets"]["iran"]["published"]["esc"], 36)
            self.assertEqual(json.loads((data / "desk.json").read_text()), desk)
            self.assertEqual(ss.run(models, NOW + timedelta(hours=1), data), "fresh")

    def test_a_set_without_a_reply_does_not_lose_the_others(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            (data / "desk.json").write_text(json.dumps({"cols": {"scenarios": [["iran", SCENARIO], ["redsea", SCENARIO]]}}))
            items = [{"title": title, "url": f"https://example.com/{key}", "source": "Reuters", "theatre": key,
                      "publishedAt": iso(NOW - timedelta(hours=2)), "grade": "B2"}
                     for key, title in (("iran", "US strikes Iranian port"), ("redsea", "Houthi strike on Saudi port"))]
            (data / "feed.json").write_text(json.dumps({"items": items}))
            models = FakeModels(proposal(40, 44, 16))
            answer, calls = models.complete, []

            def complete(*args, **kwargs):
                calls.append(1)
                if len(calls) != 1:
                    raise ss.NoReply("slow")
                return answer(*args, **kwargs)

            models.complete = complete
            self.assertEqual(ss.run(models, NOW, data, force=True), "written")
            sets = json.loads((data / "scenario-shadow.json").read_text())["sets"]
            self.assertEqual([bool(s["proposed"]) for s in sets.values()], [True, False])
            with self.assertRaises(ss.DraftError):   # nobody answered: the previous review stays
                ss.run(models, NOW, data, force=True)


if __name__ == "__main__":
    unittest.main()


def test_serialize_source_identity_and_direction_for_adoption():
    post = dict(case="base", n=1, status="seen", direction="supports", refs=[1])
    report = row(1)
    def run(posts):
        return ss.review(SCENARIO, proposal(48, 36, 16, signposts=posts), {1: report})
    sign = run([post])["signposts"][0]
    assert sign["priorDirection"] == "unclear"
    assert all(sign["refs"][0][k] == report[k] for k in ("label", "origin", "grade"))
    assert not run([post, dict(post, status="absent")])["signposts"]
    assert not run([dict(post, n=True)])["signposts"]
