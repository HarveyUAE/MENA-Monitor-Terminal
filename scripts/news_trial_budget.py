"""Conservative cost reservations for the isolated news trial. Units are micro-USD."""
import math
import os
from datetime import datetime, timezone

import ai_usage
from ai_drafts import post_json, OPENAI_URL

EMBED = "text-embedding-3-small"
ROUTINE = "gpt-6-luna"
REVIEW = "gpt-6.1-terra"
# Standard short-context list prices in cents per million input and output tokens.
RATES = {EMBED: (2, 0), ROUTINE: (10, 50), REVIEW: (100, 500)}
SLOT = 30000
DAY = 12 * SLOT
TRIAL = 14 * DAY
LEDGER_KEY = "trial|news-shadow|openai"
SUNSET = datetime(2027, 1, 10, tzinfo=timezone.utc)


def period(now):
    return int(now.timestamp()) // 7200


def dollars(value):
    return math.floor(float(value) * 1_000_000)


def reserve(ledger, now, folder, run_id):
    """The workflow publishes this transaction BEFORE using the credential."""
    slot = period(now)
    first = ledger.get("firstSlot", slot)
    day = now.date().isoformat()
    if not 0 <= slot - first < 168 or now >= SUNSET or slot <= ledger.get("lastSlot", -1):
        return False
    if (slot + 1) * 7200 - now.timestamp() < 600:
        return False
    cap = min(DAY, dollars(os.getenv("NEWS_SHADOW_DAILY_USD", ".36")))
    shared = dollars(os.getenv("AI_DAILY_USD", "3"))
    today = ledger["days"].get(day, {}).get(LEDGER_KEY, {})
    used = round(today.get("usd", 0) * 1e6)
    # Leave the final 25% of the shared allowance for assessments and briefings.
    if shared <= 0 or used + SLOT > cap or ledger["totalMicro"] + SLOT > TRIAL:
        return False
    if math.ceil(ai_usage.spent(folder, day) * 1e6) + SLOT > shared * ai_usage.ROUTINE_SHARE:
        return False
    row = ledger["days"].setdefault(day, {}).setdefault(
        LEDGER_KEY, {"calls": 0, "usdCalls": 0, "in": 0, "out": 0, "usd": 0})
    ledger.update(firstSlot=first, lastSlot=slot, pending=run_id, totalMicro=ledger["totalMicro"] + SLOT)
    row["usd"] = (used + SLOT) / 1e6
    return True


def settle(ledger, now, run_id, meter):
    if not run_id or ledger.get("pending") != run_id or ledger["lastSlot"] != period(now):
        raise ValueError("No matching reservation")
    row = ledger["days"][now.date().isoformat()][LEDGER_KEY]
    refund = SLOT - meter.used
    ledger["totalMicro"] -= refund
    row["usd"] = (round(row["usd"] * 1e6) - refund) / 1e6
    for field in ("calls", "usdCalls", "in", "out"):
        row[field] += meter.stats[field]
    del ledger["pending"]


def price(model, asked, generated):
    a, b = RATES[model]
    return (a * asked + b * generated + 99) // 100


class StopTrial(Exception):
    pass


class Meter:
    def __init__(self, key, slot, send=post_json, clock=lambda: datetime.now(timezone.utc)):
        self.key, self.slot, self.send, self.clock = key, slot, send, clock
        self.used = 0
        self.stats = {"calls": 0, "usdCalls": 0, "in": 0, "out": 0}

    def call(self, payload):
        model = payload["model"]
        output = payload.get("max_completion_tokens", 0)
        # UTF-8 byte count bounds byte-level tokens. Allow extra framing for two chat messages.
        if model == EMBED:
            texts = payload["input"]
            url = "https://api.openai.com/v1/embeddings"
        else:
            texts = [m["content"] for m in payload["messages"]]
            url = OPENAI_URL
        bound = sum(len(t.encode()) + 16 for t in texts) + 512
        worst = price(model, bound, output)
        if not self.key or period(self.clock()) != self.slot or self.used + worst > SLOT:
            raise StopTrial("budget or time limit")
        self.used += worst
        self.stats["calls"] += 1
        self.stats["usdCalls"] += 1
        # No provider fallback or transport retries. Keep the charge on any uncertain response.
        try:
            data = self.send(url, payload, {"Authorization": "Bearer " + self.key}, timeout=30)
            usage = data["usage"]
            asked, total = usage["prompt_tokens"], usage["total_tokens"]
            if type(asked) is not int or type(total) is not int or not 0 < asked <= total:
                raise ValueError
            actual = price(model, asked, total - asked)
            if actual > worst:
                self.used = SLOT
                raise ValueError
        except Exception:
            raise StopTrial("provider or usage unavailable") from None
        self.stats["in"] += asked
        self.stats["out"] += total - asked
        self.used -= worst - actual
        return data
