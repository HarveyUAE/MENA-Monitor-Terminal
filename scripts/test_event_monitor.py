import unittest
from datetime import datetime, timedelta, timezone
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch

from event_monitor import article, build_events, collect_snapshot, ofac_rows, rss_rows
from fetch_feeds import merge

NOW = datetime(2026, 11, 28, 10, tzinfo=timezone.utc)
TITLE = "Authorities report strike on tanker in Strait of Hormuz"


class EventMonitorTests(unittest.TestCase):
    def test_broad_merge_preserves_dates_and_urls(self):
        old = {"url":"https://www.bbc.com/news/older","title":TITLE,
               "source":"BBC News","t":"2026-11-28T09:10:00Z","grade":"B2"}
        new = {**old,"url":"https://example.com/new","source":"Example",
               "t":"2026-11-28T09:55:00Z","grade":"C3"}
        result = merge([new],[old],NOW)
        self.assertEqual({row["url"]:row["t"] for row in result},{row["url"]:row["t"] for row in (old,new)})

    def test_syndicated_copy_keeps_id_and_material_date(self):
        old = article("monitor", TITLE, "https://www.al-monitor.com/old", "2026-11-28T09:10:00Z",
                      "DUBAI (Reuters) - Authorities reported the incident.")
        new = article("national", TITLE, "https://www.thenationalnews.com/new", "2026-11-28T09:55:00Z",
                      "DUBAI (Reuters) - Authorities reported the incident.")
        [first] = build_events([old], [], NOW)
        [next_event] = build_events([old,new], [first], NOW + timedelta(minutes=5))
        for key in ("id","updatedAt","materialReportAt","leadId","evidenceVersion"):
            self.assertEqual(next_event[key],first[key])
        self.assertEqual(next_event["origins"],["Reuters"])
        self.assertEqual(len(next_event["reports"]),2)
        self.assertEqual(next_event["status"],"multiple")

    def test_story_split_retains_original_id_without_reusing_it(self):
        older = article("ft", TITLE, "https://example.com/older", "2026-11-28T09:10:00Z")
        newer = article("ft", TITLE, "https://example.com/newer", "2026-11-28T09:55:00Z")
        [original] = build_events([older, newer], [], NOW)
        revised = {**older, "title": "Cargo traffic resumes after inspections"}
        first_split = build_events([revised, newer], [original], NOW + timedelta(minutes=5))
        self.assertEqual(len(first_split), 2)
        self.assertEqual(len({event["id"] for event in first_split}), 2)
        self.assertEqual(first_split[0]["id"], original["id"])
        recheck = build_events([revised, newer], first_split, NOW + timedelta(minutes=10))
        self.assertEqual(recheck, first_split)

    def test_gulf_ofac_records_have_date_precision(self):
        [row] = ofac_rows('<a href="/recent-actions/20261123">Iran-related Designations</a>')
        self.assertEqual(row["publishedAt"],"2026-11-23")
        self.assertEqual(row["precision"],"day")
        self.assertEqual(row["kind"],"official")

    def test_non_english_titles_are_not_ingested_without_a_verified_translation(self):
        title = "ماذا يحدث لسفن الشحن في مضيق هرمز؟"
        rss = f'<rss version="2.0"><channel><item><title>{title}</title><link>https://www.bbc.com/arabic/test</link><pubDate>Sat, 28 Nov 2026 08:30:00 GMT</pubDate></item></channel></rss>'
        self.assertEqual(rss_rows("bbc", rss.encode()), [])

    def test_failed_check_retains_source_records(self):
        ofac = ofac_rows('<a href="/recent-actions/20261126">Iran-related Designations</a>')
        def initial(key, _):
            return {"lastSuccessAt":"2026-11-28T10:00:00Z","status":"ok",
                    "rows":ofac if key == "ofac" else []}
        def failed(key, previous):
            return {**previous, "status":"retained"}
        with TemporaryDirectory() as folder:
            path = Path(folder) / "snapshot.json"
            with patch("event_monitor.fetch_source", side_effect=initial):
                one = collect_snapshot(path, now=NOW, broad={})
            with patch("event_monitor.fetch_source", side_effect=failed):
                two = collect_snapshot(path, now=NOW + timedelta(minutes=5), broad={})
        self.assertEqual(two["events"],one["events"])
        self.assertEqual(two["sources"]["ofac"]["status"],"retained")
        self.assertEqual(two["shadow"]["completeRuns"],1)


if __name__ == "__main__":
    unittest.main()
