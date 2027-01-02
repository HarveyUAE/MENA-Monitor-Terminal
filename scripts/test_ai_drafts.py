import json
import re
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pytest

import ai_drafts
from ai_drafts import (DraftError, assessment_prompt, extract_json, implication_context, update_assessments,
                       update_brief, valid_assessment, valid_brief, valid_implications)

NOW = datetime(2026, 11, 28, 12, tzinfo=timezone.utc)


def event(eid="e1", version="v1"):
    return {"id": eid, "scope": "redsea", "status": "official", "evidenceVersion": version,
            "leadId": "r1", "title": "UKMTO 225-26 · Hijack · Gulf of Aden",
            "latestReportAt": "2026-11-28T08:00:00Z",
            "reports": [{"id": "r1", "publisher": "UKMTO", "kind": "official", "url": "https://www.ukmto.org/#1",
                         "publishedAt": "2026-11-28T08:00:00Z", "title": "Hijack", "excerpt": "Boarded."}]}


class FakeModels:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0

    def complete(self, prompt, max_tokens, task):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply, "deepseek/deepseek-v4.1-flash"


GOOD = json.dumps({"what": {"text": "UKMTO reported a hijacking.", "refs": ["r1"]},
                   "why": {"text": "It could change routing.", "refs": ["r1"]},
                   "watch": {"text": "Next UKMTO notice.", "refs": []}})


def test_extract_json_handles_fences_and_reasoning():
    assert extract_json('<think>{"x":0}</think>```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Here you go: {"a": {"b": 2}} done') == {"a": {"b": 2}}


def test_assessment_rejects_unknown_or_missing_citations():
    assert valid_assessment(json.loads(GOOD), event())["what"]["refs"] == ["r1"]
    bad = json.loads(GOOD)
    bad["what"]["refs"] = ["made-up"]
    assert valid_assessment(bad, event()) is None
    long = json.loads(GOOD)
    long["why"]["text"] = "x" * 500
    assert valid_assessment(long, event()) is None


def test_only_new_or_changed_events_are_drafted_and_stale_ones_pruned():
    situation = {"events": [event("e1", "v2"), event("e2", "v1")]}
    store = {"version": 1, "entries": {
        "e1": {"evidenceVersion": "v1"},            # evidence changed: redraft
        "e2": {"evidenceVersion": "v1", "keep": 1},  # still matches: keep untouched
        "gone": {"evidenceVersion": "v1"},          # event left the window: drop
    }}
    models = FakeModels([GOOD])
    result, written, pending, failures = update_assessments(situation, store, models, NOW, 8)
    assert (written, pending, failures, models.calls) == (1, 1, [], 1)
    assert set(result["entries"]) == {"e1", "e2"}
    assert result["entries"]["e1"]["evidenceVersion"] == "v2"
    assert result["entries"]["e1"]["model"] == "deepseek/deepseek-v4.1-flash"
    assert result["entries"]["e2"] == {"evidenceVersion": "v1", "keep": 1}


def test_failed_drafts_leave_no_entry():
    models = FakeModels([DraftError("HTTP 429"), "not json"])
    result, written, _, failures = update_assessments(
        {"events": [event("a"), event("b")]}, {}, models, NOW, 8)
    assert written == 0 and len(failures) == 2 and result["entries"] == {}


def test_superseded_drafts_are_removed_when_refresh_fails_or_is_deferred():
    events = [event("a", "v2"), event("b", "v2")]
    store = {"version": 1, "entries": {key: {"evidenceVersion": "v1"} for key in ("a", "b")}}
    result, written, pending, failures = update_assessments(
        {"events": events}, store, FakeModels([DraftError("HTTP 429")]), NOW, 1)
    assert (written, pending, len(failures)) == (0, 2, 1)
    assert result["entries"] == {}


def test_brief_maps_refs_renumbers_sources_and_drops_unsupported_points():
    sources = [{"title": f"T{i}", "url": f"https://x/{i}", "publisher": "P"} for i in range(1, 6)]
    raw = {"title": "Hormuz", "bottomLine": "Shipping risk rose; stalemate stays most likely (48%).",
           "keyJudgments": [{"t": "A convoy is likely.", "conf": "moderate"},
                            {"t": "War is 70% likely.", "conf": "high"},      # invented probability
                            {"t": "Bad confidence.", "conf": "certain"}],
           "sections": [{"h": "What changed", "points": [{"t": "A", "s": [3, 1]}, {"t": "B", "s": [3]},
                                                         {"t": "No source", "s": []}]},
                        {"h": "Markets", "points": [{"t": "C", "s": [99]}, {"t": "D", "s": ["5"]}]}],
           "watch": ["OPEC+"], "implications": {"investors": ["Stress Gulf energy"], "policy": []}}
    brief = valid_brief(raw, sources, allowed_probs=[48, 32])
    assert [p["t"] for s in brief["sections"] for p in s["points"]] == ["A", "B", "D"]
    assert [x["url"] for x in brief["sources"]] == ["https://x/3", "https://x/1", "https://x/5"]
    assert brief["sections"][0]["points"][0]["s"] == [0, 1] and brief["sections"][1]["points"][0]["s"] == [2]
    assert [k["t"] for k in brief["keyJudgments"]] == ["A convoy is likely."]


def test_brief_keeps_only_cited_and_grounded_gulf_points():
    sources = [{"title": f"{i}0 tankers wait", "url": f"https://x/{i}", "publisher": "P", "note": ""}
               for i in range(1, 4)]
    raw = {"bottomLine": "Risk rose.", "sections": [{"h": "H", "points": [{"t": t, "s": [1]} for t in "ABC"]}],
           "gulf": [{"channel": "shipping", "t": "The 20 tankers could raise costs.", "s": [2]},
                    {"channel": "energy", "t": "Output could fall by 55.", "s": [2]},
                    {"channel": "energy", "t": "No source.", "s": []},
                    {"channel": "weather", "t": "Wrong channel.", "s": [1]}]}
    brief = valid_brief(raw, sources)
    assert brief["gulf"] == [{"channel": "shipping", "t": "The 20 tankers could raise costs.", "s": [1]}]
    assert [x["url"] for x in brief["sources"]] == ["https://x/1", "https://x/2"]


def test_brief_with_invented_probability_in_bottom_line_is_rejected():
    sources = [{"title": "T", "url": "https://x/1", "publisher": "P"}]
    raw = {"bottomLine": "War is 90% likely.", "sections": [{"h": "H", "points": [{"t": t, "s": [1]} for t in "ABC"]}]}
    assert valid_brief(raw, sources, allowed_probs=[48]) is None


def test_brief_is_not_redrafted_while_fresh(tmp_path):
    path = tmp_path / "ai-brief.json"
    path.write_text(json.dumps({"version": 2, "generatedAt": "2026-11-28T09:00:00Z"}))
    models = FakeModels([])
    _, status = update_brief(path, {}, {}, models, NOW, every_hours=6)
    assert status == "fresh" and models.calls == 0


def test_yesterdays_brief_gives_way_at_eight_however_late_it_was_rewritten(tmp_path):
    path = tmp_path / "ai-brief.json"
    path.write_text(json.dumps({"version": 2, "groundingVersion": 1, "generatedAt": "2026-11-27T18:09:00Z", "brief": {"date": "2026-11-27"}}))
    status = lambda at: update_brief(path, {}, {}, FakeModels([]), at, every_hours=27)[1]
    assert status(datetime(2026, 11, 28, 3, 41, tzinfo=timezone.utc)) == "fresh"            # 07:41 in Dubai
    assert status(datetime(2026, 11, 28, 4, 41, tzinfo=timezone.utc)) == "too few sources"  # it tried


def answering(monkeypatch, refuse=lambda model: None):
    """A fake network: `refuse(model)` gives the error for a model, or None when it answers. Returns the payloads sent."""
    sent = []

    def fake_post(url, payload, headers, timeout=90):
        sent.append(payload)
        if error := refuse(payload["model"]):
            raise DraftError(error)
        return {"model": payload["model"], "choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "sleep", lambda s: None)
    return sent


BOTH = {"AI_FLEX": "off", "GEMINI_API_KEY": "g", "OPENROUTER_API_KEY": "o"}


def test_routine_work_goes_to_a_cheap_model_and_judgments_to_a_strong_one(monkeypatch):
    sent = answering(monkeypatch)
    models = ai_drafts.Models(BOTH)
    answered = {task: models.complete("a", 100, task)[1] for task in ai_drafts.TASKS}
    assert answered == {"note": "openai/gpt-6-luna", "check": "openai/gpt-6-luna", "digest": "openai/gpt-6-luna",
                        "analysis": "google/gemini-helium", "judgment": "google/gemini-helium", "second": "google/gemini-helium"}
    assert [p["reasoning"]["effort"] for p in sent[:3]] == ["low", "medium", "medium"]
    assert all(p["max_tokens"] > 5000 and "temperature" not in p and "models" not in p for p in sent[:3])   # room to think


def test_each_tier_falls_back_across_companies(monkeypatch):
    sent = answering(monkeypatch, lambda model: "HTTP 400: not a valid model ID")
    for task, order in (("note", ["openai/gpt-6-luna", "anthropic/claude-haiku-5.5", "gemini-3.5-flash-lite", "gemini-flash-latest"]),
                        ("judgment", ["gemini-helium", "gemini-flash-latest", "anthropic/claude-sonnet-5.6", "openai/gpt-6.1-sol", "gemini-3.5-flash-lite"])):
        sent.clear()
        with pytest.raises(ai_drafts.NoReply):
            ai_drafts.Models(BOTH).complete("a", 100, task)
        assert [p["model"] for p in sent] == order
    # With no backup key the light Gemini model is still better than nothing for a judgment.
    sent.clear()
    with pytest.raises(ai_drafts.NoReply):
        ai_drafts.Models({"AI_FLEX": "off", "GEMINI_API_KEY": "g"}).complete("a", 100, "judgment")
    assert [p["model"] for p in sent] == list(ai_drafts.DEFAULT_GEMINI_MODELS)


def test_a_check_is_made_by_another_company_than_the_writer(monkeypatch):
    sent = answering(monkeypatch)
    models = ai_drafts.Models(BOTH)
    assert models.complete("a", 10, "check", unlike="openai/gpt-6-luna-20260922")[1] == "anthropic/claude-haiku-5.5"
    assert models.complete("a", 10, "check", unlike="anthropic/claude-haiku-5.5")[1] == "openai/gpt-6-luna"
    alone = ai_drafts.Models({"AI_FLEX": "off", "GEMINI_API_KEY": "g"})   # with one key, at least another model
    assert alone.complete("a", 10, "check", unlike="google/gemini-3.5-flash-lite")[1] == "google/gemini-flash-latest"


@pytest.mark.parametrize("refusal", ["{'message': 'Insufficient credits', 'code': 402}", "HTTP 403: Key limit exceeded"])
def test_other_forms_of_an_openrouter_refusal(monkeypatch, refusal):
    sent = answering(monkeypatch, lambda model: refusal if "/" in model else None)
    models = ai_drafts.Models(BOTH)
    models.complete("a", 10, "note")
    assert models.no_openrouter and [p["model"] for p in sent] == ["openai/gpt-6-luna", "gemini-3.5-flash-lite"]


def test_a_slow_first_provider_leaves_time_for_the_second(monkeypatch):
    clock, asked = [1000.0], []

    def fake_post(url, payload, headers, timeout=90):
        asked.append(payload["model"])
        if "/" in payload["model"]:
            clock[0] += timeout
            raise DraftError("TimeoutError: slow")
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "monotonic", lambda: clock[0])
    assert ai_drafts.Models({**BOTH, "AI_BUDGET_SECONDS": "190"}).complete("a", 10, "note")[1] == "google/gemini-3.5-flash-lite"
    assert asked == ["openai/gpt-6-luna", "gemini-3.5-flash-lite"]


def test_a_refused_openrouter_account_is_asked_once_and_reported(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    sent = answering(monkeypatch, lambda model: "HTTP 402: insufficient credits" if "/" in model else None)
    models = ai_drafts.Models(BOTH)
    assert models.complete("a", 10, "note")[1] == models.complete("a", 10, "note")[1] == "google/gemini-3.5-flash-lite"
    assert [p["model"] for p in sent] == ["openai/gpt-6-luna", "gemini-3.5-flash-lite", "gemini-3.5-flash-lite"]
    (path,) = tmp_path.glob("*.json")
    assert "openrouterRefusedSince" in json.loads(path.read_text())
    monkeypatch.setattr(ai_drafts, "post_json", lambda url, payload, *a, **k: {"model": "x", "choices": [{"message": {"content": "ok"}}]})
    ai_drafts.Models(BOTH).complete("a", 10, "note")
    assert "openrouterRefusedSince" not in json.loads(path.read_text())


DIRECT = {"AI_FLEX": "off", "GEMINI_API_KEY": "g", "OPENAI_API_KEY": "k"}


def test_openai_uses_a_model_for_each_kind_of_work_and_gemini_backs_it_up(monkeypatch):
    sent = answering(monkeypatch)
    models = ai_drafts.Models({**DIRECT, "AI_FLEX": ""})
    answered = {task: models.complete("a", 100, task)[1] for task in ai_drafts.TASKS}
    assert answered == {"note": "openai/gpt-6-luna", "check": "openai/gpt-6-luna", "digest": "openai/gpt-6-luna",
                        "analysis": "openai/gpt-6.1-terra", "judgment": "openai/gpt-6.2-sol", "second": "openai/gpt-6.2-sol"}
    assert [p["reasoning_effort"] for p in sent] == ["low", "medium", "medium", "high", "high", "high"]
    assert [p.get("service_tier") for p in sent] == [None, None, None, "flex", None, None]
    assert sent[0]["max_completion_tokens"] == 6100 and not any({"max_tokens", "temperature", "reasoning"} & set(p) for p in sent)
    sent = answering(monkeypatch, lambda model: "HTTP 503: down" if model.startswith("gpt") else None)
    assert ai_drafts.Models(DIRECT).complete("a", 100, "judgment")[1] == "google/gemini-helium"
    assert [p["model"] for p in sent] == ["gpt-6.2-sol", "gpt-6.1-terra", "gemini-helium"]


def test_openai_flex_falls_back_to_the_standard_rate_and_costs_half(monkeypatch, tmp_path):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    tiers = []

    def fake_post(url, payload, headers, timeout=90):
        assert url == ai_drafts.OPENAI_URL and headers["Authorization"] == "Bearer k"
        tiers.append(payload.get("service_tier"))
        if len(tiers) == 2:
            raise DraftError("HTTP 429: Resource unavailable")
        return {"model": "gpt-6.1-terra-20261026", "choices": [{"message": {"content": "ok"}}],
                "usage": {"prompt_tokens": 1_000_000, "total_tokens": 2_000_000}}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    models = ai_drafts.Models({**DIRECT, "AI_FLEX": ""})
    for _ in range(3):
        assert models.complete("a", 10, "analysis")[1] == "openai/gpt-6.1-terra-20261026"
    assert tiers == ["flex", "flex", None, None] and not models.demoted
    (path,) = tmp_path.glob("*.json")
    store = json.loads(path.read_text())
    assert "openaiLastReply" in store
    costs = {name.split("|")[2]: ai_drafts.ai_usage.cost(*name.split("|")[1:], row) for rows in store["days"].values() for name, row in rows.items()}
    assert costs == {"openai-flex": 3.0, "openai": 12.0}   # one reply at half price, two at the full one


def slow_openai(monkeypatch):
    clock, asked = [1000.0], []

    def fake_post(url, payload, headers, timeout=90):
        asked.append(payload["model"])
        if "gemini" not in payload["model"]:
            clock[0] += timeout
            raise DraftError("TimeoutError: slow")
        clock[0] += 5
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "monotonic", lambda: clock[0])
    return asked


def test_a_slow_openai_leaves_time_for_gemini(monkeypatch):
    asked = slow_openai(monkeypatch)
    models = ai_drafts.Models({**DIRECT, "OPENROUTER_API_KEY": "o", "AI_BUDGET_SECONDS": "190"})
    assert models.complete("a", 10, "note")[1] == "google/gemini-3.5-flash-lite"
    assert asked == ["gpt-6-luna", "gemini-3.5-flash-lite"]


def test_slow_flex_leaves_gemini_a_whole_call(monkeypatch):
    asked = slow_openai(monkeypatch)
    models = ai_drafts.Models({**DIRECT, "AI_FLEX": "", "AI_BUDGET_SECONDS": "480"})
    assert models.complete("a", 10, "analysis")[1] == "google/gemini-helium"
    assert asked == ["gpt-6.1-terra", "gemini-helium"]
    assert models.complete("a", 10, "analysis")[1] == "google/gemini-helium" and len(asked) == 3   # OpenAI is now last


def test_openrouter_still_has_its_turn_after_a_slow_openai_and_a_refusing_gemini(monkeypatch):
    clock, asked = [1000.0], []

    def fake_post(url, payload, headers, timeout=90):
        asked.append(payload["model"])
        if url == ai_drafts.OPENAI_URL:
            clock[0] += timeout
            raise DraftError("TimeoutError: slow")
        if url == ai_drafts.GEMINI_URL:
            raise DraftError("HTTP 402: Your prepayment credits are depleted")
        return {"model": payload["model"], "choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "monotonic", lambda: clock[0])
    models = ai_drafts.Models({**DIRECT, "OPENROUTER_API_KEY": "o", "AI_BUDGET_SECONDS": "700"})
    assert models.complete("a", 10, "judgment")[1] == "anthropic/claude-sonnet-5.6"
    assert asked == ["gpt-6.2-sol", "gemini-helium", "anthropic/claude-sonnet-5.6"]


def test_the_model_that_rates_a_place_does_not_read_it_again(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "k")
    models = ai_drafts.Models()
    assert set(models._openai_models("second")) and not set(models._openai_models("second")) & set(models._openai_models("analysis"))


def test_a_second_reading_goes_to_another_company_than_the_writer(monkeypatch):
    sent = answering(monkeypatch)
    models = ai_drafts.Models(DIRECT)
    models.complete("a", 10, "analysis")
    import facts
    facts.verify(models, [("k", "text", [1])], [{"title": "t", "publisher": "p"}], {})
    assert [p["model"] for p in sent] == ["gpt-6.1-terra", "gemini-3.5-flash-lite"]


def test_a_failing_openai_goes_last_for_the_rest_of_the_run(monkeypatch):
    asked = slow_openai(monkeypatch)
    models = ai_drafts.Models({**DIRECT, "AI_BUDGET_SECONDS": "960"})
    assert {models.complete("a", 10, "note")[1] for _ in range(10)} == {"google/gemini-3.5-flash-lite"}
    assert asked.count("gpt-6-luna") == 1


def test_openai_does_not_check_its_own_work_while_gemini_answers(monkeypatch):
    answering(monkeypatch)
    models = ai_drafts.Models(DIRECT)
    assert models.complete("a", 10, "check", unlike="openai/gpt-6-luna-20260922")[1] == "google/gemini-3.5-flash-lite"
    assert models.complete("a", 10, "check", unlike="google/gemini-helium")[1] == "openai/gpt-6-luna"


@pytest.mark.parametrize("refusal,closed", [("HTTP 429: You exceeded your current quota, please check your plan", True),
                                            ("HTTP 401: Incorrect API key provided", True), ("HTTP 429: Rate limit reached", False)])
def test_an_openai_account_without_credit_is_told_from_a_busy_one(monkeypatch, tmp_path, refusal, closed):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    answering(monkeypatch, lambda model: refusal if model == "gpt-6-luna" else None)
    models = ai_drafts.Models(DIRECT)
    assert models.complete("a", 10, "note")[1] == "google/gemini-3.5-flash-lite"
    assert bool(models.no_openai) is closed
    assert any("openaiRefusedSince" in p.read_text() for p in tmp_path.glob("*.json")) is closed


def test_gemini_only_uses_the_first_model_that_answers(monkeypatch):
    def fake_post(url, payload, headers, timeout=90):
        if payload["model"] == "gemini-helium":
            raise DraftError("HTTP 404")
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    models = ai_drafts.Models({"GEMINI_API_KEY": "g"})
    assert models.complete("a", 10, "analysis") == ("ok", "google/gemini-flash-latest")
    assert models.demoted == {"gemini-helium"}
    models.calls = 0
    models.complete("a", 10, "analysis")
    assert models.calls == 1   # a refused model is not asked again while another answers


def test_effort_time_and_room_to_think_follow_the_kind_of_work(monkeypatch):
    sent = []

    def fake_post(url, payload, headers, timeout=90):
        sent.append((payload, timeout))
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    models = ai_drafts.Models({"GEMINI_API_KEY": "g"})
    for task, model in (("note", "3.5-flash-lite"), ("check", "3.5-flash-lite"), ("digest", "3.5-flash-lite"), ("analysis", "helium"), ("judgment", "helium")):
        assert models.complete("a", 24000, task) == ("ok", f"google/gemini-{model}")
    assert [p["reasoning_effort"] for p, _ in sent] == ["low", "medium", "medium", "high", "xhigh"]
    assert [t for _, t in sent] == [90, 90, 150, 200, 300]
    assert [p["max_tokens"] for p, _ in sent] == [30000, 32000, 32768, 48000, 64000]
    assert not any("temperature" in p for p, _ in sent)
    models.timeout = 250   # a caller may allow longer than the task needs, never less
    models.complete("a", 10, "analysis")
    models.complete("a", 60000, "judgment")
    assert [t for _, t in sent[-2:]] == [250, 300] and sent[-1][0]["max_tokens"] == ai_drafts.MAX_OUTPUT


def test_a_fallback_without_the_deepest_level_is_asked_for_high(monkeypatch):
    sent = []

    def fake_post(url, payload, headers, timeout=90):
        sent.append((payload["model"], payload["reasoning_effort"]))
        if payload["model"] == "gemini-helium":
            raise DraftError("HTTP 503: overloaded")
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    ai_drafts.Models({"AI_FLEX": "off", "GEMINI_API_KEY": "g"}).complete("a", 10, "judgment")
    assert sent == [("gemini-helium", "xhigh"), ("gemini-flash-latest", "high")]


def test_one_dropped_reply_does_not_move_the_run_to_a_weaker_model(monkeypatch):
    slow, busy = "TimeoutError: slow", "HTTP 503: overloaded"
    replies = iter([slow, None, None, busy, None, slow, None, None])
    asked = []

    def fake_post(url, payload, headers, timeout=90):
        asked.append(payload["model"])
        error = next(replies)
        if error:
            raise DraftError(error)
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    models = ai_drafts.Models({"AI_FLEX": "off", "GEMINI_API_KEY": "g"})
    answered = [models.complete("a", 10, "analysis")[1] for _ in range(5)]
    helium, flash = "google/gemini-helium", "google/gemini-flash-latest"
    assert answered == [flash, helium, flash, flash, flash]   # last in line only after two failures in a row
    assert asked[-1] == "gemini-flash-latest" and asked.count("gemini-helium") == 4


def test_calls_stop_before_the_step_does(monkeypatch):
    clock, allowed = [1000.0], []

    def fake_post(url, payload, headers, timeout=90):
        allowed.append(timeout)
        clock[0] += timeout
        raise DraftError("TimeoutError: slow")

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "monotonic", lambda: clock[0])
    models = ai_drafts.Models({"GEMINI_API_KEY": "g", "GEMINI_ROUTINE_MODELS": "a,b,c", "AI_BUDGET_SECONDS": "190"})
    with pytest.raises(ai_drafts.NoReply, match="no time left"):
        models.complete("a", 10, "check")
    assert allowed == [90, 90] and models.time_left() == 10
    assert ai_drafts.Models({"GEMINI_API_KEY": "g"}).time_left() == float("inf")


def test_a_model_that_uses_up_a_whole_call_is_asked_last(monkeypatch):
    clock, asked = [1000.0], []

    def fake_post(url, payload, headers, timeout=90):
        asked.append(payload["model"])
        if payload["model"] == "gemini-helium":
            clock[0] += timeout
            raise DraftError("TimeoutError: slow")
        clock[0] += 60
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "monotonic", lambda: clock[0])
    models = ai_drafts.Models({"AI_FLEX": "off", "GEMINI_API_KEY": "g", "AI_BUDGET_SECONDS": "640"})
    for _ in range(4):   # the four batches of a country review fit in one run
        models.complete("a", 10, "analysis")
    assert asked == ["gemini-helium", *["gemini-flash-latest"] * 4]
    # A call cut short by the run's own limit says nothing about the model.
    models = ai_drafts.Models({"AI_FLEX": "off", "GEMINI_API_KEY": "g", "AI_BUDGET_SECONDS": "130"})
    with pytest.raises(ai_drafts.NoReply, match="no time left"):
        models.complete("a", 10, "analysis")
    assert not models.demoted


def test_a_request_ends_on_time_whatever_the_server_does(monkeypatch):
    def stall(request, timeout):
        time.sleep(3)
        raise TimeoutError("late")

    monkeypatch.setattr(ai_drafts, "open_url", stall)
    started = time.monotonic()
    with pytest.raises(DraftError, match="TimeoutError"):
        ai_drafts.post_json("https://example.com", {}, {}, timeout=0.2)
    assert time.monotonic() - started < 1

    class Broken(ai_drafts.urllib.error.HTTPError):
        def read(self, *_):
            raise TimeoutError("stalled")

    def refuse(request, timeout):
        raise Broken("https://example.com", 503, "busy", {}, None)

    monkeypatch.setattr(ai_drafts, "open_url", refuse)
    with pytest.raises(DraftError, match="HTTP 503"):
        ai_drafts.post_json("https://example.com", {}, {}, timeout=2)


def test_every_model_step_has_a_budget_below_its_limit():
    """GitHub stops a step at its limit and what it had not saved is lost, so its calls must end sooner."""
    folder, seen = Path(ai_drafts.ROOT) / ".github" / "workflows", 0
    for path in folder.glob("*.yml"):
        text = path.read_text()
        if "secrets.GEMINI_API_KEY" not in text or "run: python" not in text:
            continue
        job = int(re.search(r"^    timeout-minutes: (\d+)", text, re.M)[1]) * 60
        total = 0
        for step in re.split(r"^      - ", text, flags=re.M)[1:]:
            if "secrets.GEMINI_API_KEY" not in step:
                continue
            budget = int(re.search(r'AI_BUDGET_SECONDS: "(\d+)"', step)[1])
            limit = re.search(r"^        timeout-minutes: (\d+)", step, re.M)
            assert budget <= (int(limit[1]) * 60 if limit else job) - 45, (path.name, step[:60])
            seen, total = seen + 1, total + budget
        assert total <= job - 180, path.name
    assert seen == 9  # Includes the independent daily theatre readings and the campaign review.


def test_a_reply_cut_off_at_the_limit_is_not_used(monkeypatch):
    sent = []

    def fake_post(url, payload, headers, timeout=90):
        sent.append((payload["model"], payload["reasoning_effort"], payload["max_tokens"]))
        cut = payload["reasoning_effort"] == "xhigh" or len(sent) == 5
        return {"choices": [{"message": {"content": '{"a": 1'}, "finish_reason": "length" if cut else "stop"}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    models = ai_drafts.Models({"GEMINI_API_KEY": "g"})
    assert models.complete("a", 24000, "judgment")[1] == "google/gemini-helium"
    assert [s[:2] for s in sent] == [("gemini-helium", "xhigh"), ("gemini-helium", "high")]
    assert models.complete("a", 24000, "judgment")[1] == "google/gemini-helium"   # thinking too long is not a failing model
    assert models.complete("a", 24000, "analysis")[1] == "google/gemini-flash-latest"
    assert sent[-1][2] == ai_drafts.OTHER_MAX_OUTPUT


def test_no_keys_skips_quietly(monkeypatch, capsys):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["ai_drafts.py"])
    assert ai_drafts.main() == 0
    assert "skipping" in capsys.readouterr().out


def test_model_list_and_gemini_fallback_configuration():
    models = ai_drafts.Models({"AI_ROUTINE_MODELS": "a/b, c/d:free", "GEMINI_API_KEY": "k", "GEMINI_MODEL": "gemini-x"})
    assert models.routine_models == ["a/b", "c/d:free"] and models.strong_models == list(ai_drafts.STRONG_MODELS) and models.available and models.gemini_models == ["gemini-x"]
    assert ai_drafts.Models({"AI_ROUTINE_MODELS": ""}).order == []   # each tier has its own
    assert ai_drafts.Models({"AI_PROVIDERS": "OpenRouter,gemini"}).order == ["openrouter", "gemini"]


def insight_fixture():
    return {"items": [
        {"title": "Oman plans to expand LNG capacity to 13 million tonnes",
         "url": "https://wire.example/oman?utm_source=feed", "source": "Reuters",
         "tag": "Energy", "grade": "B2", "story": "oman", "publishedAt": "2026-11-28T11:15:00Z"},
        {"title": "Trading partners review regional energy procurement",
         "url": "https://wire.example/procurement", "source": "Associated Press",
         "tag": "Markets", "grade": "B2", "story": "procurement", "publishedAt": "2026-11-28T11:00:00Z"},
        {"title": "Another report held by the editors", "url": "https://wire.example/held",
         "source": "Another outlet", "tag": "Markets", "publishedAt": "2026-11-28T11:30:00Z"},
        {"title": "Old market story", "url": "https://wire.example/old", "source": "Another outlet",
         "tag": "Markets", "publishedAt": "2026-11-28T01:00:00Z"},
    ]}


def insight_reply():
    return {"markets": {
        "headline": "Oman LNG and import demand",
        "what": {"text": "Reuters reports that Oman plans to raise LNG capacity to 13 million tonnes.", "refs": [1]},
        "why": {"text": "New supply could change import contracting choices.", "refs": [1, 2]},
        "watch": {"text": "Look for procurement decisions from trading partners.", "refs": [2]},
    }}


def test_insights_exclude_held_and_stale_sources_and_validate_numbers():
    sources = ai_drafts.insight_sources(insight_fixture(), {}, NOW, {"https://wire.example/held"})
    assert [s["url"] for s in sources] == ["https://wire.example/oman", "https://wire.example/procurement"]
    raw = insight_reply()
    assert ai_drafts.valid_insights(raw, sources, NOW)["markets"]["why"]["refs"] == [0, 1]
    raw["markets"]["what"]["text"] = raw["markets"]["what"]["text"].replace("13", "31")
    assert not ai_drafts.valid_insights(raw, sources, NOW)


def test_insights_skip_card_with_invalid_or_missing_references():
    sources = ai_drafts.insight_sources(insight_fixture(), {}, NOW, set())
    sources = [row for row in sources if row["url"] != "https://wire.example/held"]
    raw = insight_reply()
    raw["markets"]["watch"]["refs"] = []
    assert not ai_drafts.valid_insights(raw, sources, NOW)
    raw["markets"]["watch"]["refs"] = [99]
    assert not ai_drafts.valid_insights(raw, sources, NOW)


def test_insight_artifact_preserves_evidence_on_failure_and_uses_short_expiry(tmp_path):
    path = tmp_path / "ai-insights.json"
    models = FakeModels([json.dumps(insight_reply()), "not json", "not json"])
    assert ai_drafts.update_insights(path, insight_fixture(), {}, models, NOW, {"https://wire.example/held"}) == "written"
    text = path.read_text()
    data = json.loads(text)
    assert data["expiresAt"] == "2026-11-28T15:00:00Z"
    assert data["cards"]["markets"]["what"]["refs"] == [0]
    assert data["sources"][0]["title"].startswith("Oman plans")
    assert ai_drafts.update_insights(path, {}, {}, models, NOW, set()) == "fresh" and models.calls == 1
    try:
        ai_drafts.update_insights(path, insight_fixture(), {}, models, NOW, {"https://wire.example/held"}, force=True)
    except DraftError:
        pass
    else:
        raise AssertionError("Unusable output should fail validation")
    assert path.read_text() == text and models.calls == 3


DESK = {"cols": {
    "scenarios": [["redsea", {"asOf": "29 Nov 2026",
        "indicators": [{"name": "Front line around Aden"}, {"name": "Houthi strikes on Saudi territory"}],
        "keyDates": [{"date": "2026-11-20", "label": "OPEC+ meeting"}, {"date": "2026-12-15", "label": "Egypt IMF programme expires"}]}]],
    "profiles": [["SA", {"exposure": {"redsea": "high — main export route"}}],
                 ["EG", {"exposure": {"redsea": "high — Suez revenue"}}],
                 ["QA", {"exposure": {"redsea": "low — minimal"}}]],
}}


def test_implication_context_offers_only_real_desk_items():
    context = implication_context(DESK, event(), NOW)
    assert context["indicators"] == ["Front line around Aden", "Houthi strikes on Saudi territory"]
    assert [d["date"] for d in context["dates"]] == ["2026-12-15"]  # the 20 Nov date has passed
    assert context["countries"] == ["SA", "EG"]
    assert "Indicators" in assessment_prompt(event(), context)
    assert "Indicators" not in assessment_prompt(event())
    unknown = dict(event(), scope="levant")
    assert implication_context(DESK, unknown, NOW) is None
    sanctions = dict(event(), scope="sanctions", title="Syria designations", reports=event()["reports"])
    assert implication_context(DESK, sanctions, NOW) is None


def test_implications_are_cite_checked_and_picks_resolve_to_the_offered_lists():
    context = implication_context(DESK, event(), NOW)
    raw = {"indicator": 2, "trigger": 1, "countries": ["SA", "QA", "XX"],
           "note": {"text": "A hijack off Yemen bears on Red Sea shipping.", "refs": ["r1", "nope"]}}
    result = valid_implications(raw, event(), context)
    assert result["indicator"] == "Houthi strikes on Saudi territory"
    assert result["trigger"] == {"date": "2026-12-15", "label": "Egypt IMF programme expires"}
    assert result["countries"] == ["SA"]  # QA is not high exposure, XX is unknown
    assert result["note"]["refs"] == ["r1"]
    # Out-of-range picks are dropped, the cited note stays.
    assert "indicator" not in valid_implications(dict(raw, indicator=9, trigger=0), event(), context)
    # No citation, unknown citation or an invented percentage rejects the block.
    for bad in ({"note": {"text": "Bears on shipping.", "refs": []}},
                {"note": {"text": "Bears on shipping.", "refs": ["nope"]}},
                {"note": {"text": "Raises escalation to 60%.", "refs": ["r1"]}}, {}):
        assert valid_implications(bad, event(), context) is None
    assert valid_implications(raw, event(), None) is None


def test_assessment_keeps_working_when_the_optional_implications_are_bad():
    good = json.loads(GOOD)
    reply = json.dumps(dict(good, implications={"indicator": 1, "note": {"text": "x", "refs": []}}))
    result, written, _, _ = update_assessments({"events": [event()]}, {}, FakeModels([reply]), NOW, 8, desk=DESK)
    assert written == 1 and "implications" not in result["entries"]["e1"]
    reply = json.dumps(dict(good, implications={"indicator": 1, "countries": ["EG"],
                                                "note": {"text": "Bears on Aden.", "refs": ["r1"]}}))
    result, written, _, _ = update_assessments({"events": [event()]}, {}, FakeModels([reply]), NOW, 8, desk=DESK)
    assert result["entries"]["e1"]["implications"]["indicator"] == "Front line around Aden"
    # Old callers without a desk still work and store no implications.
    result, written, _, _ = update_assessments({"events": [event()]}, {}, FakeModels([GOOD]), NOW, 8)
    assert written == 1 and "implications" not in result["entries"]["e1"]


def run_main(monkeypatch, tmp_path, insights, assessments, brief, argv=("ai_drafts.py",)):
    (tmp_path / "data").mkdir(exist_ok=True)
    monkeypatch.setattr(ai_drafts, "ROOT", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", list(argv))
    monkeypatch.setattr(ai_drafts, "held_news_urls", lambda: set())

    def step(result):
        def run(*args, **kwargs):
            if isinstance(result, Exception):
                raise result
            return result
        return run

    monkeypatch.setattr(ai_drafts, "update_insights", step(insights))
    monkeypatch.setattr(ai_drafts, "update_assessments", step(assessments))
    monkeypatch.setattr(ai_drafts, "update_brief", step(brief))
    return ai_drafts.main()


def test_exit_is_nonzero_only_when_nothing_attempted_was_usable(monkeypatch, tmp_path):
    ok_store = ({"version": 1, "entries": {}}, 2, 2, [])
    none_store = ({"version": 1, "entries": {}}, 0, 3, ["e1: Draft failed validation"])
    idle_store = ({"version": 1, "entries": {}}, 0, 0, [])
    fail = DraftError("Brief failed validation")
    # Everything attempted failed: red.
    assert run_main(monkeypatch, tmp_path, DraftError("x"), none_store, fail) == 1
    # Partial failure: green, so the usable drafts are still published.
    assert run_main(monkeypatch, tmp_path, DraftError("x"), ok_store, fail) == 0
    assert run_main(monkeypatch, tmp_path, "written", none_store, fail) == 0
    # Nothing was due: green.
    assert run_main(monkeypatch, tmp_path, "fresh", idle_store, ({}, "fresh")) == 0
    # Insights-only run that fails is red; one that is fresh is green.
    assert run_main(monkeypatch, tmp_path, DraftError("x"), idle_store, ({}, "fresh"), ("ai_drafts.py", "--insights-only")) == 1
    assert run_main(monkeypatch, tmp_path, "fresh", idle_store, ({}, "fresh"), ("ai_drafts.py", "--insights-only")) == 0


def test_brief_keeps_grounded_headline_and_overview_and_falls_back_to_the_lead_headline():
    sources = [{"title": "Drone hits tanker off Basra", "url": "https://x/1", "publisher": "Reuters", "note": ""},
               {"title": "Houthis strike Jeddah gas site", "url": "https://x/2", "publisher": "AP", "note": ""},
               {"title": "Hezbollah rally turns deadly in Beirut", "url": "https://x/3", "publisher": "BBC", "note": ""}]
    raw = {"title": "Drone hits tanker off Basra as Houthis strike Jeddah", "titleRefs": [1, 2],
           "bottomLine": "A drone hit a tanker off Basra. Gulf shipping costs could rise.", "bottomRefs": [1],
           "onePara": "A drone hit a tanker off Basra. Houthis struck a Jeddah gas site. A Hezbollah rally in Beirut turned deadly.",
           "oneRefs": [1, 2, 3],
           "sections": [{"h": "Shipping and energy", "points": [{"t": "A drone hit a tanker off Basra.", "s": [1]}]},
                        {"h": "Iran and the Gulf", "points": [{"t": "Houthis struck a Jeddah gas site.", "s": [2]}]},
                        {"h": "Levant", "points": [{"t": "A Hezbollah rally in Beirut turned deadly.", "s": [3]}]}]}
    brief = valid_brief(raw, sources)
    assert brief["title"] == raw["title"]
    assert brief["bottomLine"] == raw["bottomLine"] and brief["onePara"] == raw["onePara"]
    assert brief["onePara"] != brief["bottomLine"]
    assert [brief["sources"][i]["url"] for i in brief["leadRefs"]] == ["https://x/1"]
    # A headline with names the sources do not carry is dropped for the lead report's own headline.
    raw.update(title="Iran Escalates Across The Region", bottomLine="Tehran ordered the strikes.")
    brief = valid_brief(raw, sources)
    assert brief["title"] == "Drone hits tanker off Basra"
    assert brief["bottomLine"] == "A drone hit a tanker off Basra. Houthis struck a Jeddah gas site."


def test_sentence_opening_words_are_not_taken_as_names():
    from ai_drafts import grounded_point
    sources = [{"title": "Drone strikes hit tankers off Basra", "url": "https://x/1", "publisher": "Reuters", "note": ""}]
    assert grounded_point("Expanded strikes on tankers off Basra could raise Gulf insurance costs.", [1], sources)
    assert grounded_point("Attacks on tankers off Basra continued.", [1], sources)
    assert not grounded_point("Tehran ordered the strikes off Basra.", [1], sources)
    assert not grounded_point("Drone strikes hit tankers off Basra, Kuwait says.", [1], sources)


def test_citation_marks_in_text_are_stripped_and_used_as_refs():
    from ai_drafts import split_refs
    assert split_refs("Drones hit two tankers off Basra [4, 5].", []) == ("Drones hit two tankers off Basra.", [4, 5])
    assert split_refs("Drones hit two tankers [4].", [2]) == ("Drones hit two tankers.", [2])
    sources = [{"title": "Drones hit two tankers off Basra", "url": "https://x/1", "publisher": "Reuters", "note": ""}]
    raw = {"bottomLine": "x", "sections": [{"h": "Shipping", "points": [{"t": f"Drones hit two tankers off Basra [1]."}
                                                                        for _ in range(3)]}]}
    brief = valid_brief(raw, sources)
    assert brief["sections"][0]["points"][0] == {"t": "Drones hit two tankers off Basra.", "s": [0]}


def test_repeated_points_are_dropped_across_sections():
    sections = [
        {"h": "What changed since yesterday", "points": [
            {"t": "Unknown projectiles struck a bulk carrier and a tanker in separate incidents in the Strait of Hormuz, causing fires on board both vessels.", "s": [0, 1, 2, 3]}]},
        {"h": "Iran and the Gulf", "points": [
            {"t": "CENTCOM and US naval forces turned back 174 ships as the USS Levin patrolled the Arabian Sea.", "s": [13, 14]}]},
        {"h": "Shipping and energy", "points": [
            {"t": "A bulk carrier and an oil tanker caught fire after being struck by unknown projectiles within the Strait of Hormuz.", "s": [0, 1, 2, 3]},
            {"t": "Crude oil prices gained ground with Brent reaching $90.53 per barrel as attacks heightened supply risks.", "s": [15, 16]}]},
        {"h": "Markets and investment implications", "points": [
            {"t": "Brent crude rose to $90.53 per barrel as Middle East maritime attacks stoked supply uncertainty.", "s": [15, 16]},
            {"t": "Tanker strikes off Iraq and in the Strait of Hormuz led to the redirection of 174 vessels.", "s": [13, 19]}]},
        {"h": "Levant", "points": [
            {"t": "Gunfire erupted following a Hezbollah rally in Beirut, leaving casualties.", "s": [17, 18]}]},
    ]
    kept = ai_drafts.drop_repeats(sections)
    assert [s["h"] for s in kept] == ["What changed since yesterday", "Iran and the Gulf", "Shipping and energy", "Levant"]
    assert [p["t"][:5] for p in kept[2]["points"]] == ["Crude"]


def test_distinct_points_and_detail_under_the_bottom_line_are_kept():
    sections = [{"h": "A", "points": [
        {"t": "Iran announced a nationwide shutdown to conserve fuel amid power cuts.", "s": [11, 12]},
        {"t": "Gunfire erupted following a Hezbollah rally in Beirut, leaving casualties.", "s": [17, 18, 12]}]},
        {"h": "B", "points": [{"t": "Unknown projectiles struck a bulk carrier and a tanker in the Strait of Hormuz, causing fires.", "s": [0]}]}]
    bottom = ai_drafts.sentences("Projectiles and drones struck commercial vessels in the Strait of Hormuz and off Basra. Insurance costs may rise.")
    assert ai_drafts.drop_repeats(sections, bottom) == sections


def test_summary_paragraph_keeps_each_fact_once():
    text = ("Unknown projectiles struck a bulk carrier and a tanker in separate incidents in the Strait of Hormuz, causing fires on board both vessels. "
            "Iran is investigating a vehicle explosion near Tehran. "
            "A bulk carrier and an oil tanker caught fire after being struck by unknown projectiles within the Strait of Hormuz.")
    assert ai_drafts.unique_sentences(text) == " ".join(ai_drafts.sentences(text)[:2])


def test_a_judgment_mixing_two_scenario_sets_is_dropped():
    iran, redsea = {46, 38, 16}, {48, 40, 12}
    mixed = "US-Iran armed stalemate remains at a roughly even chance (46%), but renewed maritime strikes make contained attrition likely (48%)."
    assert ai_drafts.mixes_scenario_sets(mixed, [iran, redsea])
    assert not ai_drafts.mixes_scenario_sets("Stalemate (46%) is likelier than full-scale war (38%).", [iran, redsea])
    assert not ai_drafts.mixes_scenario_sets("Stalemate is the likeliest case (46%).", [iran, redsea])


def test_so_what_does_not_repeat_the_gulf_points():
    brief = {"gulf": [{"channel": "security", "t": "Houthi projectile strikes targeting the pier at Jazan port could heighten vulnerability for Saudi infrastructure and may necessitate expanded air defence intercepts.", "s": [4]}],
             "implications": {"policy": ["Saudi-led coalition forces could reinforce air defence coverage over coastal infrastructure following Houthi attacks on Jazan port.",
                                         "The suspected assassination in Tehran could prompt retaliatory measures."],
                              "investors": ["Oil market volatility may intensify if disruptions push Brent higher."]}}
    out = ai_drafts.drop_implication_repeats(brief)
    assert len(out["gulf"]) == 1 and out["implications"]["policy"] == brief["implications"]["policy"][1:]
    assert out["implications"]["investors"] == brief["implications"]["investors"]


def test_implications_do_not_echo_the_bottom_line_judgments_or_sections():
    brief = {
        "bottomLine": "Projectiles struck vessels in the Strait of Hormuz and off Basra. The strikes may drive up regional war-risk insurance premiums.",
        "keyJudgments": [{"t": "Houthi targeting of Saudi energy and transport infrastructure is very likely to persist following the attack on the pier at Jazan port.", "conf": "moderate"}],
        "sections": [{"h": "Shipping and energy", "points": [{"t": "Brent reached $90.53 per barrel as attacks heightened supply risks.", "s": [1]}]}],
        "gulf": [{"channel": "security", "t": "Houthi projectile strikes targeting the pier at Jazan port could heighten vulnerability for Saudi infrastructure.", "s": [4]},
                 {"channel": "capital", "t": "Security risks across transit hubs could weigh on Gulf capital sentiment.", "s": [5]}],
        "implications": {
            "policy": ["Saudi-led coalition forces could reinforce air defence coverage following Houthi attacks on the pier at Jazan port.",
                       "Maritime task forces may expand escort efforts near the Strait of Hormuz and Basra."],
            "investors": ["Attacks on tankers could trigger sharp increases in marine war-risk insurance premiums.",
                          "Oil volatility may intensify if disruptions push Brent further above $90.53.",
                          "Hazards off Iraq may force operators to re-evaluate tanker routing."]}}
    out = ai_drafts.drop_implication_repeats(brief)
    assert [g["channel"] for g in out["gulf"]] == ["capital"]
    assert out["implications"]["policy"] == brief["implications"]["policy"][1:]     # a shared place name is not an echo
    assert out["implications"]["investors"] == brief["implications"]["investors"][2:]


def test_daily_brief_gives_syndication_one_slot_and_preserves_changed_figures():
    rows = [dict(title="Dubai raises port fees by +2%"+suffix, source="Example", t=ai_drafts.iso(NOW),
                 tag="Shipping", url=f"https://example.org/{i}", eventKey=str(i))
            for i, suffix in enumerate(["", ".", " — Example", " | Example", "!"])]
    rows.append(dict(rows[0], eventKey="other", title="Dubai raises port fees by +3%", url="https://example.org/b"))
    sources = ai_drafts.brief_sources({"items":rows}, {}, NOW)
    assert len(sources) == 2
    assert "3%" in sources[1]["title"]
    assert ai_drafts.brief_headline("Oil rises +2.7%", "") != ai_drafts.brief_headline("Oil rises -2.7%", "")


def test_daily_brief_matches_situation_to_wire_even_with_a_different_lead():
    first = event()
    wire = dict(title="Tanker hijacked near Yemen", source="Reuters", t=ai_drafts.iso(NOW),
                url=first["reports"][0]["url"], eventKey="abc")
    other = dict(wire, title="Officials investigate ship seizure", url="https://example.org/c", eventKey="def")
    feed = {"items":[wire,other], "events":[{"key":key, "eventId":"stable"} for key in ("abc","def")]}
    sources = ai_drafts.brief_sources(feed, {"events":[first]}, NOW)
    assert [s["title"] for s in sources] == [first["title"]]


def test_one_slot_for_matched_incident_in_briefs_and_insights():
    first = dict(title="Bus and truck collide in Sharjah, killing 12", source="Reuters",
                 t=ai_drafts.iso(NOW), eventKey="a", url="https://example.org/a",
                 incidentKey="incident:a", tag="Regional", grade="B2")
    other = dict(first, title="Twelve die after lorry hits bus in Sharjah",
                 eventKey="b", url="https://example.org/b", source="BBC News")
    possible = dict(first, title="Sharjah road closure follows fatal crash",
                    eventKey="c", url="https://example.org/c", source="AP News")
    possible.pop("incidentKey")
    feed = {"items":[first, other, possible]}
    for sources in (ai_drafts.brief_sources(feed, {}, NOW), ai_drafts.insight_sources(feed, {}, NOW, set())):
        assert {s["url"] for s in sources} == {first["url"], possible["url"]}


def test_insights_retry_once_with_the_same_evidence(tmp_path):
    path = tmp_path / "ai-insights.json"
    feed = insight_fixture()
    holds = {"https://wire.example/held"}
    sources = ai_drafts.insight_sources(feed, {}, NOW, holds)
    prompt = ai_drafts.insight_prompt(sources, NOW)
    assert '"recent": true' in prompt and '"origin":' in prompt
    invalid = insight_reply()
    invalid["markets"]["headline"] = "Unsupported 987654321"
    models = FakeModels([json.dumps(invalid), json.dumps(insight_reply())])
    assert ai_drafts.update_insights(path, feed, {}, models, NOW, holds) == "written"
    assert models.calls == 2
    original = path.read_bytes()
    models = FakeModels(["{}", "{}"])
    try:
        ai_drafts.update_insights(path, feed, {}, models, NOW, holds, force=True)
    except DraftError as exc:
        assert "validation twice" in str(exc)
    else:
        raise AssertionError("invalid cards should fail")
    assert models.calls == 2 and path.read_bytes() == original


def test_extract_json_removes_em_dashes_but_keeps_ranges():
    reply = '{"exposure": {"hormuz": "medium — tankers hit"}, "note": "strikes go on — no deal", "range": "85–105"}'
    got = extract_json(reply)
    assert got["exposure"]["hormuz"] == "medium: tankers hit"
    assert got["note"] == "strikes go on, no deal"
    assert got["range"] == "85–105"


def test_a_date_the_reports_support_is_not_an_invented_number():
    from ai_drafts import without_dates
    reports = [{"publishedAt": "2026-12-24T21:30:00Z", "title": "Strike killed 12 on Monday", "note": ""}]   # 25 December in Dubai
    gone = lambda text: " ".join(without_dates(text, reports).split())
    for date in ("24 Dec", "Dec 24", "25 December 2026", "December 24, 2026", "the 23rd", "23 and 24 Dec", "21 Dec"):
        text = gone(f"It was hit on {date}, UKMTO said.")
        assert (text == "It was hit on , UKMTO said.") is (date != "the 23rd"), date
    # A day no report supports, another year, and a count beside a date all stay to be checked.
    for text in ("It was hit on 19 Dec.", "It was hit on 24 Dec 2025.", "It was hit on 22 and 24 March."):
        assert gone(text) == text
    assert gone("Strikes killed 12, 24 December reports say.") == "Strikes killed 12, reports say."
    assert gone("In May 24 ships left.") == "In May 24 ships left." and gone("It may 24 times.") == "It may 24 times."


def flex_run(monkeypatch, env, act):
    """A run whose clock moves by what `act(payload)` returns; an error string is raised after that."""
    clock, asked = [1000.0], []

    def fake_post(url, payload, headers, timeout=90):
        asked.append((payload["model"], payload.get("service_tier", "standard")))
        seconds, error = act(payload)
        clock[0] += seconds
        if error:
            raise DraftError(error)
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(ai_drafts.time, "sleep", lambda s: None)
    return ai_drafts.Models({"GEMINI_API_KEY": "g", **env}), asked


def test_the_half_price_tier_is_asked_first(monkeypatch):
    models, asked = flex_run(monkeypatch, {}, lambda p: (20, None))
    for _ in range(3):
        models.complete("a", 10, "analysis")
    assert asked == [("gemini-helium", "flex")] * 3


def test_a_busy_half_price_tier_gives_way_to_the_same_model_at_the_standard_rate(monkeypatch):
    flex, standard = ("gemini-helium", "flex"), ("gemini-helium", "standard")
    for error, asks in (("HTTP 503: at capacity", 3), ("HTTP 429: quota", 3), ("HTTP 400: no such tier", 1)):
        models, asked = flex_run(monkeypatch, {}, lambda p: (1, error if "service_tier" in p else None))
        for _ in range(3):
            assert models.complete("a", 10, "judgment")[1] == "google/gemini-helium"
        # Tried again after a short wait, and given up for the run once two calls in a row were refused.
        assert asked == [*[flex] * asks, standard] * 2 + [standard]
        assert not models.demoted and not models.failures
    models, asked = flex_run(monkeypatch, {}, lambda p: (300 if "service_tier" in p else 5, "TimeoutError: slow" if "service_tier" in p else None))
    models.complete("a", 10, "judgment")
    models.complete("a", 10, "judgment")
    assert asked == [flex, standard, standard]


def test_the_half_price_tier_may_answer_on_a_later_try(monkeypatch):
    replies = iter(["HTTP 503: busy", None])
    models, asked = flex_run(monkeypatch, {}, lambda p: (1, next(replies)))
    models.complete("a", 10, "analysis")
    assert asked == [("gemini-helium", "flex")] * 2 and models.flex and not models.flex_refused


def test_a_slow_half_price_tier_does_not_use_up_the_run(monkeypatch):
    models, asked = flex_run(monkeypatch, {}, lambda p: (170 if "service_tier" in p else 40, None))
    models.complete("a", 10, "analysis")
    models.complete("a", 10, "analysis")
    assert [tier for _, tier in asked] == ["flex", "standard"]
    # Not asked at all when a refusal would leave no time for the standard rate.
    models, asked = flex_run(monkeypatch, {"AI_BUDGET_SECONDS": "390"}, lambda p: (40, None))
    models.complete("a", 10, "analysis")
    assert asked == [("gemini-helium", "standard")]


def test_no_more_calls_once_the_account_is_out_of_credit(monkeypatch, tmp_path):
    import ai_usage
    asked = []

    def fake_post(url, payload, headers, timeout=90):
        asked.append(url)
        if url == ai_drafts.OPENROUTER_URL:
            return {"model": "backup", "choices": [{"message": {"content": "hello"}, "finish_reason": "stop"}]}
        raise DraftError("HTTP 402: Your prepayment credits are depleted.")

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    models = ai_drafts.Models({"GEMINI_API_KEY": "g"})
    for _ in range(2):
        with pytest.raises(ai_drafts.NoReply, match="402"):
            models.complete("a", 10, "judgment")
    assert len(asked) == 1
    (path,) = tmp_path.glob("*.json")
    first = json.loads(path.read_text())["refusedSince"]
    ai_usage.out_of_credit()
    assert json.loads(path.read_text())["refusedSince"] == first   # the first refusal is the one kept
    # A backup provider still answers, but its reply says nothing about the Gemini account.
    assert ai_drafts.Models({"GEMINI_API_KEY": "g", "OPENROUTER_API_KEY": "o"}).complete("a", 10, "judgment")[1] == "backup"
    assert json.loads(path.read_text())["refusedSince"] == first
    # Another script got a reply since, so the next refusal is a new outage with its own time.
    (tmp_path / "other.json").write_text(json.dumps({"lastReply": "2998-01-01T00:00:00+00:00"}))
    ai_usage.out_of_credit(datetime(2999, 1, 1, tzinfo=timezone.utc))
    assert json.loads(path.read_text())["refusedSince"].startswith("2999-01-01")
    ai_usage.record("judgment", "m", "standard", {})
    assert "refusedSince" not in json.loads(path.read_text())
