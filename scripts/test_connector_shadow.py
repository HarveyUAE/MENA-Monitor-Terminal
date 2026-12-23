import json
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import connector_shadow as c

NOW = datetime(2026, 12, 23, 18, tzinfo=timezone.utc)
URL = "https://www.spa.gov.sa/en/N2763298"
QATAR = "https://www.qatarenergy.qa/en/MediaCenter/Pages/newsdetails.aspx?ItemId=3933"
ENV = {"MENA_CONNECTOR_SHADOW_ENABLED": "true", "EXA_API_KEY": "test-exa", "FIRECRAWL_API_KEY": "test-firecrawl"}


def event(i, theatre="gulf", **extra):
    return {"eventId": f"event_{i:03}", "evidenceRevision": f"revision_{i:03}", "title": f"Official announcement number {i}",
            "theatre": theatre, "last": c.iso(NOW), "digestEligible": True, "primaryRecords": [], **extra}


def feed(events=None, **extra):
    return {"checkedAt": c.iso(NOW), "coverage": {"state": "fresh", "servedStale": False, "providerDegraded": False},
            "events": events if events is not None else [event(1)], **extra}


def mocked(url, headers, body=None):
    if url == c.EXA:
        return {"results": [{"url": URL, "publishedDate": "2026-12-23"}, {"url": "https://evil.example/secret"},
                            {"url": URL}, {"url": QATAR, "publishedDate": "2026-06-01"}], "highlights": ["never export"]}
    if url == c.FIRECRAWL:
        return {"success": True, "data": {"markdown": "SECRET ARTICLE BODY " * 20,
                                         "metadata": {"statusCode": 200, "sourceURL": URL, "language": "en"}}}
    raise AssertionError("unexpected request")


class ConnectorTest(unittest.TestCase):
    def test_disabled_never_calls(self):
        for env, live in ((ENV, False), ({}, True)):
            out = c.evaluate(feed(), NOW, env, live, lambda *args: self.fail("network call"))
            self.assertEqual(out["status"], "plan_only")
            self.assertFalse(out["productionWrites"])

    def test_hold_malformed_or_active(self):
        for held in ('["https://example.com"]', 'broken', '{}'):
            out = c.evaluate(feed(), NOW, {**ENV, "MENA_HELD_NEWS_URLS": held}, True, lambda *args: self.fail("network call"))
            self.assertEqual(out["requests"]["exa"], 0)
            self.assertIn(out["status"], ("editorial_hold", "hold_configuration_invalid"))

    def test_stale_or_degraded(self):
        for f in (feed(checkedAt=c.iso(NOW-timedelta(hours=2))),
                  feed(coverage={"state": "fresh", "providerDegraded": True}), feed(curatedOnly=True)):
            self.assertEqual(c.plan_events(f, NOW)[1], "snapshot_unavailable_or_stale")

    def test_dedup_diversity_limit(self):
        events = [event(i) for i in range(15)] + [event(20, "egypt"), event(21, "maghreb"), event(20, "other")]
        rows, _ = c.plan_events(feed(events), NOW, limit=100)
        self.assertEqual(len(rows), 10)
        self.assertEqual([r["theatre"] for r in rows[:3]], ["gulf", "egypt", "maghreb"])
        self.assertEqual(len({r["eventId"] for r in rows}), 10)
        self.assertEqual(c.plan_events(feed([event(1, primaryRecords=[URL])]), NOW)[0], [])

    def test_url_allowlist(self):
        for u in ("http://www.spa.gov.sa/en/a", "https://www.spa.gov.sa.evil.com/a", "https://127.0.0.1/a",
                  "https://user@www.spa.gov.sa/a", "https://www.spa.gov.sa:8443/a",
                  "https://www.spa.gov.sa/a?token=sensitive", "https://www.spa.gov.sa/"):
            self.assertIsNone(c.candidate_url(u))
        self.assertEqual(c.candidate_url(QATAR + "#x"), QATAR)

    def test_success_no_article_content_and_no_confirmation(self):
        out = c.evaluate(feed(), NOW, ENV, True, mocked)
        self.assertEqual(out["requests"], {"exa": 1, "firecrawl": 1})
        row = out["events"][0]
        self.assertEqual(row["status"], "retrieved_review_required")
        self.assertEqual(len(row["candidates"]), 1)
        self.assertFalse(row["result"]["articleBoundaryVerified"])
        self.assertNotIn("SECRET ARTICLE BODY", json.dumps(out))
        self.assertNotIn("test-firecrawl", json.dumps(out))
        self.assertFalse(out["productionWrites"])

    def test_wrong_final_url_and_partial_rejected(self):
        for meta in ({"statusCode": 200, "sourceURL": URL, "url": "https://www.spa.gov.sa/en/OTHER"},
                     {"statusCode": 200, "sourceURL": URL, "partial": True},
                     {"statusCode": 403, "sourceURL": URL}):
            response = {"success": True, "data": {"markdown": "A" * 300, "metadata": meta}}
            out = c.firecrawl_fetch({"url": URL}, "key", lambda *a: response)
            self.assertEqual(out["status"], "rejected_metadata_or_body")

    def test_provider_failure_circuit_and_max_calls(self):
        out = c.evaluate(feed([event(1), event(2)]), NOW, ENV, True,
                         lambda *args: (_ for _ in ()).throw(OSError("sensitive error")))
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["requests"], {"exa": 1, "firecrawl": 0})
        self.assertNotIn("sensitive error", json.dumps(out))
        out = c.evaluate(feed([event(i) for i in range(30)]), NOW, ENV, True, mocked)
        self.assertEqual(out["requests"], {"exa": 10, "firecrawl": 10})

    def test_no_keys(self):
        out = c.evaluate(feed(), NOW, {"MENA_CONNECTOR_SHADOW_ENABLED": "true"}, True,
                         lambda *args: self.fail("network call"))
        self.assertEqual(out["status"], "provider_keys_missing")

    def test_fmp_no_quote_redistribution(self):
        data = [{"symbol": "BZUSD", "price": 88.67, "timestamp": NOW.timestamp()}]
        out = c.fmp_probe("key", NOW, lambda *args: data)
        self.assertEqual(out["status"], "quote_retrieved_review_required")
        self.assertNotIn("88.67", json.dumps(out))
        for row in ({"symbol": "CLUSD", "price": 80, "timestamp": NOW.timestamp()},
                    {"symbol": "BZUSD", "price": 80, "timestamp": (NOW-timedelta(days=5)).timestamp()}):
            self.assertNotEqual(c.fmp_probe("key", NOW, lambda *args: [row])["status"], "quote_retrieved_review_required")

    def test_no_redirect(self):
        with self.assertRaises(OSError):
            c.NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil.example")
        with self.assertRaises(ValueError):
            c.request_json("https://evil.example", {"Authorization": "key"})


if __name__ == "__main__":
    unittest.main()
