#!/usr/bin/env python3
"""One-week, read-only check of the news relevance rules by OpenAI's Decisions API. See docs/FILTER-TRIAL.md.

It reads the feeds as the collector does, notes what the rules keep and drop, and asks the model about both. It writes only
data/filter-shadow.json and its own spending file. Nothing the site shows reads either one.
"""
import argparse
import copy
import hashlib
import json
import math
import os
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import ai_usage
import fetch_feeds as wire
from ai_drafts import DraftError, post_json
from atomic_io import write_json

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LABELLED = ROOT / "tests" / "fixtures" / "news-relevance.json"
MODEL = "gpt-6-luna"
URL = "https://api.openai.com/v1/decisions"
USD_PER_TOKEN = 0.10 / 1e6      # input only; the model bills no output (list price, 30 December 2026)
DAYS = 7
SUNSET = datetime(2027, 1, 10, tzinfo=timezone.utc)
DROPPED, KEPT = 250, 150        # new reports to judge in one run
DAILY_USD = 0.25
SURE = 0.8                      # flag a dropped report at or above this, and a kept one at or below 1 - SURE
FLAGS, SAMPLES = 150, 450       # rows stored for a person to read
WORKERS = 6
STOP_AFTER = 8                  # failed calls in one run

AREA = ("the Gulf states, Iran, Iraq, Yemen, Israel, Gaza, the West Bank, Lebanon, Syria, Turkey, Egypt, Sudan, Libya, the Maghreb, "
        "the Horn of Africa, or the Hormuz, Bab el-Mandeb and Suez shipping routes")
KINDS = {
    "conflict": "Attacks, military action, weapons, militias or internal security.",
    "politics": "Government, elections, courts, protest or relations between states.",
    "negotiations": "Talks, ceasefires, mediation or agreements between opposing sides.",
    "sanctions": "Sanctions, designations, export controls or their enforcement.",
    "energy": "Oil, gas, power, refineries or energy policy.",
    "shipping": "Ports, vessels, sea lanes, freight or maritime security.",
    "markets": "Economy, companies, finance, trade or investment.",
    "humanitarian": "Civilian harm, aid, displacement, disease or natural disaster.",
    "other": "Anything else, such as lifestyle, sport, culture or local services.",
}
LEVELS = (
    ("None", "No effect on stability or trade."),
    ("Minor", "A routine statement, meeting or small local event."),
    ("Moderate", "A notable policy, economic or security development."),
    ("Serious", "Deadly violence, major disruption or a significant escalation."),
    ("Critical", "War between states, a closed sea lane or mass casualties."),
)
QUESTIONS = [
    {"type": "predicate", "name": "relevant", "instructions":
        f"Would an analyst who monitors conflict, political stability and economic risk in {AREA} need to see this news report? "
        "Yes: it reports a development, decision or credible analysis on security, politics, diplomacy, sanctions, energy, shipping, trade, "
        "the economy or humanitarian conditions that matters to that region. "
        "No: lifestyle, sport, entertainment, tourism, promotion, consumer advice, weather, an ordinary crime or accident, "
        "a purely local service story, or news with no bearing on that region."},
    {"type": "choice", "name": "kind", "instructions": "What is this news report mainly about?",
     "choices": [{"value": value, "description": text} for value, text in KINDS.items()]},
    {"type": "score", "name": "serious", "instructions": f"How serious is the reported development for stability or trade in {AREA}?",
     "levels": [{"label": label, "description": text} for label, text in LEVELS]},
]
PASS = 0.9                      # share of the wanted labelled headlines the model must keep before the trial goes on


def text_of(row):
    return "\n".join(filter(None, (f"Headline: {row['title'][:300]}", f"Outlet: {row['source']}",
                                   row.get("summary") and f"Summary: {row['summary'][:400]}")))


def key_of(row):
    return wire.title_key(row["title"]) or hashlib.sha1(row["title"].encode()).hexdigest()[:16]


def gather(now, health, holds):
    """Every report the collector's relevance rules judge in one pass, with their verdict. The rules run unchanged."""
    health = copy.deepcopy(health)
    for row in health.values():
        row.pop("validator", None)   # otherwise an unchanged feed answers 304 and shows nothing
    judge, seen, withheld = wire.relevance_decision, {}, set()

    def note(title, source="", url="", summary="", label=""):
        keep, reason = judge(title, source, url, summary, label)
        row = {"title": title, "source": source, "url": url, "summary": summary, "keep": keep,
               "reason": "score" if reason.startswith("score=") else reason}
        key = key_of(row)
        if not wire.news_url_allowed(row, holds):
            withheld.add(key)   # and any copy of it under another address
        elif reason != "generic":
            if key not in seen or keep and not seen[key]["keep"]:   # one outlet's copy on the wire is enough
                seen[key] = row
        return keep, reason

    with patch.object(wire, "relevance_decision", note):
        _, reached, tried = wire.collect(now, health)
    return {k: r for k, r in seen.items() if k not in withheld}, reached, tried


def ask(row, key, send=post_json):
    """One report, three questions. Returns the answers (empty for a refusal, None when malformed) and the billed tokens."""
    data = send(URL, {"model": MODEL, "input": text_of(row), "questions": QUESTIONS}, {"Authorization": f"Bearer {key}"}, timeout=30)
    tokens = data["usage"]["input_tokens"]
    if type(tokens) is not int or tokens <= 0:
        raise ValueError("no usage")
    try:
        answers = {a["name"]: a for a in data["answers"]}
        if any(a["type"] == "refusal" for a in answers.values()):
            return {}, tokens
        relevant, kind, serious = answers["relevant"]["probability"], answers["kind"]["choice"], answers["serious"]["score"]
        valid = (all(type(x) in (int, float) and math.isfinite(x) for x in (relevant, serious))
                 and 0 <= relevant <= 1 and 0 <= serious <= 4 and kind in KINDS)
    except (KeyError, TypeError):
        valid = False
    if not valid:
        return None, tokens
    return {"p": round(relevant, 3), "kind": kind, "serious": round(serious, 1)}, tokens


def judge_all(rows, key, send=post_json, budget=DAILY_USD, deadline=math.inf):
    """Ask in small groups, so that a refused account or a spent budget stops the run early."""
    done, refused, failed, tokens, why = {}, [], 0, 0, "ok"
    todo = list(rows.items())

    def one(item):
        try:
            answer, used = ask(item[1], key, send)
            return item[0], answer, used, "" if answer else "refused" if answer == {} else "unexpected answer"
        except DraftError as error:
            return item[0], None, 0, str(error)
        except (KeyError, TypeError, ValueError):
            return item[0], None, 0, "unexpected answer"

    with ThreadPoolExecutor(WORKERS) as pool:
        for at in range(0, len(todo), WORKERS):
            for name, answer, used, error in pool.map(one, todo[at:at + WORKERS]):
                tokens += used
                if answer:
                    done[name] = answer
                elif error == "refused" or error.startswith("HTTP 400") and "moderation" in error:
                    refused.append(name)     # this text will be refused again: do not resend it
                else:
                    failed += 1
                    why = error.split(":")[0][:40]   # never the provider's message: the file is public
            if failed >= STOP_AFTER or failed and not done:
                return done, refused, tokens, f"stopped after {failed} failed calls ({why})"
            if tokens * USD_PER_TOKEN >= budget:
                return done, refused, tokens, "stopped at the daily budget"
            if time.monotonic() >= deadline:
                return done, refused, tokens, "stopped at the time limit"
    return done, refused, tokens, f"{failed} failed calls ({why})" if failed else "ok"


def on_wire(title, kept):
    """The kept headline that seems to tell this story, or "". By shared words, so a person has to confirm it."""
    words = wire.title_tokens(title) - wire.GENERIC_TOKENS
    best = max(kept, key=lambda other: len(words & kept[other]), default="")
    shared = len(words & kept[best]) if best else 0
    return best if shared >= 3 and shared >= 0.5 * min(len(words), len(kept[best])) else ""


def labelled(key, send=post_json, deadline=math.inf):
    """The model against the headlines an editor has labelled. The rules were tuned on these, so their own score means nothing here."""
    cases = json.loads(LABELLED.read_text(encoding="utf-8"))
    done, refused, tokens, outcome = judge_all({str(i): c for i, c in enumerate(cases)}, key, send, deadline=deadline)
    # A refused headline would not have reached the reader, so it counts as dropped.
    rows = [(cases[int(i)]["expect"] == "keep", p) for i, p in [*((i, a["p"]) for i, a in done.items()), *((i, 0) for i in refused)]]
    table = {str(cut): {"wantedKept": sum(w and p >= cut for w, p in rows), "unwantedKept": sum(not w and p >= cut for w, p in rows)}
             for cut in (0.2, 0.5, 0.8)}
    wanted, unwanted, half = sum(w for w, _ in rows), sum(not w for w, _ in rows), table["0.5"]
    return {"wanted": wanted, "unwanted": unwanted, "refused": len(refused), "atCut": table, "outcome": outcome,
            "passed": len(rows) == len(cases) and half["wantedKept"] >= PASS * wanted and half["unwantedKept"] <= 0.5 * unwanted}, tokens


def record(folder, now, calls, tokens):
    path = folder / "filter_shadow.json"
    store = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"version": 1, "days": {}}
    row = store["days"].setdefault(now.strftime("%Y-%m-%d"), {}).setdefault(
        f"trial|openai/{MODEL}|openai", {"calls": 0, "usdCalls": 0, "in": 0, "out": 0, "usd": 0})
    row["calls"] += calls
    row["usdCalls"] += calls
    row["in"] += tokens
    row["usd"] = round(row["usd"] + tokens * USD_PER_TOKEN, 6)
    write_json(path, store, indent=1)


def allowance(folder, now):
    """Dollars this run may use: its own daily limit, and never the last quarter of the site's shared one."""
    try:
        shared = float(os.environ.get("AI_DAILY_USD", "").strip() or ai_usage.DAILY_USD)
    except ValueError:
        shared = ai_usage.DAILY_USD
    day = now.strftime("%Y-%m-%d")
    own = DAILY_USD - ai_usage.spent(folder, day, {"filter_shadow"})
    # As in ai_usage, 0 turns the shared limit off.
    return min(own, shared * ai_usage.ROUTINE_SHARE - ai_usage.spent(folder, day)) if shared > 0 else own


def choose(seen, judged):
    """New reports only. A hash orders them, so that no outlet or feed is favoured and a rerun picks the same ones."""
    fresh = sorted((k for k in seen if k not in judged), key=lambda k: hashlib.sha1(k.encode()).hexdigest())
    picked = [k for k in fresh if not seen[k]["keep"]][:DROPPED] + [k for k in fresh if seen[k]["keep"]][:KEPT]
    return {k: seen[k] for k in sorted(picked, key=lambda k: hashlib.sha1(k.encode()).hexdigest())}


def run(data, now, key, holds, send=post_json, collect=gather):
    path, folder = data / "filter-shadow.json", data / "ai-usage"
    deadline = time.monotonic() + float(os.environ.get("AI_BUDGET_SECONDS", "").strip() or 600)   # below the job's limit, so results are saved
    state = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "version": 1, "started": "", "judged": {}, "totals": {}, "flags": [], "samples": [], "runs": []}
    # First, whatever happens next: a story withheld since the last run must leave this public file too.
    clean = {part: [row for row in state[part] if wire.news_url_allowed(row, holds)
                    and wire.news_url_allowed({"title": row.get("wire", ""), "url": row["url"]}, holds)]
             for part in ("flags", "samples")}
    if any(clean[part] != state[part] for part in clean):
        state.update(clean)
        write_json(path, state, indent=1)
    if now >= SUNSET or state["started"] and now >= datetime.fromisoformat(state["started"]) + timedelta(days=DAYS):
        return {"outcome": "the trial has ended"}
    if not key:
        return {"outcome": "OPENAI_API_KEY is not set"}
    if state.get("labelled", {}).get("outcome") == "ok" and not state["labelled"]["passed"]:
        return {"outcome": "the model did poorly on the labelled headlines, so the trial is on hold"}
    left = allowance(folder, now)
    if left <= 0:
        return {"outcome": "no budget left today"}
    calls = tokens = 0
    if state.get("labelled", {}).get("outcome") != "ok":
        state["labelled"], tokens = labelled(key, send, deadline)
        calls = state["labelled"]["wanted"] + state["labelled"]["unwanted"]
        left -= tokens * USD_PER_TOKEN
        if tokens:   # before anything else can fail
            record(folder, now, calls, tokens)
        if state["labelled"]["passed"] and not state["started"]:   # the week starts when live reports do
            state["started"] = now.isoformat(timespec="seconds")
        write_json(path, state, indent=1)
    first = tokens
    outcome, new, seen, reached, tried = state.get("labelled", {}).get("outcome", "ok"), {}, {}, 0, 0
    if outcome == "ok" and not state["labelled"]["passed"]:
        outcome = "the model did poorly on the labelled headlines, so the trial is on hold"
    elif outcome == "ok":   # an incomplete check is repeated on the next run, before any live report
        health = json.loads((data / "feed.json").read_text(encoding="utf-8")).get("health") or {}
        seen, reached, tried = collect(now, health, holds)
        rows = choose(seen, state["judged"])
        new, refused, spent, outcome = judge_all(rows, key, send, max(left, 0), deadline)
        calls, tokens = calls + len(new), tokens + spent
        kept = {r["title"]: wire.title_tokens(r["title"]) - wire.GENERIC_TOKENS for r in seen.values() if r["keep"]}
        for name in refused:
            state["judged"][name] = now.strftime("%Y-%m-%d")
        for name, answer in new.items():
            row = rows[name]
            state["judged"][name] = now.strftime("%Y-%m-%d")
            missed = not row["keep"] and answer["p"] >= SURE
            covered = on_wire(row["title"], kept) if missed else ""
            noise = row["keep"] and answer["p"] <= 1 - SURE
            total = state["totals"].setdefault("kept" if row["keep"] else row["reason"], {"judged": 0, "flagged": 0, "covered": 0})
            total["judged"] += 1
            total["flagged"] += missed or noise
            total["covered"] += bool(covered)
            entry = {"title": row["title"], "source": row["source"], "url": row["url"], "rule": "kept" if row["keep"] else row["reason"],
                     "seen": now.strftime("%Y-%m-%d"), **answer, **({"wire": covered} if covered else {})}
            if missed or noise:
                state["flags"].append(entry)
            if int(hashlib.sha1(("sample" + name).encode()).hexdigest(), 16) % 40 == 0:   # an unbiased sample, to measure what both miss
                state["samples"].append(entry)
    # Keep the most telling rows: serious stories the rules dropped, then the surest noise.
    dropped = sorted((r for r in state["flags"] if r["rule"] != "kept"), key=lambda r: (-r["serious"], -r["p"]))
    lost = [r for r in dropped if "wire" not in r][:FLAGS] + [r for r in dropped if "wire" in r][:FLAGS // 3]
    noisy = sorted((r for r in state["flags"] if r["rule"] == "kept"), key=lambda r: r["p"])[:FLAGS]
    state.update(flags=lost + noisy, samples=state["samples"][-SAMPLES:])
    old = (now - timedelta(days=DAYS + 5)).strftime("%Y-%m-%d")
    state["judged"] = {k: day for k, day in state["judged"].items() if day >= old}
    result = {"at": now.isoformat(timespec="seconds"), "outcome": outcome, "feeds": f"{reached}/{tried}",
              "dropped": sum(not r["keep"] for r in seen.values()), "kept": sum(r["keep"] for r in seen.values()),
              "judged": len(new), "usd": round(tokens * USD_PER_TOKEN, 5)}
    state["runs"].append(result)
    if tokens > first:
        record(folder, now, len(new), tokens - first)
    write_json(path, state, indent=1)
    return {**result, "labelled": state.get("labelled"), "totals": state["totals"], "lost": [r for r in lost if "wire" not in r][:15], "noisy": noisy[:10]}


def cell(value):
    """Publisher text for a Markdown table in the run summary."""
    return "".join(f"&#{ord(c)};" if c in "|<>[]()`*_\\&!@#" else c for c in " ".join(str(value).split()))[:400]


def report(result):
    lines = ["### Filter trial: OpenAI Decisions against the relevance rules", "",
             f"{result['judged']} new reports judged. About ${result['usd']}. Feeds read: {result['feeds']}. Outcome: {result['outcome']}.", ""]
    if result.get("labelled"):
        half = result["labelled"]["atCut"]["0.5"]
        lines += [f"Labelled headlines: keeps {half['wantedKept']} of {result['labelled']['wanted']} wanted and "
                  f"{half['unwantedKept']} of {result['labelled']['unwanted']} unwanted ones.", ""]
    lines += ["| Rule verdict | Judged | Model disagrees | Of those, story already on the wire |", "|---|---|---|---|"]
    lines += [f"| {cell(name)} | {t['judged']} | {t['flagged']} | {t['covered']} |" for name, t in sorted(result["totals"].items())]
    for title, rows in (("Dropped, but the model would keep", result["lost"]), ("Kept, but the model would drop", result["noisy"])):
        lines += ["", f"**{title}** (a flag to read, not a proven error)", "", "| Headline | Outlet | Rule | Relevance | Seriousness 0 to 4 |", "|---|---|---|---|---|"]
        lines += [f"| {cell(r['title'])} | {cell(r['source'])} | {cell(r['rule'])} | {r['p']} | {r['serious']} |" for r in rows]
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", action="store_true", help="read the feeds and count what would be judged; calls no model, writes nothing")
    args = parser.parse_args()
    now, holds = datetime.now(timezone.utc), wire.held_news_urls()
    if args.plan:
        health = json.loads((DATA / "feed.json").read_text(encoding="utf-8")).get("health") or {}
        seen, reached, tried = gather(now, health, holds)
        print(json.dumps({"feeds": f"{reached}/{tried}", "verdicts": Counter("kept" if r["keep"] else r["reason"] for r in seen.values()),
                          "wouldJudge": len(choose(seen, {}))}))
        return
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    result = run(DATA, now, key, holds)
    print(json.dumps({k: v for k, v in result.items() if k not in ("lost", "noisy")}))
    if "judged" in result and os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            out.write(report(result))
    if result["outcome"] != "ok":
        print(f"::warning::Filter trial: {result['outcome']}", file=sys.stderr)


if __name__ == "__main__":
    main()
