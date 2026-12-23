"""Offline Adveron Trends pilot. Only a reviewed private runner could supply live dependencies."""
import argparse
import hashlib
import json
import math
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

PILOT = "mena-trends-v1"
LIFETIME = 20
DAILY = 2
APPROVAL_SECONDS = 5400
REQUEST_SECONDS = 20
MAX_BYTES = 1_000_000
BALANCE = "https://api.adveron.com/v1/balance"
INTEREST = "https://api.adveron.com/v1/discover/trends/interest"
COUNTRIES = ("AE", "SA")
TERM = "solar energy"
WINDOW = "7d"

# Schema contract for a separately provisioned, single-host private volume.
# Only the synthetic tests create databases. A missing ledger must never reset spend.
SCHEMA = """
CREATE TABLE pilot (id TEXT PRIMARY KEY, starts INTEGER NOT NULL, expires INTEGER NOT NULL);
CREATE TABLE slots (
    token TEXT PRIMARY KEY,
    day TEXT NOT NULL,
    state TEXT NOT NULL CHECK (state IN ('pending','complete','blocked'))
);
"""


@dataclass(frozen=True)
class Approval:
    enabled: bool = False
    manual_main: bool = False
    terms_cleared: bool = False
    fresh: bool = False
    holds_clear: bool = False
    checked_at: int = 0
    key_expires: int = 0


def report():
    return {"schemaVersion": 1, "mode": "plan", "status": "plan_only",
            "provider": "adveron", "operation": "trends_interest",
            "plannedMax": len(COUNTRIES), "dailyLimit": DAILY, "lifetimeLimit": LIFETIME,
            "creditsReserved": 0, "creditsConfirmed": 0, "balanceAttempts": 0,
            "searchAttempts": 0, "validBuckets": 0, "partialBuckets": 0,
            "unverified": True, "corroboration": False, "productionReady": False,
            "productionWrites": False}


def query(country):
    if country not in COUNTRIES:
        raise ValueError("unapproved country")
    return {"q": TERM, "country": country, "since": WINDOW}


def token_for(country, day):
    canonical = "\n".join((PILOT, day, INTEREST, urlencode(sorted(query(country).items()))))
    return hashlib.sha256(canonical.encode()).hexdigest()


def connect(path):
    # Privacy and persistence verification by the runner is an additional prerequisite.
    path = Path(path)
    if not path.is_absolute() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("invalid ledger path")
    for item in (path.parent, path):
        stat = item.stat()
        if stat.st_uid != os.getuid() or stat.st_mode & 0o077:
            raise ValueError("ledger not private")
    return sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=2)


def approved_at(approval, now):
    return (now.utcoffset() == timedelta(0) and type(approval.checked_at) is int
            and 0 <= now.timestamp() - approval.checked_at < APPROVAL_SECONDS)


def check_window(db, now, key_expires):
    [(pilot, start, end)] = db.execute("SELECT id, starts, expires FROM pilot")
    if (now.utcoffset() != timedelta(0) or pilot != PILOT or type(start) is not int or type(end) is not int
            or type(key_expires) is not int or not 0 < end - start <= 30 * 86400
            or now.timestamp() < start):
        raise ValueError("outside safe window")
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    cutoff = min(end, key_expires, midnight.timestamp()) - 60
    if now.timestamp() >= cutoff:
        raise ValueError("outside safe window")
    return cutoff


def check_dispatch(now, approval, reserved_day, start, deadline):
    if (not approved_at(approval, now) or now.date().isoformat() != reserved_day
            or not start <= now.timestamp() < deadline):
        raise ValueError("dispatch outside reservation")


def reserve(path, clock, country, key_expires):
    """Serialize all runners. Any unresolved call locks the entire pilot, including after a crash."""
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        if db.execute("PRAGMA journal_mode").fetchone()[0] != "delete":
            raise ValueError("unsupported journal")
        db.execute("BEGIN IMMEDIATE")
        now = clock()
        check_window(db, now, key_expires)
        day = now.date().isoformat()
        token = token_for(country, day)
        slots = list(db.execute("SELECT token, day, state FROM slots LIMIT ?", (LIFETIME + 1,)))
        if len(slots) > LIFETIME:
            raise ValueError("ledger exceeds cap")
        for old, stamp, _ in slots:
            if date.fromisoformat(stamp).isoformat() != stamp or old not in {
                    token_for(code, stamp) for code in COUNTRIES}:
                raise ValueError("unexpected slot")
        if any(state != "complete" or date > day for _, date, state in slots):
            return "circuit_open", None
        if len(slots) >= LIFETIME or sum(date == day for _, date, _ in slots) >= DAILY:
            return "budget_exhausted", None
        if any(old == token for old, _, _ in slots):
            return "duplicate", None
        db.execute("INSERT INTO slots VALUES (?, ?, 'pending')", (token, day))
        return day, token  # committed before the caller receives permission to send


def finish(path, token, state):
    with closing(connect(path)) as db, db:
        db.execute("PRAGMA synchronous=FULL")
        changed = db.execute("UPDATE slots SET state=? WHERE token=? AND state='pending'", (state, token))
        if changed.rowcount != 1:
            raise ValueError("lost reservation")


def unique_object(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError("duplicate JSON field")
        obj[key] = value
    return obj


def reject_constant(_):
    raise ValueError("invalid JSON constant")


def decode(response, expected_charge):
    # Private transport contract: status, all charge header values, capped bytes.
    status, charges, body = response
    if status != 200 or charges != [str(expected_charge)] or len(body) > MAX_BYTES:
        raise ValueError("unconfirmed response")
    return json.loads(body, object_pairs_hook=unique_object, parse_constant=reject_constant)["data"]


def validate_balance(response):
    data = decode(response, 0)
    available = data["total_spendable"]
    debt = data["overage_debt"]
    if (type(available) not in (int, float) or not math.isfinite(available)
            or available < DAILY or type(debt) not in (int, float) or debt != 0):
        raise ValueError("balance unavailable")


def metrics(response, country):
    data = decode(response, 1)
    if any(data[k] != v for k, v in query(country).items()):
        raise ValueError("unexpected search")
    series = data["series"]
    if not isinstance(series, list) or len(series) > 1000:
        raise ValueError("invalid series")
    partial = 0
    seen = set()
    for bucket in series:
        start = datetime.fromisoformat(bucket["start"])
        value, flag = bucket["value"], bucket["is_partial"]
        if (start.utcoffset() != timedelta(0) or start in seen or type(flag) is not bool
                or type(value) not in (float, int) or not 0 <= value <= 100):
            raise ValueError("invalid bucket")
        seen.add(start)
        partial += int(flag)
    return len(series) - partial, partial


def evaluate(*, live=False, approval=Approval(), verified_store=None, credential=None,
             send=None, clock=lambda: datetime.now(timezone.utc)):
    """Dependency boundary. No production store verifier, credential loader or sender is installed."""
    out = report()
    if not live or approval.enabled is not True:
        return out
    gates = (approval.manual_main, approval.terms_cleared, approval.fresh, approval.holds_clear)
    if not all(v is True for v in gates):
        return dict(out, status="ineligible")
    if verified_store is None or os.environ.get("GITHUB_ACTIONS") or os.environ.get("RUNNER_ENVIRONMENT"):
        return dict(out, status="private_runner_required")
    token = None
    try:
        if not approved_at(approval, clock()):
            return dict(out, status="ineligible")
        path = verified_store()  # trusted adapter only, never a dispatch input
        if not path or send is None or credential is None:
            return dict(out, status="unconfigured")
        with closing(connect(path)) as db:
            check_window(db, clock(), approval.key_expires)
        if not approved_at(approval, clock()):
            return dict(out, status="ineligible")
        key = credential()
        if not isinstance(key, str) or not key or not key.isascii() or not key.isprintable() or " " in key:
            return dict(out, status="credential_unavailable")
        if not approved_at(approval, clock()):
            return dict(out, status="ineligible")

        def dispatch(url, request_headers, reserved_day, counter):
            with closing(connect(path)) as db:
                start = clock()
                cutoff = check_window(db, start, approval.key_expires)
            if start.date().isoformat() != reserved_day or not approved_at(approval, start):
                raise ValueError("expired reservation")
            # A pause must never restart the timeout. The sender must enforce
            # this same exclusive UTC deadline at the wire and during reads.
            deadline = min(start.timestamp() + REQUEST_SECONDS, cutoff,
                           approval.checked_at + APPROVAL_SECONDS)
            check_dispatch(clock(), approval, reserved_day, start.timestamp(), deadline)
            out[counter] += 1
            response = send(url, request_headers, deadline=deadline)
            # Even a valid response is ambiguous after the deadline.
            check_dispatch(clock(), approval, reserved_day, start.timestamp(), deadline)
            return response

        headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
        for country in COUNTRIES[:DAILY]:
            day, token = reserve(path, clock, country, approval.key_expires)
            if token is None:
                return dict(out, status=day)
            out["creditsReserved"] += 1
            out["mode"] = "shadow"
            if not out["balanceAttempts"]:
                validate_balance(dispatch(BALANCE, headers, day, "balanceAttempts"))
            url = INTEREST + "?" + urlencode(query(country))
            response = dispatch(url, {**headers, "Idempotency-Key": token}, day, "searchAttempts")
            valid, partial = metrics(response, country)
            out["creditsConfirmed"] += 1
            out["validBuckets"] += valid
            out["partialBuckets"] += partial
            finish(path, token, "complete")
            token = None
        return dict(out, status="completed")
    except Exception:
        # Never serialize arbitrary transport errors, which can contain URLs, bodies or headers.
        if token:
            try:
                finish(path, token, "blocked")
            except Exception:
                pass  # committed pending slot already inhibits every subsequent reservation
        return dict(out, status="circuit_open")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--live", action="store_true", help="unsupported without a reviewed private runner")
    args = parser.parse_args()
    if args.live:
        parser.error("live execution disabled: no verified durable private ledger")
    print(json.dumps(evaluate(), sort_keys=True))


if __name__ == "__main__":
    main()
