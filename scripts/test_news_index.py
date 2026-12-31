"""Tests for the story index: milestones, evidence labels, impact, primary records and the slim news.json (no network)."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import news_index as N  # noqa: E402
import story_summaries as S  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
NOW = datetime(2026, 12, 16, 20, 0, tzinfo=timezone.utc)


def row(title, source, minutes, url=None, label="regional", grade="B3", **extra):
    stamp = f"2026-12-16T{18 + minutes // 60:02d}:{minutes % 60:02d}:00Z"
    return {"t": stamp, "title": title, "source": source, "url": url or f"https://{source.lower().replace(' ', '')}.example/{minutes}",
            "label": label, "grade": grade, "eventKey": "ev1", **extra}


def event_for(rows, **extra):
    timeline = [{"t": r["t"], "source": r["source"], "grade": r["grade"], "title": r["title"], "url": r["url"]} for r in rows[:2]]
    return {"key": "ev1", "title": rows[0]["title"], "theatre": "redsea", "tag": "Conflict", "countries": ["YE"],
            "entities": ["Houthis"], "timeline": timeline, "items": [r["url"] for r in rows],
            "evidence": {"status": "confirmed", "newsrooms": 2, "independentCount": 2, "official": False, "partisanOnly": False,
                         "outlets": 2, "origins": 0, "confirmers": ["A", "B"]}, **extra}


class EvidenceLabel(unittest.TestCase):
    def test_labels_follow_the_collector_status(self):
        label = N.evidence_label
        self.assertEqual(label({"status": "confirmed", "independentCount": 3}), "Corroborated by 3 newsrooms")
        self.assertEqual(label({"status": "confirmed", "official": True}), "Official record")
        self.assertEqual(label({"status": "attributed", "speaker": "Iran"}), "Attributed to Iran, not independently confirmed")
        self.assertEqual(label({"status": "claimed", "partisanOnly": True}), "Unverified claim · Partisan or state media only")
        self.assertEqual(label({"status": "claimed"}), "Claim, not confirmed")
        self.assertEqual(label({"status": "reported", "independentCount": 1, "outlets": 1}), "Single source")
        self.assertEqual(label({"status": "reported", "independentCount": 1, "outlets": 4}), "Reported by 4 outlets, one origin")
        self.assertEqual(label({}), "")


class Milestones(unittest.TestCase):
    def kinds(self, rows):
        marks = N.milestones(rows)
        return [marks[r["url"]] for r in sorted(rows, key=lambda r: r["t"])]

    def test_first_confirmation_official_and_correction(self):
        rows = [row("Tanker sinks off Djibouti", "gCaptain", 0), row("Tanker down in Gulf of Aden", "gCaptain", 5),
                row("Lloyd's List: tanker sunk", "Lloyds List", 10), row("UKMTO notice 229", "UKMTO", 20, label="official", url="https://www.ukmto.org/notice"),
                row("Correction: tanker was Saudi-linked, not Greek", "Reuters", 30)]
        self.assertEqual([k for k, _ in self.kinds(rows)], ["first", "update", "confirmation", "official", "correction"])

    def test_number_change_reports_the_rise_and_ignores_conflicting_lower_tolls(self):
        rows = [row("Strike leaves 2 dead in Sanaa", "A", 0), row("Strike kills at least 4 in Sanaa", "B", 5),
                row("Sanaa strike: 3 dead, officials say", "C", 10), row("Four crew missing after tanker attack", "D", 15),
                row("Six crew missing after tanker attack", "E", 20)]
        result = self.kinds(rows)
        self.assertEqual(result[1], ("number-change", "deaths 2 to 4"))
        self.assertEqual(result[2][0], "update")                 # 3 is not above 4, so no change is claimed
        self.assertEqual(result[4], ("number-change", "missing 4 to 6"))

    def test_stated_counts_read_digits_and_words(self):
        self.assertEqual(N.stated_counts("Four crew missing, 12 wounded and 2 dead"), {"missing": 4, "injured": 12, "deaths": 2})
        self.assertEqual(N.stated_counts("Talks resume in Muscat"), {})

    def test_timeline_keeps_milestones_even_when_the_collector_trimmed_them(self):
        rows = [row("Tanker sinks off Djibouti", "gCaptain", 0), row("Update on tanker", "gCaptain", 5),
                row("Later update", "gCaptain", 15), row("Official notice", "UKMTO", 25, label="official", url="https://www.ukmto.org/notice"),
                row("Newest update", "gCaptain", 35)]
        event = event_for(rows)   # its stored timeline holds only the first two reports
        timeline = N.milestone_timeline(event, rows)
        kinds = {e["url"]: e["kind"] for e in timeline}
        self.assertEqual(kinds[rows[3]["url"]], "official")
        self.assertEqual([e["t"] for e in timeline], sorted(e["t"] for e in timeline))
        self.assertLessEqual(len(timeline), N.MAX_TIMELINE)

    def test_milestones_exist_on_every_event_with_three_reports(self):
        rows = [row("Tanker sinks off Djibouti", "gCaptain", 0), row("Tanker hit", "Maritime Executive", 5), row("Tanker lost", "Gulf News", 9)]
        event = N.annotate_event(event_for(rows), rows)
        self.assertTrue({"first", "confirmation"} <= {e["kind"] for e in event["timeline"]})


class Impact(unittest.TestCase):
    def test_impact_block_for_a_red_sea_event(self):
        rows = [row("Houthi drone hits tanker near Bab el-Mandeb, Brent rises", "gCaptain", 0)]
        block = N.annotate_event(event_for(rows), rows)["impact"]
        self.assertEqual(block["theatre"], "redsea")
        self.assertEqual(block["tv"], "redsea")
        self.assertEqual(block["geo"], {"lon": 42.5, "lat": 15.5, "zoom": 5.5, "layer": "shipping"})
        self.assertIn({"id": "brent", "why": "Oil price risk"}, block["markets"])
        self.assertTrue(block["scenarios"] and all(s["set"] == "redsea" for s in block["scenarios"]))
        self.assertIn("Bab el-Mandeb", [s["indicator"] for s in block["scenarios"]])
        self.assertEqual(block["countries"], ["YE"])

    def test_falling_story_marks_the_direction_lower(self):
        rows = [row("Shipping resumes through Bab el-Mandeb after ceasefire", "gCaptain", 0)]
        self.assertEqual({s["direction"] for s in N.annotate_event(event_for(rows), rows)["impact"]["scenarios"]}, {"lower"})

    def test_theatre_without_a_scenario_set_has_none(self):
        rows = [row("Libya's NOC reports output at 1.4 million barrels", "Reuters", 0)]
        block = N.annotate_event(event_for(rows, theatre="libya"), rows)["impact"]
        self.assertEqual(block["scenarios"], [])
        self.assertEqual(block["tv"], "all")

    def test_rules_match_the_fixture_shared_with_javascript(self):
        rules = N.compiled_rules()
        cases = json.load(open(os.path.join(ROOT, "tests", "fixtures", "impact-parity.json")))["cases"]
        for case in cases:
            self.assertEqual([r["id"] for r in rules["indicators"] if r["_text"].search(case["text"])], case["indicators"], case["text"])
            self.assertEqual([r["id"] for r in rules["markets"] if r["_text"].search(case["text"])], case["markets"], case["text"])


class PrimaryRecords(unittest.TestCase):
    def test_curated_records_and_official_reports_come_from_data(self):
        curated = N.curated_records()
        raw = N.load_json("primary-records.json", {})["records"]
        self.assertEqual(len(curated), len(raw))
        self.assertGreaterEqual(len(curated), 5)
        jmic = [url for url, rec in curated.items() if rec["label"].startswith("JMIC advisory 127")]
        self.assertEqual(len(jmic), 2)
        self.assertEqual(N.primary_records([{"url": url} for url in jmic]), [curated[jmic[0]]])
        report = next(url for url in curated if "stripes.com" in url)
        rows = [row("Senate vote", "Stripes", 0, url=report + "?utm_source=x"), row("OFAC notice", "OFAC", 5, label="official",
                                                                                      url="https://ofac.treasury.gov/notice")]
        records = N.primary_records(rows)
        self.assertEqual(records[0], curated[report])
        self.assertEqual(records[1], {"label": "Official record · OFAC", "url": "https://ofac.treasury.gov/notice"})
        self.assertEqual(N.primary_records([row("Plain report", "Reuters", 0)]), [])


class SlimIndex(unittest.TestCase):
    def feed(self):
        rows = [row("Tanker sinks off Djibouti", "gCaptain", 0, sourceId="s1"), row("Tanker hit", "Maritime Executive", 5),
                row("اخبار", "Arab News", 9)]
        return {"updated": "2026-12-16T19:00:00Z", "checkedAt": "2026-12-16T19:00:00Z", "sources": {"usable": 3, "reachable": 3, "x": 1},
                "events": [event_for(rows)], "items": rows + [{**rows[0], "eventKey": "other", "url": "https://x.example/unrelated"}]}

    def test_events_point_at_reports_once_and_timeline_entries_resolve(self):
        doc = N.build(self.feed(), NOW)
        self.assertEqual(doc["version"], 1)
        self.assertEqual(doc["sources"], {"usable": 3, "reachable": 3})
        event = doc["events"][0]
        self.assertNotIn("items", event)
        self.assertEqual(len(doc["items"]), 3)
        self.assertEqual(len({x["url"] for x in doc["items"]}), 3)
        for entry in event["timeline"]:
            self.assertIn(entry["i"], range(len(doc["items"])))
        self.assertEqual(event["arabicCount"], 1)
        self.assertEqual(event["evidence"]["label"], "Corroborated by 2 newsrooms")

    def test_large_index_keeps_summaries_and_only_complete_resolvable_timelines(self):
        feed = self.feed()
        event = feed["events"][0]
        event["note"] = {"text": "x" * (N.INDEX_BUDGET + 10_000)}
        event["summary"] = {"text": "Tanker sinks", "url": feed["items"][0]["url"]}
        doc = N.build(feed, NOW)
        self.assertEqual(doc["details"], "feed.json")
        self.assertEqual(doc["events"][0]["summary"], event["summary"])
        self.assertEqual(len(event["note"]["text"]), N.INDEX_BUDGET + 10_000)
        self.assertEqual([doc["items"][p["i"]]["url"] for p in doc["events"][0]["timeline"]],
                         [p["url"] for p in event["timeline"]])

    def test_index_generated_from_committed_feed_stays_small(self):
        # Exercise the same writer as the headline job. The checked-in snapshot
        # may still have been produced by the previous release of the generator.
        with open(os.path.join(ROOT, "data", "feed.json"), encoding="utf-8") as f:
            feed = json.load(f)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "news.json")
            N.refresh(feed, path, NOW)
            self.assertLess(os.path.getsize(path), N.INDEX_BUDGET)
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        self.assertEqual([e["key"] for e in doc["events"]], [e["key"] for e in feed["events"]])
        self.assertGreaterEqual(sum(bool(e.get("summary")) for e in doc["events"]), .75 * len(doc["events"]))
        if any((e.get("note") or {}).get("text") for e in feed["events"]):   # a line of context fits some stories only
            self.assertTrue(any(e.get("note") and e.get("severity") and e.get("theatre") for e in doc["events"]))
        reports = {r["url"]: r for r in feed["items"]}
        for item in doc["items"]:
            for key in ("t", "title", "source", "theatre", "grade", "eventKey", "reportingOrigin", "approvedUpdate"):
                if reports[item["url"]].get(key):
                    self.assertEqual(item[key], reports[item["url"]][key])

    def test_committed_index_has_summary_coverage(self):
        path = os.path.join(ROOT, "data", "news.json")
        if not os.path.exists(path):
            self.skipTest("data/news.json is written by the headline job")
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
        self.assertEqual(doc["version"], 1)
        listed = sum(1 for e in doc["events"] if e.get("summary"))
        self.assertGreaterEqual(listed / max(1, len(doc["events"])), 0.75)


class Precedence(unittest.TestCase):
    def test_summary_precedence_reviewed_publisher_article_preview(self):
        base = [row("Tanker sinks off Djibouti", "gCaptain", 0, sourceId="s1")]
        doc = {"stories": {"ev1": {"text": "Publisher text", "kind": "publisher", "publisher": "gCaptain", "url": base[0]["url"]}}}
        feed = {"events": [{"key": "ev1"}], "items": base, "publisherPreviews": {"s1": ["v", "t", "Preview text of the report"]}}
        self.assertEqual(S.attach(feed, doc), 1)
        self.assertEqual(feed["events"][0]["summary"]["kind"], "publisher")
        feed["items"] = [{**base[0], "approvedUpdate": {"text": "Reviewed claim", "claimId": "c"}}]
        S.attach(feed, doc)
        self.assertEqual((feed["events"][0]["summary"]["kind"], feed["events"][0]["summary"]["text"]), ("reviewed", "Reviewed claim"))
        feed["items"] = base
        S.attach(feed, {"stories": {}})
        self.assertEqual((feed["events"][0]["summary"]["kind"], feed["events"][0]["summary"]["text"]), ("preview", "Preview text of the report"))
        feed["publisherPreviews"] = {}
        self.assertEqual(S.attach(feed, {"stories": {}}), 0)
        self.assertNotIn("summary", feed["events"][0])
        self.assertEqual(S.PRECEDENCE, ("reviewed", "publisher", "article", "preview"))


if __name__ == "__main__":
    unittest.main()


def test_zero_independent_origins_never_falls_back_to_outlet_count():
    assert N.evidence_label({"status": "reported", "newsrooms": 3, "independentCount": 0}) == "Reported, no independent confirmation"
