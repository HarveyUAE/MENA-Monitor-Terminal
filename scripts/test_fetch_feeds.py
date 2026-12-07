"""Tests for the headline collector's story grouping, feed cooldown and outlet filter (no network)."""
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_feeds as F  # noqa: E402

NOW = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)


def item(title, source, url, grade="B3", minutes=10, **extra):
    t = F.iso(NOW - timedelta(minutes=minutes))
    return {"t": t, "publishedAt": t, "title": title, "source": source, "url": url, "grade": grade,
            "label": "regional", "summary": "", "alsoReportedBy": [], **extra}


class Moderation(unittest.TestCase):
    def test_held_article_matches_tracking_variants_and_not_other_articles(self):
        holds = {F.moderation_url("https://wire.example/article?utm_source=rss&id=2")}
        self.assertFalse(F.news_url_allowed({"url": "https://wire.example/article?id=2#section"}, holds))
        self.assertTrue(F.news_url_allowed({"url": "https://wire.example/article?id=3"}, holds))

    def test_hold_can_target_one_notice_on_a_shared_page(self):
        holds = {F.moderation_url("https://notices.example/reports#notice-1")}
        self.assertFalse(F.news_url_allowed({"url": "https://notices.example/reports#notice-1"}, holds))
        self.assertTrue(F.news_url_allowed({"url": "https://notices.example/reports#notice-2"}, holds))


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
        self.assertEqual(rows[0]["url"], "https://b.example/1")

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


class Freshness(unittest.TestCase):
    def test_atom_uses_original_publication_and_article_url(self):
        [row] = F.parse(b'''<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title>Iran talks continue</title>
          <link rel="related" href="https://example.com/other"/>
          <link rel="alternate" href="https://example.com/article"/>
          <updated>2026-11-29T08:00:00Z</updated>
          <published>2026-11-28T12:00:00Z</published></entry>
        </feed>''')
        self.assertEqual(row["date"], "2026-11-28T12:00:00Z")
        self.assertEqual(row["link"], "https://example.com/article")

    def test_xml_error_response_is_not_a_reachable_feed(self):
        with self.assertRaises(ValueError):
            F.parse(b"<Error><Code>AccessDenied</Code></Error>")

    def test_new_headlines_are_tracked_without_moving_existing_observations(self):
        old = item("Iran and Oman reopen regional trade talks", "Reuters", "https://a.example/1",
                   firstSeenAt="2026-11-29T07:52:00Z")
        sent_again = item("Iran and Oman reopen regional trade talks", "Reuters", old["url"]+"?utm_source=rss")
        new = item("Israel and Jordan discuss regional security", "Reuters", "https://a.example/2")
        future = item("Saudi Arabia sets interest rate", "Reuters", "https://a.example/3", minutes=-6)
        rows = {F.canonical_url(row["url"]): row for row in F.merge([new, sent_again, future], [old], NOW)}
        self.assertEqual(rows[old["url"]]["firstSeenAt"], old["firstSeenAt"])
        self.assertEqual(rows[new["url"]]["firstSeenAt"], F.iso(NOW))
        self.assertNotIn(future["url"], rows)

    def test_lifestyle_dateline_does_not_create_regional_relevance(self):
        noise = item("Deputy minister pledges aid for former cricketer", "Gulf News",
                     "https://gulfnews.com/sport/cricket/1")
        noise["summary"] = "Dubai: The deputy minister paid for treatment of an Indian sports player."
        statecraft = item("Saudi sovereign fund invests in global football", "Gulf News",
                         "https://gulfnews.com/sport/football/1")
        self.assertEqual([row["url"] for row in F.merge([noise, statecraft], [], NOW)], [statecraft["url"]])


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
    def test_non_english_script_headlines_are_not_retained_or_translated(self):
        rows = [item("طهران تعلن عن محادثات جديدة", "Example", "https://example.test/1")]
        self.assertEqual(F.merge(rows, [], NOW), [])
        self.assertFalse(F.reader_safe_title(rows[0]["title"]))

    def test_untrusted_open_search_items_are_dropped_on_merge(self):
        kept = F.merge([], [
            item("Israeli strike kills two in Gaza, officials say", "ABC7 Chicago (via Google News)", "https://abc7.example/1"),
            item("Israeli strike kills two in Gaza, officials say", "Reuters (via Google News)", "https://reuters.example/1"),
        ], NOW)
        self.assertEqual([x["source"] for x in kept], ["Reuters (via Google News)"])

    def test_routine_supervision_is_removed_from_retained_headlines(self):
        rows = [
            item("DFSA fines a Dubai broker over cross-border payments", "DFSA", "https://a.example/1", regulator=True),
            item("Sharjah Court upholds DIFC Courts jurisdiction clause", "Clyde & Co", "https://a.example/2"),
            item("FATF President commends UAE compliance roundtable", "Gulf News", "https://a.example/3"),
            item("Saudi Capital Market Authority launches licensing consultation", "Arab News", "https://a.example/4"),
            item("Saudi regulator approves licensing rules", "SAMA", "https://a.example/5"),
        ]
        self.assertEqual(F.merge([], rows, NOW), [])

    def test_statecraft_and_structural_economic_changes_remain(self):
        rows = [
            item("UAE eases rules for financial free zones to do business on mainland", "The National", "https://a.example/1"),
            item("Saudi Central Bank holds policy rates steady", "Saudi Central Bank", "https://a.example/2"),
            item("OFAC targets Iranian shadow banking and money laundering network", "OFAC", "https://a.example/3"),
            item("Morocco signs trade agreement with Gulf partners", "Reuters", "https://a.example/4"),
            item("Israeli far-right minister hails first death penalty sought against Palestinian", "France 24", "https://a.example/5"),
        ]
        self.assertEqual({x["url"]: x["tag"] for x in F.merge(rows, [], NOW)}, {
            "https://a.example/1": "Markets",
            "https://a.example/2": "Markets",
            "https://a.example/3": "Sanctions",
            "https://a.example/4": "Markets",
            "https://a.example/5": "Diplomacy",
        })

    def test_generic_recap_is_hidden_but_titled_market_transmission_is_kept(self):
        recap = item("Morning recap", "Middle East Eye", "https://a.example/recap",
                     summary="Iran and Gulf shipping face further disruption as the war continues.")
        rates = item("ECB May Conclude December Rate Hike Is Warranted", "Bloomberg", "https://a.example/rates",
                     summary="The European Central Bank cited elevated prices and the Iran war.")
        [row] = F.merge([rates], [recap], NOW)
        self.assertEqual((row["url"], row["tag"]), (rates["url"], "Markets"))

    def test_infrastructure_procurement_requires_a_material_decision(self):
        tender = item("Morocco tenders Casablanca airport airfield packages", "MEED", "https://a.example/tender")
        other = item("Five tips for Morocco airport passengers", "MEED", "https://a.example/tips")
        [row] = F.merge([tender, other], [], NOW)
        self.assertEqual((row["url"], row["theatre"], row["tag"]), (tender["url"], "maghreb", "Markets"))

    def test_collector_applies_the_gate_to_publishers(self):
        feed = ("The National", "https://feed.example/rss", "regional", "B3")
        rows = [
            {"title": "CBUAE fines UAE bank for compliance failures", "link": "https://a.example/1", "date": F.iso(NOW)},
            {"title": "Saudi Arabia lifts foreign ownership restrictions", "link": "https://a.example/2", "date": F.iso(NOW)},
        ]
        with patch.object(F, "FEEDS", [feed]), patch.object(F, "get", return_value=(feed, rows, "")):
            kept, reachable, attempted = F.collect(NOW, {})
        self.assertEqual([x["url"] for x in kept], ["https://a.example/2"])
        self.assertEqual((reachable, attempted), (1, 1))


class WireIntelligence(unittest.TestCase):
    def test_houthi_strike_on_jazan_is_tagged(self):
        countries, entities = F.tag_geo("Houthis strike Jazan refinery")
        self.assertIn("SA", countries)
        self.assertIn("YE", countries)
        self.assertIn("Houthis", entities)
        self.assertGreaterEqual(F.severity_of("Houthis strike Jazan refinery"), 4)

    def test_title_mentions_come_before_summary_mentions(self):
        countries, _ = F.tag_geo("Kuwait fines bank", "The lender also operates in Egypt and Qatar.")
        self.assertEqual(countries[0], "KW")
        self.assertEqual(set(countries), {"KW", "EG", "QA"})

    def test_short_uppercase_terms_are_case_sensitive(self):
        self.assertEqual(F.tag_geo("UAE central bank cuts rates")[0], ["AE"])
        self.assertEqual(F.tag_geo("Let us discuss the issue")[0], [])

    def test_severity_scale(self):
        self.assertEqual(F.severity_of("Iranian missile attack kills 60 in Tehran"), 5)
        self.assertEqual(F.severity_of("Two oil tankers hit sea mines in Strait of Hormuz"), 4)
        self.assertEqual(F.severity_of("OFAC designates Iran oil network"), 3)
        self.assertEqual(F.severity_of("Saudi Arabia and Qatar sign defence agreement"), 2)
        self.assertEqual(F.severity_of("Emirates NBD posts record profit"), 1)
        self.assertLessEqual(F.severity_of("Why Iranian missile attack matters", label="analysis"), 2)

    def test_age_in_a_headline_is_not_a_casualty_count(self):
        self.assertLess(F.severity_of("Warren Buffett died on Tuesday at 96", "Buffett died at 96."), 3)

    def test_source_types(self):
        self.assertEqual(F.source_type({"source": "Reuters (via Google News)", "label": "aggregator"}), "wire")
        self.assertEqual(F.source_type({"source": "UN News", "label": "official"}), "official")
        self.assertEqual(F.source_type({"source": "Middle East Eye", "label": "partisan"}), "partisan")
        self.assertEqual(F.source_type({"source": "Crisis Group", "label": "analysis"}), "analysis")
        self.assertEqual(F.source_type({"source": "Gulf News (via Google News)", "label": "aggregator"}), "aggregator")
        self.assertEqual(F.source_type({"source": "Gulf News", "label": "regional"}), "regional")

    def test_missing_gazetteer_degrades_to_untagged_items(self):
        F._GAZ_CACHE.clear()
        try:
            self.assertIsNone(F.load_gazetteer("/nonexistent/gazetteer.json"))
            with patch.object(F, "GAZETTEER_PATH", "/nonexistent/gazetteer.json"):
                self.assertEqual(F.tag_geo("Houthis strike Jazan", gaz=None), ([], []))
        finally:
            F._GAZ_CACHE.clear()

    def test_enrich_clusters_reworded_reports_and_ranks_events(self):
        rows = F.group_stories([
            item("Iran says tanker catches fire after hitting sea mine in Strait of Hormuz", "Reuters", "https://a.example/1",
                 "B2", minutes=40, theatre="hormuz", tag="Shipping", label="global"),
            item("Tanker catches fire after hitting a mine in Hormuz, Iranian state media says", "Al Jazeera English",
                 "https://a.example/2", "B3", minutes=20, theatre="hormuz", tag="Shipping"),
            item("Saudi Arabia and Qatar sign defence cooperation agreement", "Gulf News", "https://a.example/3",
                 "B3", minutes=15, theatre="gulf", tag="Diplomacy"),
        ])
        events = F.enrich(rows, NOW)
        keys = {r["url"]: r["eventKey"] for r in rows}
        self.assertEqual(keys["https://a.example/1"], keys["https://a.example/2"])
        self.assertNotEqual(keys["https://a.example/1"], keys["https://a.example/3"])
        self.assertEqual(len(events), 2)
        top = events[0]
        self.assertEqual(top["key"], keys["https://a.example/1"])
        self.assertEqual(top["size"], 2)
        self.assertEqual(top["severity"], 4)
        self.assertEqual(top["grades"], {"B2": 1, "B3": 1})
        self.assertEqual(top["gradeMix"], "1\u00d7B2 \u00b7 1\u00d7B3")
        self.assertEqual(top["title"], "Iran says tanker catches fire after hitting sea mine in Strait of Hormuz")
        self.assertEqual(set(top["sources"]), {"Reuters", "Al Jazeera English"})
        self.assertEqual(top["items"], ["https://a.example/1", "https://a.example/2"])
        self.assertEqual([t["url"] for t in top["timeline"]], top["items"])
        self.assertTrue(all("_toks" not in r and "_ts" not in r for r in rows))
        self.assertEqual({"IR"}, set(top["countries"]))

    def test_events_are_capped_and_serialisable(self):
        rows = [item(f"Houthi drone attack number {i} hits tanker near Aden port {i}", "Gulf News", f"https://a.example/n{i}",
                     minutes=i) for i in range(1, 90)]
        events = F.enrich(rows, NOW)
        self.assertLessEqual(len(events), F.MAX_EVENTS)
        import json
        json.dumps(events)


class Hardening(unittest.TestCase):
    def test_title_hold_withholds_mirror_copies(self):
        key = F.title_key("Tanker attacked near Hormuz, crew evacuated - Reuters")
        holds = F.Holds({"https://a.example/x"}, {key})
        self.assertFalse(F.news_url_allowed({"url": "https://news.google.com/rss/articles/CBMi123",
                                             "title": "Tanker attacked near Hormuz, crew evacuated - Gulf News"}, holds))
        self.assertTrue(F.news_url_allowed({"url": "https://b.example/y", "title": "Unrelated headline about markets today"}, holds))

    def test_casualty_count_ignores_ages(self):
        self.assertEqual(F.casualty_count("Three sisters aged 35, 25 and 19 were killed in a crash"), 0)
        self.assertEqual(F.casualty_count("19 killed in strike"), 19)

    def test_transitional_is_not_shipping(self):
        import re
        pattern = dict(F.TAGS)["Shipping"]
        self.assertIsNone(re.search(pattern, "Syria's Transitional Justice Court rules", re.I))
        self.assertIsNotNone(re.search(pattern, "Tankers transit the strait", re.I))

    def test_decompression_bomb_is_rejected(self):
        import gzip
        bomb = gzip.compress(b"0" * 5_000_000)
        with self.assertRaises(F.FetchError):
            F.bounded_decompress(bomb, "gzip", limit=1_000_000)
        self.assertEqual(F.bounded_decompress(gzip.compress(b"ok"), "gzip"), b"ok")
        with self.assertRaises(F.FetchError):
            F.bounded_decompress(b"not gzip", "gzip")

    def test_feed_with_entity_declaration_is_rejected(self):
        with self.assertRaises(ValueError):
            F.parse(b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "b">]><rss></rss>')

    def test_redirect_to_http_or_private_host_blocked(self):
        import urllib.error
        import urllib.request
        handler = F.SafeRedirect()
        req = urllib.request.Request("https://a.example/feed")
        for target in ("http://a.example/feed", "https://127.0.0.1/feed", "file:///etc/passwd"):
            with self.assertRaises(urllib.error.URLError):
                handler.redirect_request(req, None, 302, "Found", {}, target)


if __name__ == "__main__":
    unittest.main()
