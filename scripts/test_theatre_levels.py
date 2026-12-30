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
        result = self.decide(prior(3), claim(4, (1, 2)), [row(1, "A1"), row(2, published=ago(days=1))])
        self.assertEqual(result["level"], 4)
        self.assertEqual(result["lastMet"]["4"], ago(hours=2))
        self.assertIn("criterion 4 met", result["reasons"])

    def test_evidence_rule(self):
        self.assertEqual(self.decide(prior(3), claim(5), [row(1, "C3")])["level"], None)
        two = [row(1, "C3", origin="A"), row(2, "C3", origin="B")]
        self.assertIsNone(self.decide(prior(3), claim(5, (1, 2)), two)["level"])
        two[1]["title"] = "Witnesses report damage after air strike"
        self.assertEqual(self.decide(prior(3), claim(3, (1, 2)), two)["level"], 3)
        partisan = [row(1, "C3", "partisan", "A"), row(2, "C3", "state", "B")]
        self.assertEqual(self.decide(prior(3), claim(5, (1, 2)), partisan)["level"], None)
        # A report belonging to another theatre is not in rows_by_id and cannot support a claim.
        self.assertEqual(self.decide(prior(3), claim(5, (99,)), [row(1)])["level"], None)

    def test_a_trackers_estimate_informs_but_never_carries_a_level(self):
        count = row(9, "", "estimate", "hormuz.data-tracking.net", "Oil out through Hormuz: 1.1 million barrels a day", published=ago(hours=1))
        self.assertIsNone(self.decide(prior(3), claim(4, (9,)), [count])["level"])
        # Nor beside one weak report, as a second source.
        self.assertIsNone(self.decide(prior(3), claim(4, (1, 9)), [row(1, "C3"), count])["level"])
        # Beside a good one it is cited, but adds no day and does not renew the level.
        result = self.decide(prior(3), claim(4, (1, 9)), [row(1, "A1", published=ago(days=1)), count])
        self.assertEqual((result["level"], len(result["refs"])), (3, 2))
        self.assertEqual(result["lastMet"]["3"], ago(days=1))

    def test_estimates_reach_the_review_first_and_only_when_asked(self):
        feed = {"items": [{"title": "Tanker struck in Hormuz", "url": "https://example.com/a", "source": "Reuters", "theatre": "hormuz",
                           "publishedAt": ago(hours=2), "grade": "B2"}]}
        shipping = {"oilOut": {"through": "2026-12-02", "current": 1_100_000, "tankers": 8}}
        self.assertEqual([r["label"] for r in tl.gather_evidence(feed, {}, {}, set(), NOW)["hormuz"]], [""])
        rows = tl.gather_evidence(feed, {}, {}, set(), NOW, shipping)["hormuz"]
        self.assertEqual([r["label"] for r in rows], ["estimate", ""])
        self.assertEqual(len({r["id"] for r in rows}), 2)
        prompt = tl.build_prompt({key: rows if key == "hormuz" else [] for key in tl.THEATRE_IDS})
        self.assertIn("cannot support a change on their own", prompt)
        self.assertIn("1.1 million barrels a day", prompt)

    def test_breadth_caps_a_claim(self):
        days = lambda *n: [row(i, "B2", origin=o, title=f"Report {o}", published=ago(days=d)) for i, (o, d) in enumerate(zip("ABCD", n), 1)]
        level = lambda rows, top=5: self.decide(prior(2), claim(top, [r["id"] for r in rows]), rows)["level"]
        self.assertEqual(level(days(0, 1, 2, 3)), 5)
        self.assertEqual(level(days(0, 1, 2)), 4)   # three days are not most of a week
        self.assertEqual(level(days(0, 1, 1)), 4)
        self.assertEqual(level(days(0, 0, 0)), 3)
        self.assertEqual(level(days(0, 1, 2), 4), 4)
        one = days(0, 1, 2, 3)
        for r in one:
            r["origin"], r["title"] = "Reuters", "Strike reported"
        self.assertEqual(level(one), 3)
        one[0]["grade"] = "A1"   # an official record stands on its own
        self.assertEqual(level(one), 5)

    def test_five_day_hold(self):
        held = self.decide(prior(5, met_days=4), claim(3), [row(1)])
        self.assertEqual(held["level"], 5)
        self.assertTrue(held["reasons"][0].startswith("held at 5"))
        self.assertEqual(self.decide(prior(5, met_days=6), claim(3), [row(1)])["level"], 3)
        self.assertEqual(self.decide(prior(5, met_days=6), None, [])["level"], None)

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
    @staticmethod
    def titles(rows, theatre, situation=None):
        return [r["title"] for r in tl.gather_evidence({"items": rows}, {}, situation or {}, set(), NOW)[theatre]]

    def test_archived_rows_are_ranked_by_severity(self):
        # Archived rows carry no severity. Scored 0, they ranked a massacre below a conference notice.
        routine = [item(f"https://example.com/r{n}", f"Sudan minister opens trade office number {n} in Port Sudan", hours=n) for n in range(1, 30)]
        grave = item("https://example.com/g", "Drone strike on Darfur market kills 60 civilians", hours=120, theatre="sudan")
        self.assertEqual(self.titles([*routine, grave], "sudan")[0], grave["title"])

    def test_a_summary_mention_does_not_make_evidence(self):
        row = {**item("https://example.com/l", "Hezbollah supporters block Beirut roads", theatre="lebanon"),
               "summary": "The protests follow Houthi attacks in Yemen and talks in Cairo."}
        self.assertEqual(self.titles([row], "lebanon"), [row["title"]])
        for other in ("redsea", "nile", "gulf"):
            self.assertEqual(self.titles([row], other), [])

    def test_off_topic_rows_are_not_evidence(self):
        rows = [item("https://example.com/1", "Over 3,000 killed in road accidents in Algeria", theatre="libya"),
                item("https://example.com/2", "US judge pauses Trump bid to deport Somali refugees", theatre="nile"),
                item("https://example.com/3", "Wall Street gains, oil dips after US inflation report")]
        evidence = tl.gather_evidence({"items": rows}, {}, {}, set(), NOW)
        self.assertEqual([k for k, v in evidence.items() if v], [])

    def test_a_stale_archive_tag_does_not_override_the_headline(self):
        row = item("https://example.com/k", "Kataib Hezbollah fighters leave base", theatre="lebanon")
        self.assertEqual((self.titles([row], "iraq"), self.titles([row], "lebanon")), ([row["title"]], []))

    def test_one_shipping_notice_counts_once_and_not_against_the_gulf_states(self):
        notice = {**item("https://example.com/n", "UKMTO #267 · Attack · Gulf of Oman", theatre="hormuz", grade="A1"),
                  "label": "official", "summary": "A tanker reported being hit 20nm north of Sohar, Oman."}
        off_basra = {**notice, "url": "https://example.com/b", "title": "UKMTO #266 · Attack · Northern Arabian Gulf",
                     "summary": "A tanker was struck 12nm south of Al Faw, Iraq."}
        copy = {"events": [{"id": "e", "scope": "hormuz", "reports": [
            {"title": notice["title"], "url": "https://example.com/copy", "publisher": "UKMTO", "kind": "official",
             "publishedAt": notice["publishedAt"], "excerpt": notice["summary"]}]}]}
        rows = [notice, off_basra, item("https://example.com/t", "Tanker struck off Oman, crew safe")]
        self.assertEqual(self.titles(rows, "hormuz", copy).count(notice["title"]), 1)
        self.assertEqual(self.titles(rows, "gulf", copy), [])
        self.assertEqual(self.titles(rows, "iraq", copy), [off_basra["title"]])

    def test_the_week_and_the_latest_news_are_both_represented(self):
        busy = [item(f"https://example.com/b{n}", f"Iran strike kills {n + 10} at alpha{n} beta{n} gamma{n} delta{n}", hours=n / 4, theatre="iran") for n in range(1, 41)]
        week = [item(f"https://example.com/w{n}", f"Isfahan strike kills {n + 10} at alpha{n} beta{n} gamma{n} delta{n}", hours=24 * n, theatre="iran") for n in range(2, 6)]
        calm = item("https://example.com/c", "Iran and US agree to halt strikes, Oman foreign minister says", hours=0.1, theatre="iran")
        rows = tl.gather_evidence({"items": [*busy, *week, calm]}, {}, {}, set(), NOW)["iran"]
        self.assertEqual(len(rows), tl.PER_THEATRE)
        self.assertGreaterEqual(len({r["publishedAt"][:10] for r in rows}), 5)
        self.assertIn(calm["title"], [r["title"] for r in rows])

    def test_a_quiet_theatre_shows_politics_before_events_only_weak_sources_report(self):
        politics = [item(f"https://example.com/q{n}", f"Libya council{n} names envoy{n} chair{n}", hours=n, theatre="libya") for n in range(1, 30)]
        rumours = [item(f"https://example.com/r{n}", f"Libya militia{n} attacks depot{n} hangar{n}", hours=n, grade="C3", theatre="libya") for n in range(1, 30)]
        rows = tl.gather_evidence({"items": [*rumours, *politics]}, {}, {}, set(), NOW)["libya"]
        self.assertEqual(sum(tl.strong(r) for r in rows), tl.PER_THEATRE - 2)
        self.assertEqual(len(rows), tl.PER_THEATRE)

    def test_the_gravest_event_of_a_busy_day_is_always_shown(self):
        # Three newer strikes on the same day used to take its places, and the similarity rule could drop it as a repeat.
        grave = item("https://example.com/300", "Israeli strike kills 300 in Gaza", hours=9, theatre="levant")
        later = [item(f"https://example.com/s{n}", f"Israeli strike kills {n + 10} in Gaza", hours=n / 4, theatre="levant") for n in range(1, 9)]
        self.assertEqual(self.titles([*later, grave], "levant")[0], grave["title"])

    def test_the_drafting_models_reading_of_a_story_comes_before_the_headline_rule(self):
        fair = item("https://example.com/f", "Libya opens craft fair in Tripoli", theatre="libya")
        ruling = {**item("https://example.com/r", "Libya opens talks in Tripoli", theatre="libya"), "offTheatre": True, "aiOverrides": {"offTheatre": False}}
        self.assertEqual(self.titles([fair, ruling], "libya"), [fair["title"]])

    def test_a_report_the_situation_monitor_placed_needs_no_place_in_its_headline(self):
        event = {"id": "e", "scope": "hormuz", "reports": [
            {"title": "US Navy carries out eighth enforcement strike", "url": "https://example.com/g", "publisher": "gCaptain",
             "kind": "trade", "publishedAt": tl.iso(NOW - timedelta(hours=2)), "excerpt": "The strike took place in the Gulf of Oman."}]}
        self.assertEqual(self.titles([], "hormuz", {"events": [event]}), ["US Navy carries out eighth enforcement strike"])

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

    def complete(self, prompt, max_tokens, task):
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
        self.reply = json.dumps({"theatres": {"iraq": claim(4, (evidence["iraq"][0]["id"],)), "sudan": {"level": None}}})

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
        self.assertEqual(out["theatres"]["iraq"]["level"], 3)
        self.assertEqual(out["summary"], {"agree": 1, "higher": 2, "lower": 0, "unassessed": 8})  # iraq claim capped at 3, hormuz floor there and in Iran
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
