"""Synthetic fixtures only. Never use an installed credential, live service or persistent store."""
import http.client
import io
import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import adveron_shadow as a

NOW = datetime(2026, 12, 26, 12, tzinfo=timezone.utc)
START = int(NOW.timestamp())
END = START + 30 * 86400
FAKE = "synthetic-private-token"


def response(data, charge="1"):
    return 200, [charge], json.dumps({"data": data, "meta": {"request_id": "private-id"}}).encode()


def fixture(url, headers, *, deadline=None):
    if url == a.BALANCE:
        return response({"total_spendable": 100, "overage_debt": 0}, "0")
    country = parse_qs(urlsplit(url).query)["country"][0]
    return response({**a.query(country), "text": "secret response", "author": "private-name",
                     "series": [{"start": "2026-12-25T00:00:00Z", "value": 19, "is_partial": False},
                                {"start": "2026-12-26T00:00:00Z", "value": 51, "is_partial": True}]})


class AdveronTest(unittest.TestCase):
    def setUp(self):
        for name in ("socket.socket", "socket.create_connection", "socket.getaddrinfo", "socket.gethostbyname"):
            guard = self.enterContext(patch(name, side_effect=AssertionError("network forbidden")))
            self.addCleanup(guard.assert_not_called)
        # Simulate a single private test host even when unittest runs inside Actions.
        self.host = self.enterContext(patch.object(a, "os", environ={}, getuid=os.getuid))
        self.path = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "test.sqlite"
        self.path.touch(mode=0o600)
        with closing(sqlite3.connect(self.path)) as db, db:
            db.executescript(a.SCHEMA)
            db.execute("INSERT INTO pilot VALUES (?, ?, ?)", (a.PILOT, START, END))
        self.now = NOW
        self.send = Mock(side_effect=fixture)
        self.loader = Mock(return_value=FAKE)
        self.store = Mock(return_value=self.path)

    def run_shadow(self, **changes):
        approval = a.Approval(enabled=True, manual_main=True, terms_cleared=True,
                              fresh=True, holds_clear=True, checked_at=int(self.now.timestamp()), key_expires=END)
        return a.evaluate(live=True, approval=replace(approval, **changes), credential=self.loader,
                          verified_store=self.store, send=self.send, clock=lambda: self.now)

    def test_plan_and_cli(self):
        out = a.evaluate(verified_store=self.store, credential=self.loader, send=self.send)
        self.assertEqual(out["mode"], "plan")
        with patch("sys.argv", ["shadow"]), redirect_stdout(io.StringIO()) as stream:
            a.main()
        self.assertEqual(json.loads(stream.getvalue()), out)
        with patch("sys.argv", ["shadow", "--live"]), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            a.main()
        self.assertEqual(self.run_shadow(enabled=False), out)
        self.loader.assert_not_called()
        self.store.assert_not_called()
        self.send.assert_not_called()

    def test_approval_and_hosted_runner(self):
        for denied in ("manual_main", "terms_cleared", "fresh", "holds_clear"):
            self.assertEqual(self.run_shadow(**{denied: False})["status"], "ineligible")
        for stamp in (START - 5401, START + 1):
            self.assertEqual(self.run_shadow(checked_at=stamp)["status"], "ineligible")
        self.host.environ["GITHUB_ACTIONS"] = "true"
        self.assertEqual(self.run_shadow()["status"], "private_runner_required")
        self.store.assert_not_called()
        self.loader.assert_not_called()
        self.send.assert_not_called()

    def test_missing_or_unsafe_store(self):
        self.store.return_value = None
        self.assertEqual(self.run_shadow()["status"], "unconfigured")
        self.store.return_value = self.path
        self.path.chmod(0o644)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.path.unlink()
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertFalse(self.path.exists())
        self.loader.assert_not_called()
        self.send.assert_not_called()

    def test_expiry_and_missing_credential(self):
        for key in (None, "", "  ", "invalid\nheader"):
            self.loader.return_value = key
            self.assertEqual(self.run_shadow()["status"], "credential_unavailable")
        self.loader.reset_mock()
        self.assertEqual(self.run_shadow(key_expires=START)["status"], "circuit_open")
        self.now += timedelta(days=30)
        self.assertEqual(self.run_shadow(key_expires=END + 86400)["status"], "circuit_open")
        self.loader.assert_not_called()
        self.send.assert_not_called()

    def test_only_fixed_reads_and_public_metrics(self):
        out = self.run_shadow()
        self.assertEqual(out, dict(a.report(), status="completed", mode="shadow", creditsReserved=2,
                                   creditsConfirmed=2, balanceAttempts=1, searchAttempts=2,
                                   validBuckets=2, partialBuckets=2))
        self.assertEqual(set(out), {
            "schemaVersion", "mode", "status", "provider", "operation", "plannedMax",
            "dailyLimit", "lifetimeLimit", "creditsReserved", "creditsConfirmed",
            "balanceAttempts", "searchAttempts", "validBuckets", "partialBuckets",
            "unverified", "corroboration", "productionReady", "productionWrites",
        })
        self.assertEqual(self.send.call_count, 3)
        self.assertEqual([c.kwargs["deadline"] for c in self.send.call_args_list], [START + 20] * 3)
        self.assertEqual(self.send.call_args_list[0].args[0], "https://api.adveron.com/v1/balance")
        for country, call in zip(("AE", "SA"), self.send.call_args_list[1:]):
            url, headers = call.args
            self.assertEqual(url, "https://api.adveron.com/v1/discover/trends/interest"
                             f"?q=solar+energy&country={country}&since=7d")
            self.assertEqual(headers["Authorization"], "Bearer " + FAKE)
            self.assertEqual(headers["Idempotency-Key"], a.token_for(country, "2026-12-26"))
        for marker in (FAKE, "secret response", "private-name", "private-id", a.TERM, "https://"):
            self.assertNotIn(marker, json.dumps(out))
            self.assertNotIn(marker.encode(), self.path.read_bytes())
        self.assertFalse(out["productionWrites"])
        self.assertFalse(out["corroboration"])
        self.assertFalse(out["productionReady"])
        self.assertTrue(out["unverified"])

    def test_calendar_rollover_does_not_replenish_lifetime(self):
        for i in range(10):
            self.now = NOW + timedelta(days=i)
            self.assertEqual(self.run_shadow()["creditsConfirmed"], 2)
            self.assertEqual(self.run_shadow()["status"], "budget_exhausted")
        self.now += timedelta(days=1)
        self.assertEqual(self.run_shadow()["status"], "budget_exhausted")
        self.assertEqual(self.send.call_count, 30)  # ten free checks and twenty searches

    def test_racing_reservations_and_crash(self):
        def attempt(_):
            return a.reserve(self.path, lambda: NOW, "AE", END)
        with ThreadPoolExecutor(max_workers=4) as workers:
            results = list(workers.map(attempt, range(4)))
        self.assertEqual(sum(token is not None for _, token in results), 1)
        self.now += timedelta(days=1)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.send.assert_not_called()

    def test_duplicate_after_provider_replay_window(self):
        self.now = NOW + timedelta(hours=12)
        _, token = a.reserve(self.path, lambda: self.now, "AE", END)
        a.finish(self.path, token, "complete")
        self.now += timedelta(hours=13)
        self.assertEqual(self.run_shadow()["status"], "duplicate")
        self.send.assert_not_called()
        self.assertNotEqual(token, a.token_for("SA", "2026-12-27"))
        self.assertNotEqual(token, a.token_for("AE", "2026-12-28"))

    def test_persisted_pending_after_completion_write_failure(self):
        with patch.object(a, "finish", side_effect=sqlite3.OperationalError("private path")):
            out = self.run_shadow()
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["searchAttempts"], 1)
        self.assertNotIn("private path", json.dumps(out))
        self.now += timedelta(days=1)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertEqual(self.send.call_count, 2)

    def test_sender_refuses_paused_search_at_wire(self):
        self.now = NOW.replace(hour=23, minute=58, second=55)
        expected = self.now.timestamp() + 5  # UTC midnight less the safety margin
        dispatched = []

        def guarded(url, headers, *, deadline):
            if url != a.BALANCE:
                self.now += timedelta(seconds=65)
            if self.now.timestamp() >= deadline:
                raise TimeoutError
            dispatched.append(url)
            return fixture(url, headers)

        self.send.side_effect = guarded
        out = self.run_shadow()
        self.assertEqual([c.kwargs["deadline"] for c in self.send.call_args_list], [expected] * 2)
        self.assertEqual(dispatched, [a.BALANCE])
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertEqual(self.send.call_count, 2)

    def test_reservation_day_changes_before_preflight(self):
        self.now = NOW.replace(hour=23, minute=58)
        self.check_paused_reservation(120, int(self.now.timestamp()))

    def test_approval_expires_after_reservation_before_preflight(self):
        self.check_paused_reservation(1, START - 5399)

    def check_paused_reservation(self, seconds, checked_at):
        reserve = a.reserve

        def delayed(*args):
            result = reserve(*args)
            self.now += timedelta(seconds=seconds)
            return result

        with patch.object(a, "reserve", side_effect=delayed):
            out = self.run_shadow(checked_at=checked_at)
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["creditsReserved"], 1)
        self.assertEqual(out["balanceAttempts"], 0)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.send.assert_not_called()

    def test_approval_deadline_bounds_preflight_and_search(self):
        def delayed(url, headers, *, deadline):
            self.now += timedelta(seconds=1)
            return fixture(url, headers)

        self.send.side_effect = delayed
        out = self.run_shadow(checked_at=START - 5398)
        self.assertEqual([c.kwargs["deadline"] for c in self.send.call_args_list], [START + 2] * 2)
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["creditsConfirmed"], 0)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")

    def test_key_margin_bounds_dispatch(self):
        self.assertEqual(self.run_shadow(key_expires=START + 65)["status"], "completed")
        self.assertEqual([c.kwargs["deadline"] for c in self.send.call_args_list], [START + 5] * 3)

    def test_midnight_pause_inside_sender_blocks_restart(self):
        self.now = NOW.replace(hour=23, minute=58)
        dates = []

        def delayed(url, headers, **kwargs):
            if url != a.BALANCE:
                if len(dates) == 1:
                    self.now += timedelta(minutes=2)
                # Simulate a noncompliant sender returning success after midnight.
                dates.append(self.now.date())
            return fixture(url, headers)

        self.send.side_effect = delayed
        first = self.run_shadow()
        restart = self.run_shadow()
        self.assertLessEqual(dates.count(self.now.date()), 2, dates)
        self.assertEqual(first["status"], "circuit_open")
        self.assertEqual(first["creditsConfirmed"], 1)
        self.assertEqual(restart["status"], "circuit_open")
        self.assertEqual(len(dates), 2)

    def slow_setup(self, adapter, result):
        def delayed():
            self.now += timedelta(seconds=2)
            return result

        adapter.side_effect = delayed
        out = self.run_shadow(checked_at=START - 5399)
        self.assertEqual(out["balanceAttempts"], 0)
        self.send.assert_not_called()

    def test_approval_expires_during_store_check(self):
        self.slow_setup(self.store, self.path)
        self.loader.assert_not_called()

    def test_approval_expires_during_credential_load(self):
        self.slow_setup(self.loader, FAKE)

    def test_duplicate_balance_blocks_search_and_restart(self):
        body = br'{"data":{"overage_debt":1,"overage_\u0064ebt":0,"total_spendable":100}}'
        self.send.return_value = (200, ["0"], body)
        self.send.side_effect = None
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.send.assert_called_once()

    def test_conflicting_fields_and_nonstandard_constants(self):
        balance = fixture(a.BALANCE, {})[2]
        search = fixture(a.INTEREST + "?country=AE", {})[2]
        for field, conflict in ((b'total_spendable', b'0'), (b'overage_debt', b'1'),
                                (b'q', b'"wrong"'), (b'country', b'"XX"'), (b'since', b'"1d"'),
                                (b'value', b'101'), (b'is_partial', b'null'), (b'start', b'false'),
                                (b'data', b'null'), (b'request_id', b'null')):
            free = field in (b'total_spendable', b'overage_debt')
            original = balance if free else search
            key = b'"' + field + b'":'
            body = original.replace(key, key + conflict + b',' + key, 1)
            self.assertNotEqual(original, body)
            with self.subTest(field=field), self.assertRaises(ValueError):
                if free:
                    a.validate_balance((200, ["0"], body))
                else:
                    a.metrics((200, ["1"], body), "AE")
        for constant in (b'NaN', b'Infinity', b'-Infinity'):
            with self.subTest(constant=constant), self.assertRaises(ValueError):
                a.decode((200, ["1"], search.replace(b'"private-id"', constant)), 1)

    def test_expiry_during_preflight(self):
        def stall(url, headers, *, deadline):
            self.now += timedelta(minutes=3)
            return fixture(url, headers)

        self.send.side_effect = stall
        out = self.run_shadow(key_expires=START + 120)
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["creditsReserved"], 1)
        self.assertEqual(out["searchAttempts"], 0)
        self.send.assert_called_once()

    def test_corrupt_ledger_and_missing_schema(self):
        for content in (b"broken database", b""):
            self.path.write_bytes(content)
            self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.send.assert_not_called()

    def test_wrong_charge_stops_second_search(self):
        self.send.side_effect = [fixture(a.BALANCE, {}), response({}, "2")]
        out = self.run_shadow()
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["searchAttempts"], 1)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertEqual(self.send.call_count, 2)

    def test_no_dispatch_near_utc_rollover(self):
        self.now = NOW.replace(hour=23, minute=59, second=45)
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.send.assert_not_called()

    def test_failed_balance_locks_future_runs(self):
        self.send.side_effect = [response({"total_spendable": 100, "overage_debt": 1}, "0")]
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertEqual(self.run_shadow()["searchAttempts"], 0)
        self.send.assert_called_once()

    def test_protocol_failure_no_retry_or_error_leak(self):
        self.send.side_effect = [fixture(a.BALANCE, {}), http.client.IncompleteRead(b"private body")]
        out = self.run_shadow()
        self.assertEqual(out["status"], "circuit_open")
        self.assertEqual(out["creditsReserved"], 1)
        self.assertEqual(out["creditsConfirmed"], 0)
        self.assertNotIn("private", json.dumps(out))
        self.assertEqual(self.run_shadow()["status"], "circuit_open")
        self.assertEqual(self.send.call_count, 2)

    def test_blocked_responses(self):
        for status in (302, 400, 401, 402, 403, 409, 429, 500, 502, 503, 504):
            with self.assertRaises(ValueError):
                a.decode((status, ["1"], b"{}"), 1)
        for charges in ([], ["0"], ["2"], ["1", "1"]):
            with self.assertRaises(ValueError):
                a.decode((200, charges, b"{}"), 1)
        for body in (b"bad", b" " * (a.MAX_BYTES + 1)):
            with self.assertRaises(ValueError):
                a.decode((200, ["1"], body), 1)

    def test_malformed_buckets(self):
        bucket = {"start": "2026-12-26T00:00:00Z", "value": 5, "is_partial": False}
        for bad in ({"value": True}, {"value": -1}, {"value": 101}, {"value": float("nan")},
                    {"start": "invalid"}, {"is_partial": "false"}):
            with self.assertRaises(ValueError):
                a.metrics(response({**a.query("AE"), "series": [{**bucket, **bad}]}), "AE")

    def test_manual_plan_workflow(self):
        yml = (Path(__file__).resolve().parents[1] / ".github/workflows/adveron-shadow.yml").read_text()
        self.assertIn("workflow_dispatch:", yml)
        self.assertIn("contents: read", yml)
        for forbidden in ("schedule:", "push:", "pull_request:", "secrets.", "--live", "ADVERON_API_KEY"):
            self.assertNotIn(forbidden, yml)
