"""Two AI readers for what the rules leave in doubt. Neither sees the rules' verdict or the other reader's answer.

first()   OpenAI's small model, asked for probabilities.
second()  a larger model, asked in words. It may say that the reports do not settle the question.

They cost a few cents a day. A call that fails answers None, and the caller leaves things as they are until the next run.
Most of the cost is the fixed text of each call, so a job collects its questions for half an hour. Its money is spread over the day, so that the
evening's stories are read as well as the morning's.
"""
import json
import math
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import ai_usage
from ai_drafts import OPENAI_URL, DraftError, post_json, reply_text
from settled import save

FIRST, SECOND = "gpt-6-luna", "gpt-6.1-terra"
DECISIONS_URL = "https://api.openai.com/v1/decisions"
WORKERS, BATCH = 8, 8
FIRST_SECONDS, SECOND_SECONDS = 20, 60
SECONDS = 100           # for all calls of one run together, unless AI_BUDGET_SECONDS says otherwise
KEEP_DAYS = 2           # how long an answer stays after its report has left the feed
PAUSE = timedelta(minutes=24)   # between two rounds of questions of one job: every second refresh, a few minutes early or late
AT_ONCE = .25           # the share of a day's money that is there at midnight UTC. The rest comes evenly over the day
USAGE = Path(__file__).resolve().parents[1] / "data/ai-usage"


def update(path, about, answers, todo, live, ask, limit, job, daily_usd, now, key, urgent=()):
    """Ask the readers ``ask(questions, readers)`` about the first ``limit`` questions when there is a key and money left, and write the file.
    ``live`` holds the names of the reports in the feed: answers about others go after a while. With ``urgent`` ones
    among them a round doesn't wait for the pause. They alone may use what is left of the day's money."""
    since = (now - timedelta(days=KEEP_DAYS)).isoformat(timespec="seconds")
    answers = {k: row for k, row in answers.items() if str(row.get("at")) >= since or live.issuperset(k.split("-"))}
    folder, new = Path(os.environ.get("AI_USAGE_DIR", "").strip() or USAGE), {}
    spent = ai_usage.spent(folder, now.strftime("%Y-%m-%d"), {job})
    print(f"{len(todo)} questions, {len(answers)} answers kept")
    if spent >= so_far(daily_usd, now):
        todo = list(urgent)
    if not key:
        print("OPENAI_API_KEY is not set: the rules decide alone")
    elif not todo or ai_usage.over_limit(now) or spent >= daily_usd:
        print("no questions, or no budget left for now: the rules decide alone")
    elif not urgent and max((row.get("at") or "" for row in answers.values()), default="") > (now - PAUSE).isoformat(timespec="seconds"):
        print("asked a moment ago: these wait for the next round")
    else:
        readers = Readers(key)
        new = {k: {"at": now.isoformat(timespec="seconds"), **row} for k, row in ask(todo[:limit], readers).items()}
        print(f"asked {min(len(todo), limit)}, settled {len(new)}")
        if readers.why.failed:
            print(f"::warning::{readers.why.failed} readings failed ({readers.why.last}). The rules decide until the next run.")
    save(path, about, {**answers, **new})
    return new


def so_far(daily_usd, now):
    """How much of a day's money may be gone by now."""
    return daily_usd * (AT_ONCE + (1 - AT_ONCE) * (now.hour * 60 + now.minute) / 1440)


class Readers:
    def __init__(self, key, send=post_json):
        self.headers, self.send, self.why, self.late = {"Authorization": f"Bearer {key}"}, send, Trouble(), False
        self.deadline = time.monotonic() + float(os.environ.get("AI_BUDGET_SECONDS", "").strip() or SECONDS)

    def _ask(self, url, payload, seconds, task, model, tier):
        """The reply, or None. Every billed reply is recorded before anything in it can be wrong."""
        left = self.deadline - time.monotonic()
        if self.why.stop or left < 2:       # what was answered so far is kept, and the rest waits for the next run
            self.late = True
            return None
        try:
            data = self.send(url, payload, self.headers, timeout=min(seconds, left))
            used = data.get("usage") or {}
            if "input_tokens" in used:      # the Decisions API bills what it reads and nothing that it writes
                used = {"prompt_tokens": used["input_tokens"], "total_tokens": used["input_tokens"]}
            with self.why.lock:
                ai_usage.record(task, f"openai/{model}", tier, used)
            return data
        except (DraftError, AttributeError, TypeError) as error:
            self.why.note(str(error))
            return None

    def first(self, texts, questions, task):
        """For each text, {question name: answer}, or None."""
        def one(text):
            data = self._ask(DECISIONS_URL, {"model": FIRST, "input": text, "questions": questions}, FIRST_SECONDS, task, FIRST, "openai")
            try:
                found = {answer["name"]: answer for answer in data["answers"]}
                return {q["name"]: number(found[q["name"]]["probability"]) if q["type"] == "predicate" else known(q, found[q["name"]]["choice"])
                        for q in questions}
            except (KeyError, TypeError, ValueError) as error:
                if data is not None and "refusal" not in str(data.get("answers"))[:2000]:
                    self.why.note(f"unusable reply: {type(error).__name__}")
                return None
        with ThreadPoolExecutor(WORKERS) as pool:
            return list(pool.map(one, texts))

    def second(self, texts, rule, answers, task):
        """For each text, one of ``answers``, or None."""
        def few(batch):
            body = "\n\n".join(f"ITEM {n}\n{text}" for n, text in enumerate(batch, 1))
            payload = {"model": SECOND, "messages": [{"role": "system", "content": rule}, {"role": "user", "content": body}],
                       "reasoning_effort": "low", "max_completion_tokens": 16_000, "response_format": {"type": "json_object"}, "service_tier": "flex"}
            data = self._ask(OPENAI_URL, payload, SECOND_SECONDS, task, SECOND, "openai-flex")
            try:
                said = json.loads(reply_text(data)[0])["answers"]
                return [said.get(str(n)) if said.get(str(n)) in answers else None for n in range(1, len(batch) + 1)]
            except (DraftError, KeyError, TypeError, ValueError, AttributeError) as error:
                if data is not None:
                    self.why.note(f"unusable reply: {type(error).__name__}")
                return [None] * len(batch)
        with ThreadPoolExecutor(WORKERS) as pool:
            return [answer for batch in pool.map(few, [texts[i:i + BATCH] for i in range(0, len(texts), BATCH)]) for answer in batch]


class Trouble:
    """Counts failed calls, so that a refused account or an outage ends the run early."""
    LIMIT = 8

    def __init__(self):
        self.lock, self.failed, self.last = threading.Lock(), 0, ""

    def note(self, why):
        with self.lock:
            self.failed += 1
            self.last = why.split(":")[0][:40]
        print(f"  reader: {why[:160]}", file=sys.stderr)

    @property
    def stop(self):
        return self.failed >= self.LIMIT


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("not a probability")
    return float(value)


def known(question, value):
    if value not in {choice["value"] for choice in question["choices"]}:
        raise ValueError("not one of the choices")
    return value
