import http.client
import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import connector_shadow as c

NOW = datetime(2026, 12, 23, 18, tzinfo=timezone.utc)
URL = "https://www.spa.gov.sa/en/N2763298"
QATAR = "https://www.qatarenergy.qa/en/MediaCenter/Pages/newsdetails.aspx?ItemId=3933"
TITLE = "Kuwait Strongly Condemns Houthi Drone Attack on Jazan Port Pier"
ENV = {"MENA_CONNECTOR_SHADOW_ENABLED": "true", "EXA_API_KEY": "test-exa"}


def event(i, theatre="gulf", **extra):
    return {"eventId": f"event_{i:03}", "evidenceRevision": f"revision_{i:03}", "title": TITLE,
            "theatre": theatre, "last": c.iso(NOW), "digestEligible": True, "primaryRecords": [], **extra}


def feed(events=None, **extra):
    return {"checkedAt": c.iso(NOW), "coverage": {"state": "fresh", "servedStale": False, "providerDegraded": False},
            "events": events if events is not None else [event(1)], **extra}


def mocked(url, headers, body=None):
    if url == c.EXA:
        return {"results": [{"url": URL, "publishedDate": "2026-12-23",
                             "title": TITLE + " private", "text": "article body", "highlights": ["excerpt"]}, {"url": "https://evil.example/secret"},
                            {"url": URL}, {"url": QATAR, "publishedDate": "2026-06-01"}], "highlights": ["never export"]}
    raise AssertionError("unexpected request")


class ConnectorTest(unittest.TestCase):
    def setUp(self):
        # The free official feeds are read over the network; every test here starts with them empty.
        patcher = patch.object(c.official, "collect", return_value=([], []))
        self.collect = patcher.start()
        self.addCleanup(patcher.stop)

    def test_disabled_never_calls(self):
        for env, live in ((ENV, False), ({"EXA_API_KEY": "test-exa"}, True)):
            out = c.evaluate(feed(), NOW, env, live, lambda *args: self.fail("network call"))
            self.assertEqual(out["status"], "plan_only")
            self.assertFalse(out["productionWrites"])

    def test_disabled_live_request_reports_plan(self):
        env = {**ENV, "MENA_CONNECTOR_SHADOW_ENABLED": "false"}
        for snapshot in (feed(), feed(curatedOnly=True)):
            out = c.evaluate(snapshot, NOW, env, True, lambda *args: self.fail("network call"))
            self.assertEqual(out["mode"], "plan")
            self.assertEqual(out["requests"], {"exa": 0})

    def test_protocol_errors_stop_discovery_and_skip_quote(self):
        env = {**ENV, "MENA_FMP_SHADOW_ENABLED": "true", "FMP_API_KEY": "test-fmp"}
        for error in (http.client.IncompleteRead(b"private body"), http.client.BadStatusLine("private status")):
            with self.subTest(error=type(error).__name__):
                send = Mock(side_effect=error)
                out = c.evaluate(feed([event(1), event(2)]), NOW, env, True, send)
                send.assert_called_once()
                self.assertEqual(send.call_args.args[0], c.EXA)
                self.assertEqual(out["mode"], "shadow_live")
                self.assertEqual(out["status"], "circuit_open")
                self.assertEqual(out["requests"], {"exa": 1})
                self.assertEqual(out["fmp"]["requests"], 0)
                self.assertEqual(len(out["events"]), 1)
                self.assertEqual(out["events"][0]["status"], "provider_error")
                self.assertEqual(out["events"][0]["candidates"], [])
                self.assertFalse(out["productionWrites"])
                self.assertNotIn("private", json.dumps(out))

    def test_quote_protocol_error_preserves_report(self):
        env = {**ENV, "MENA_FMP_SHADOW_ENABLED": "true", "FMP_API_KEY": "test-fmp"}
        send = Mock(side_effect=[{"results": []}, http.client.IncompleteRead(b"private quote")])
        out = c.evaluate(feed(), NOW, env, True, send)
        self.assertEqual(send.call_count, 2)
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["fmp"], {"status": "provider_error", "requests": 1})
        self.assertNotIn("private", json.dumps(out))

    def test_candidate_date_precision(self):
        for raw, precision in (("2026-02-30", "unknown"), ("not-a-date", "unknown"), (None, "unknown"),
                               ("0001-01-01T00:00:00+01:00", "unknown"), ("2026-12-23", "day"),
                               ("2026-12-23T10:30:00Z", "provider_reported")):
            with self.subTest(raw=raw):
                send = Mock(return_value={"results": [{"url": URL, "publishedDate": raw, "title": TITLE}]})
                row = c.evaluate(feed(), NOW, ENV, True, send)["events"][0]
                if precision == "unknown":  # without a date the page cannot be tied to the event
                    self.assertEqual(row["candidates"], [])
                    self.assertEqual(row["rejected"]["differentStory"], 1)
                    continue
                candidate = row["candidates"][0]
                self.assertEqual(candidate["datePrecision"], precision)
                self.assertEqual(candidate["status"], "unverified_discovery")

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

    def test_exa_only_even_with_obsolete_secret(self):
        for env in (ENV, {**ENV, "FIRECRAWL_API_KEY": "obsolete-secret"}):
            send = Mock(side_effect=mocked)
            out = c.evaluate(feed(), NOW, env, True, send)
            send.assert_called_once()
            endpoint, headers, body = send.call_args.args
            self.assertEqual(endpoint, "https://api.exa.ai/search")
            self.assertEqual(headers["x-api-key"], "test-exa")
            self.assertEqual(body["numResults"], 5)
            self.assertNotIn("obsolete-secret", repr(send.call_args))
            self.assertEqual(out["requests"], {"exa": 1})
            self.assertEqual(out["events"], [{
                "eventId": "event_001", "evidenceRevision": "revision_001", "theatre": "gulf",
                "status": "unverified_discovery",
                "candidates": [{"url": URL, "publishedDate": "2026-12-23T00:00:00Z", "datePrecision": "day",
                                "status": "unverified_discovery", "corroboration": False, "productionReady": False, "share": 0.9}],
                "rejected": {"unusable": 2, "language": 0, "duplicate": 1, "differentStory": 0},
            }])
            for value in ("obsolete-secret", "test-exa", "Condemns", "article body", "excerpt", "never export"):
                self.assertNotIn(value, json.dumps(out))
            self.assertFalse(out["productionWrites"])

    def test_workflow_excludes_firecrawl_and_endpoint_is_blocked(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/connector-shadow.yml"
        source = workflow.read_text().lower()
        self.assertNotIn("firecrawl", source)
        self.assertIn("secrets.exa_api_key", source)
        with patch.object(c.safe_http, "build_opener") as opener:
            with self.assertRaises(ValueError):
                c.request_json("https://api.firecrawl.dev/v2/scrape", {})
            opener.assert_not_called()

    def test_empty_and_bounded_results(self):
        for count in (0, 8):
            results = [{"url": URL + str(i), "publishedDate": "2026-12-23", "title": TITLE} for i in range(count)]
            out = c.evaluate(feed(), NOW, ENV, True, lambda *args: {"results": results})
            row = out["events"][0]
            self.assertEqual(len(row["candidates"]), min(count, 5))
            self.assertEqual(row["status"], "unverified_discovery" if count else "no_candidate")

    def test_provider_failure_circuit_and_max_calls(self):
        out = c.evaluate(feed([event(1), event(2)]), NOW, ENV, True,
                         lambda *args: (_ for _ in ()).throw(OSError("sensitive error")))
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["requests"], {"exa": 1})
        self.assertNotIn("sensitive error", json.dumps(out))
        send = Mock(side_effect=mocked)
        out = c.evaluate(feed([event(i) for i in range(30)]), NOW, ENV, True, send)
        self.assertEqual(out["eligible"], 30)
        self.assertEqual(out["requests"], {"exa": 10})
        self.assertEqual(send.call_count, 10)

    def test_optional_quote_only_after_successful_search_phase(self):
        env = {**ENV, "MENA_FMP_SHADOW_ENABLED": "true", "FMP_API_KEY": "test-fmp"}
        send = Mock(return_value={"results": None})
        out = c.evaluate(feed([event(1), event(2)]), NOW, env, True, send)
        self.assertEqual(out["status"], "circuit_open")
        send.assert_called_once()
        self.assertEqual(out["fmp"]["requests"], 0)

        send = Mock(side_effect=[{"results": []}, []])
        out = c.evaluate(feed(), NOW, env, True, send)
        self.assertEqual([call.args[0].split("?")[0] for call in send.call_args_list], [c.EXA, c.FMP])
        self.assertEqual(out["fmp"]["requests"], 1)

    def test_missing_exa_fails_closed_even_with_other_keys(self):
        for credentials in ({}, {"EXA_API_KEY": ""}, {"EXA_API_KEY": "   "}):
            env = {"MENA_CONNECTOR_SHADOW_ENABLED": "true", "FIRECRAWL_API_KEY": "obsolete-secret",
                   "MENA_FMP_SHADOW_ENABLED": "true", "FMP_API_KEY": "test-fmp", **credentials}
            out = c.evaluate(feed(), NOW, env, True, lambda *args: self.fail("network call"))
            self.assertEqual(out["status"], "exa_key_missing")
            self.assertEqual(out["requests"], {"exa": 0})
            self.assertEqual(out["events"], [])
            self.assertEqual(out["fmp"]["requests"], 0)
            self.assertFalse(out["productionWrites"])

    def test_unrelated_translated_and_repeated_results_are_counted_not_listed(self):
        day = {"publishedDate": "2026-12-23"}
        results = [{"url": URL, "title": TITLE, **day},
                   {"url": URL.replace("www.", ""), "title": TITLE, **day},
                   {"url": URL + "1", "title": "الكويت تدين الهجوم على ميناء جازان", **day},
                   {"url": URL + "2", "title": "Al-Baha University Ranks First in Arab World in Three Indicators", **day},
                   {"url": URL + "3", **day}]
        out = c.evaluate(feed(), NOW, ENV, True, lambda *args: {"results": results})
        row = out["events"][0]
        self.assertEqual([x["url"] for x in row["candidates"]], [URL])
        self.assertEqual(row["rejected"], {"unusable": 0, "language": 1, "duplicate": 1, "differentStory": 2})

    def test_free_match_is_reported_and_not_searched_again(self):
        self.collect.return_value = ([{"host": "spa.gov.sa", "kind": "state", "title": TITLE, "published": NOW,
                                       "url": "https://news.google.com/a"}], [])
        other = event(2, title="Lebanon cabinet approves new banking reform law after long debate")
        send = Mock(return_value={"results": []})
        out = c.evaluate(feed([event(1), other]), NOW, ENV, True, send)
        self.assertEqual([e["eventId"] for e in out["officialFeeds"]["events"]], ["event_001"])
        self.assertEqual([e["eventId"] for e in out["events"]], ["event_002"])
        send.assert_called_once()

    def test_unreadable_free_source_stops_paid_searches(self):
        self.collect.return_value = ([], ["wam.ae"])
        out = c.evaluate(feed(), NOW, ENV, True, lambda *args: self.fail("paid call without a baseline"))
        self.assertEqual(out["status"], "baseline_incomplete")
        self.assertEqual(out["requests"], {"exa": 0})

    def test_free_sources_run_without_an_exa_key_but_never_in_plan_mode(self):
        env = {"MENA_CONNECTOR_SHADOW_ENABLED": "true"}
        c.evaluate(feed(), NOW, env, False)
        self.collect.assert_not_called()
        out = c.evaluate(feed(), NOW, env, True, lambda *args: self.fail("network call"))
        self.collect.assert_called_once()
        self.assertEqual(out["officialFeeds"]["status"], "complete")

    def test_scorecard_keeps_counts_but_no_paid_provider_urls(self):
        out = c.evaluate(feed(), NOW, ENV, True, Mock(side_effect=mocked))
        card = c.scorecard(out)
        self.assertEqual(card["exa"], {"searches": 1, "eventsAdded": ["event_001"],
                                       "rejected": {"unusable": 2, "language": 0, "duplicate": 1, "differentStory": 0}})
        self.assertNotIn(URL, json.dumps(card))
        self.assertIn("| Added by Exa (1 searches) | 1 |", c.markdown(card))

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
