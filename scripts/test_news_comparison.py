"""Synthetic replay. No models, credentials, network requests or feed writes."""
import copy
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from news_comparison import compare  # noqa: E402


def fixture(count=2):
    feed, results = {"events": [], "items": []}, {}
    for i in range(count):
        key = str(i)
        event = {"key": key, "eventId": "event" + key, "size": 2, "score": 10 - i,
                 "timeline": [], "digestEligible": True, "title": "private"}
        for suffix, hour, kind in [("a", "01", "first"), ("b", "23", "development")]:
            sid = key + suffix
            row = {"eventKey": key, "sourceId": sid, "url": "https://private/" + sid,
                   "t": f"2026-12-20T{hour}:00:00Z", "title": "private"}
            event["timeline"].append({"url": row["url"], "kind": kind})
            results[sid] = {"relation": "new" if suffix == "a" else "change",
                            "parent": "" if suffix == "a" else key + "a", "status": "reported"}
            feed["items"].append(row)
        event["last"] = event["newFactAt"] = row["t"]
        feed["events"].append(event)
    return feed, results


class Comparison(unittest.TestCase):
    def test_rank_uses_one_complete_subset_and_limits_freshness(self):
        feed, results = fixture(8)
        results["0b"]["relation"] = "repeat"
        del results["2b"]
        feed["events"][3]["digestEligible"] = False
        original = copy.deepcopy(feed)
        report = compare(feed, results)
        rank = report["ranking"]
        self.assertEqual(rank["baseline"], ["event0", "event1", "event4", "event5", "event6"])
        self.assertEqual(rank["alternate"], ["event1", "event0", "event4", "event5", "event6"])
        self.assertEqual(rank["adjustments"][0]["alternateGapHours"], 12)
        self.assertEqual(rank["excluded"], {"partial": 1})
        self.assertEqual(report["flags"]["repeatedMilestones"]["examples"], ["0b"])
        self.assertEqual(feed, original)

    def test_missed_changes_and_confirmation_with_delta(self):
        feed, results = fixture()
        for i, relation in enumerate(("denial", "correction")):
            results[str(i) + "b"]["relation"] = relation
            feed["events"][i]["timeline"][1]["kind"] = "confirmation"
        feed["events"][1]["timeline"][1]["delta"] = "private"
        feed["events"][0]["newFactAt"] = feed["items"][0]["t"]
        report = compare(feed, results)
        self.assertEqual(report["flags"]["missedChanges"]["examples"], ["0b"])
        self.assertGreater(report["ranking"]["adjustments"][0]["alternateScore"], 10)

    def test_overmerge_and_split_exclude_both_sides(self):
        feed, results = fixture(3)
        results["0b"].update(relation="new", parent="")
        results["2b"]["parent"] = "1a"
        report = compare(feed, results)
        self.assertEqual(report["flags"]["overmerges"]["examples"], ["0b"])
        self.assertEqual(report["flags"]["splits"]["examples"], ["2b"])
        self.assertEqual(report["ranking"]["excluded"], {"ambiguous": 3})
        self.assertEqual(report["ranking"]["alternate"], [])

    def test_partial_and_disputed_groups(self):
        feed, results = fixture(4)
        results["0b"]["review"] = "unclear"
        results["1b"]["review"] = "change"
        results["2a"]["relation"] = "unclear"
        feed["events"][3]["size"] = 3
        report = compare(feed, results)
        self.assertEqual(report["review"], {"compared": 2, "agreed": 1})
        self.assertEqual(report["ranking"]["baseline"], ["event1"])
        self.assertEqual(compare(feed, {})["ranking"]["compared"], 0)

    def test_review_disputes_parent_despite_matching_relation(self):
        feed, results = fixture()
        results["1b"].update(review="change", reviewParent="0a")
        report = compare(feed, results)
        self.assertEqual(report["review"], {"compared": 1, "agreed": 0})
        self.assertEqual(report["ranking"]["baseline"], ["event0"])

    def test_truncated_timeline_is_not_a_missed_change(self):
        feed, results = fixture()
        feed["events"][0]["timeline"].pop()
        report = compare(feed, results)
        self.assertEqual(report["coverage"]["changesOutsideTimeline"], 1)
        self.assertEqual(report["flags"]["missedChanges"]["count"], 0)

    def test_metadata_only_and_capped_examples(self):
        feed, results = fixture(6)
        for i in range(6):
            results[str(i) + "b"].update(relation="repeat", status="private", review="private", text="private")
        results["private"] = {"relation": "new"}
        report = compare(feed, results)
        self.assertNotIn("private", json.dumps(report))
        self.assertEqual(report["flags"]["repeats"], {"count": 6, "examples": ["0b", "1b"]})
        self.assertEqual(report["coverage"]["evaluated"], 12)


if __name__ == "__main__":
    unittest.main()
