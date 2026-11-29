"""Tests for the headline collector's story grouping, feed cooldown and outlet filter (no network)."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_feeds as F  # noqa: E402

NOW = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)


def item(title, source, url, grade="B3", minutes=10, **extra):
    t = F.iso(NOW - timedelta(minutes=minutes))
    return {"t": t, "publishedAt": t, "title": title, "source": source, "url": url, "grade": grade,
            "label": "regional", "summary": "", "alsoReportedBy": [], **extra}


class GroupStories(unittest.TestCase):
    def test_google_news_mirror_folds_into_direct_report(self):
        rows = F.group_stories([
            item("Iran used Starlink in attacks on US forces, report says", "Middle East Eye", "https://a.example/1", "C3"),
            item("Iran used Starlink in attacks on US forces, report says", "Middle East Eye (via Google News)",
                 "https://news.google.com/x", "C3"),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "Middle East Eye")

    def test_other_outlets_stay_and_are_listed_on_the_strongest_report(self):
        rows = F.group_stories([
            item("Houthis claim missile attack on tanker in Red Sea", "Gulf News", "https://a.example/2", "C3"),
            item("Houthis claim missile attack on tanker in the Red Sea", "Reuters (via Google News)",
                 "https://news.google.com/y", "B3"),
        ])
        self.assertEqual(len(rows), 2)
        lead = next(r for r in rows if r["source"] == "Reuters (via Google News)")
        self.assertEqual(lead["alsoReportedBy"], ["Gulf News"])
        self.assertEqual(rows[0]["story"], rows[1]["story"])

    def test_same_outlet_repeats_fold(self):
        rows = F.group_stories([
            item("Netanyahu Offers Unity Deal: Iran Used Starlink Against US", "Bloomberg", "https://b.example/1", minutes=5),
            item("Netanyahu Offers Unity Deal, Iran Used Starlink Against US", "Bloomberg", "https://b.example/2", minutes=50),
        ])
        self.assertEqual(len(rows), 1)

    def test_related_reports_share_a_story_but_both_stay(self):
        rows = F.group_stories([
            item("Israeli strike kills two Doctors Without Borders staff in Gaza", "France 24", "https://a.example/3"),
            item("UN chief condemns Israeli killing of two Doctors Without Borders staff", "Al-Monitor", "https://a.example/4"),
        ])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["story"], rows[1]["story"])
        self.assertTrue(all(r["storySize"] >= 2 for r in rows))

    def test_unrelated_reports_are_separate(self):
        rows = F.group_stories([
            item("DFSA fines Dubai broker over AML failings", "The National", "https://a.example/5"),
            item("OPEC+ agrees to extend output cuts into 2027", "Bloomberg", "https://a.example/6"),
        ])
        self.assertNotEqual(rows[0]["story"], rows[1]["story"])


class Cooldown(unittest.TestCase):
    def test_backoff_doubles_and_resets(self):
        f = ("Test", "https://feed.example/rss", "regional", "B3")
        health = {}
        F.note_health(f, health, NOW, False, "timeout")
        self.assertTrue(F.due(f, health, NOW))  # one failure: retried next run
        F.note_health(f, health, NOW, False, "timeout")
        self.assertFalse(F.due(f, health, NOW + timedelta(minutes=14)))
        self.assertTrue(F.due(f, health, NOW + timedelta(minutes=15)))
        F.note_health(f, health, NOW, False, "timeout")
        self.assertFalse(F.due(f, health, NOW + timedelta(minutes=29)))
        for _ in range(10):
            F.note_health(f, health, NOW, False, "timeout")
        self.assertTrue(F.due(f, health, NOW + timedelta(hours=6)))  # capped at 6 hours
        F.note_health(f, health, NOW, True)
        self.assertTrue(F.due(f, health, NOW))
        self.assertEqual(health[F.feed_key(f)]["fails"], 0)


class OutletFilter(unittest.TestCase):
    def test_untrusted_open_search_items_are_dropped_on_merge(self):
        kept = F.merge([], [
            item("Israeli strike kills two in Gaza, officials say", "ABC7 Chicago (via Google News)", "https://abc7.example/1"),
            item("Israeli strike kills two in Gaza, officials say", "Reuters (via Google News)", "https://reuters.example/1"),
        ], NOW)
        self.assertEqual([x["source"] for x in kept], ["Reuters (via Google News)"])

    def test_regulation_tag(self):
        self.assertEqual(F.classify_scored("DFSA fines DIFC firm for anti-money laundering failures", "", F.TAGS, "Diplomacy"),
                         "Regulation")


if __name__ == "__main__":
    unittest.main()
