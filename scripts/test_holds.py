"""A held URL must not survive in anything the pipeline publishes: desk rows, drafts, level checks,
research rows, the situation shadow record and the archives."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(__file__))
import ai_drafts  # noqa: E402
import archive_briefings  # noqa: E402
import event_monitor  # noqa: E402
import fetch_feeds as F  # noqa: E402
import refresh_research  # noqa: E402
import sync_desk  # noqa: E402
import scenario_shadow  # noqa: E402
import theatre_levels  # noqa: E402

HELD = "https://wire.example/held-story"
OK = "https://wire.example/fine-story"
HOLDS = F.Holds({F.moderation_url(HELD)})
NOW = datetime(2026, 12, 9, 12, tzinfo=timezone.utc)


def desk():
    return {"asOf": "2026-12-09T10:00:00Z", "cols": {
        "snapshot": [["latest", {"updated": "2026-12-09T10:00:00Z", "theatres": {}}]],
        "news": [["a", {"title": "Held story", "url": HELD + "?utm_source=x"}], ["b", {"title": "Fine story", "url": OK}]],
        "research": [["r1", {"title": "Held paper", "url": HELD}], ["r2", {"title": "Fine paper", "url": OK}]],
        "regwire": [["w1", {"title": "Reg", "url": OK}]],
        "briefs": [["2026-12-09", {"bottomLine": "x", "sources": [{"t": "Held", "url": HELD}]}],
                   ["2026-12-08", {"bottomLine": "y", "sources": [{"t": "Fine", "url": OK}]}]],
        "reports": [["rep", {"title": "Deep dive", "evidence": [{"url": HELD}]}]],
    }}


class Helper(unittest.TestCase):
    def test_mentions_held_finds_nested_urls_and_ignores_clean_documents(self):
        self.assertTrue(F.mentions_held({"a": [{"b": {"url": HELD}}]}, HOLDS))
        self.assertFalse(F.mentions_held({"a": [{"url": OK}], "text": HELD}, HOLDS))
        self.assertFalse(F.mentions_held({"url": HELD}, F.Holds()))


class SyncDeskHolds(unittest.TestCase):
    def test_apply_holds_removes_held_rows_and_withholds_documents_citing_them(self):
        doc = desk()
        self.assertEqual(sync_desk.apply_holds(doc, HOLDS), 4)
        cols = doc["cols"]
        self.assertEqual([k for k, _ in cols["news"]], ["b"])
        self.assertEqual([k for k, _ in cols["research"]], ["r2"])
        self.assertEqual([k for k, _ in cols["briefs"]], ["2026-12-08"])
        self.assertEqual(cols["reports"], [])
        self.assertEqual(cols["regwire"], desk()["cols"]["regwire"])

    def test_no_holds_changes_nothing(self):
        doc = desk()
        self.assertEqual(sync_desk.apply_holds(doc, F.Holds()), 0)
        self.assertEqual(doc, desk())

    def test_a_held_row_cannot_return_through_the_merge(self):
        merged = sync_desk.merge_desk(desk(), desk())
        sync_desk.apply_holds(merged, HOLDS)
        self.assertNotIn(HELD, json.dumps(merged))

    def run_in_tmp(self, published, candidate, env):
        old_cwd, old_env, old_argv = os.getcwd(), os.environ.get("MENA_HELD_NEWS_URLS"), sys.argv
        with tempfile.TemporaryDirectory() as tmp:
            os.chdir(tmp)
            try:
                os.makedirs("data")
                if published is not None:
                    json.dump(published, open("data/desk.json", "w"))
                if candidate is not None:
                    json.dump(candidate, open("cand.json", "w"))
                os.environ["MENA_HELD_NEWS_URLS"] = env
                sys.argv = ["sync_desk.py", "cand.json"]
                sync_desk.main()
                return json.load(open("data/desk.json"))
            finally:
                os.chdir(old_cwd)
                sys.argv = old_argv
                if old_env is None:
                    os.environ.pop("MENA_HELD_NEWS_URLS", None)
                else:
                    os.environ["MENA_HELD_NEWS_URLS"] = old_env

    def test_main_publishes_without_held_rows_even_when_the_candidate_is_newer(self):
        newer = desk()
        newer["asOf"] = "2026-12-09T12:00:00Z"
        out = self.run_in_tmp(desk(), newer, json.dumps([HELD]))
        self.assertNotIn(HELD, json.dumps(out))
        self.assertIn(OK, json.dumps(out))

    def test_main_scrubs_the_published_desk_when_no_candidate_arrives(self):
        out = self.run_in_tmp(desk(), None, json.dumps([HELD]))
        self.assertNotIn(HELD, json.dumps(out))

    def test_main_scrubs_a_first_publication(self):
        out = self.run_in_tmp(None, desk(), json.dumps([HELD]))
        self.assertNotIn(HELD, json.dumps(out))

    def test_an_invalid_hold_list_fails_closed(self):
        with self.assertRaises(ValueError):
            self.run_in_tmp(desk(), desk(), json.dumps(["not a url"]))


class DraftHolds(unittest.TestCase):
    def write(self, tmp, name, doc):
        Path(tmp, name).write_text(json.dumps(doc), encoding="utf-8")

    def test_insights_brief_and_assessments_citing_a_held_url_are_withdrawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.write(tmp, "ai-insights.json", {"version": 1, "generatedAt": "2026-12-09T11:00:00Z", "expiresAt": "2026-12-09T14:00:00Z",
                                                  "cards": {"hormuz": {"headline": "h"}}, "sources": [{"url": HELD, "title": "t"}]})
            self.write(tmp, "ai-brief.json", {"version": 2, "generatedAt": "2026-12-09T08:00:00Z",
                                               "brief": {"date": "2026-12-09", "sources": [{"t": "x", "url": HELD}]}})
            self.write(tmp, "situation.json", {"events": [
                {"id": "e1", "reports": [{"url": HELD, "title": "Held"}]}, {"id": "e2", "reports": [{"url": OK, "title": "Fine"}]}]})
            self.write(tmp, "situation-assessments.json", {"version": 1, "entries": {"e1": {"what": "a"}, "e2": {"what": "b"}}})
            self.assertEqual(sorted(ai_drafts.withdraw_held_drafts(tmp, HOLDS)),
                             ["ai-brief.json", "ai-insights.json", "situation-assessments.json"])
            insights = json.loads(Path(tmp, "ai-insights.json").read_text())
            self.assertEqual((insights["cards"], insights["sources"]), ({}, []))
            self.assertNotIn("brief", json.loads(Path(tmp, "ai-brief.json").read_text()))
            self.assertEqual(list(json.loads(Path(tmp, "situation-assessments.json").read_text())["entries"]), ["e2"])
            # The stub is old enough that the next run redrafts instead of treating it as fresh.
            self.assertGreater(ai_drafts.now_utc() - ai_drafts.parse_time(insights["generatedAt"]), ai_drafts.INSIGHT_INTERVAL)

    def test_clean_drafts_and_empty_holds_are_left_alone(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = {"version": 1, "generatedAt": "2026-12-09T11:00:00Z", "expiresAt": "2026-12-09T14:00:00Z",
                   "cards": {}, "sources": [{"url": OK}]}
            self.write(tmp, "ai-insights.json", doc)
            self.assertEqual(ai_drafts.withdraw_held_drafts(tmp, HOLDS), [])
            self.assertEqual(ai_drafts.withdraw_held_drafts(tmp, F.Holds()), [])
            self.assertEqual(json.loads(Path(tmp, "ai-insights.json").read_text()), doc)


class LevelCheckHolds(unittest.TestCase):
    def test_a_level_check_citing_a_held_url_is_withdrawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "theatre-levels.json")
            path.write_text(json.dumps({"version": 1, "theatres": {"iran": {"refs": [{"url": HELD}]}}}), encoding="utf-8")
            self.assertFalse(theatre_levels.withdraw_held(tmp, F.Holds()))
            self.assertTrue(theatre_levels.withdraw_held(tmp, HOLDS))
            self.assertEqual(json.loads(path.read_text()), {})
            self.assertFalse(theatre_levels.withdraw_held(tmp, HOLDS))

    def test_a_scenario_review_citing_a_held_url_is_withdrawn(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "scenario-shadow.json")
            body = {"version": 1, "sets": {"iran": {"cases": {"esc": {"refs": [{"url": HELD}]}}}}}
            path.write_text(json.dumps(body), encoding="utf-8")
            self.assertFalse(scenario_shadow.withdraw_held(tmp, F.Holds()))
            self.assertTrue(scenario_shadow.withdraw_held(tmp, HOLDS))
            self.assertEqual(json.loads(path.read_text()), {})


class ResearchAndShadowHolds(unittest.TestCase):
    def test_research_collector_drops_held_publications_old_and_new(self):
        publisher = next(p for p in refresh_research.PUBLISHERS if p.name == "World Politics Review")
        link = "https://www.worldpoliticsreview.com/held-piece/"
        payload = f"""<rss><channel><item><title>Gulf shipping risk rises</title><link>{link}</link>
        <pubDate>Sun, 06 Dec 2026 13:05:00 +0000</pubDate></item></channel></rss>""".encode()
        previous = [{"url": link, "date": "2026-12-05", "title": "Held earlier", "org": publisher.name}]
        held = F.Holds({F.moderation_url(link)})
        state, rows = refresh_research.collect_publisher(publisher, previous, {}, NOW, lambda _u: payload, holds=held)
        self.assertEqual(rows, [])
        _, rows = refresh_research.collect_publisher(publisher, previous, {}, NOW, lambda _u: payload, holds=F.Holds())
        self.assertEqual([row["url"] for row in rows], [link])

    def test_shadow_records_citing_a_held_url_are_removed(self):
        shadow = {"startedAt": "2026-12-01T00:00:00Z", "priorityRecords": {"a": {"url": HELD}, "b": {"url": OK}}}
        out = event_monitor.held_shadow(shadow, HOLDS)
        self.assertEqual(list(out["priorityRecords"]), ["b"])
        self.assertEqual(out["startedAt"], shadow["startedAt"])
        self.assertIs(event_monitor.held_shadow({"priorityRecords": {"b": {"url": OK}}}, HOLDS)["priorityRecords"]["b"]["url"], OK)


class ArchiveHolds(unittest.TestCase):
    def test_archives_exclude_held_items_carried_from_the_previous_archive(self):
        item = {"title": "Held story", "url": HELD, "t": "2026-12-09T09:00:00Z"}
        fine = {"title": "Fine story", "url": OK, "t": "2026-12-09T09:30:00Z"}
        out = archive_briefings.wire_archive({"items": [fine]}, {"items": [item]}, NOW, HOLDS)
        self.assertEqual([row["url"] for row in out["items"]], [OK])
        event = {"id": "e1", "latestReportAt": "2026-12-09T09:00:00Z", "reports": [{"url": HELD, "title": "Held"}]}
        out = archive_briefings.situation_archive({"events": []}, {"events": [event]}, NOW, HOLDS)
        self.assertEqual(out["events"], [])


if __name__ == "__main__":
    unittest.main()
