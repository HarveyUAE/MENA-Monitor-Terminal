import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai_drafts
from ai_drafts import DraftError, extract_json, update_assessments, update_brief, valid_assessment, valid_brief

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

    def complete(self, prompt, max_tokens):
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


def test_gemini_is_tried_first_then_openrouter(monkeypatch):
    seen = []

    def fake_post(url, payload, headers, timeout=90):
        seen.append((url, payload["model"]))
        if "googleapis" in url:
            raise DraftError("HTTP 404: model not found")
        return {"model": "deepseek/deepseek-v4.1-flash", "choices": [{"message": {"content": "{}"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    monkeypatch.setattr(ai_drafts.time, "sleep", lambda s: None)
    models = ai_drafts.Models({"GEMINI_API_KEY": "g", "OPENROUTER_API_KEY": "o"})
    assert models.complete("hi", 100) == ("{}", "deepseek/deepseek-v4.1-flash")
    assert [u.split("/")[2] for u, _ in seen] == ["generativelanguage.googleapis.com"] * 2 + ["openrouter.ai"]
    assert [m for _, m in seen[:2]] == ["gemini-flash-latest", "gemini-2.5-flash"]


def test_gemini_only_uses_the_first_model_that_answers(monkeypatch):
    def fake_post(url, payload, headers, timeout=90):
        if payload["model"] == "gemini-flash-latest":
            raise DraftError("HTTP 404")
        return {"choices": [{"message": {"content": "ok"}}]}

    monkeypatch.setattr(ai_drafts, "post_json", fake_post)
    models = ai_drafts.Models({"GEMINI_API_KEY": "g"})
    assert models.complete("a", 10) == ("ok", "google/gemini-2.5-flash")
    assert models.gemini_models[0] == "gemini-2.5-flash"


def test_no_keys_skips_quietly(monkeypatch, capsys):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["ai_drafts.py"])
    assert ai_drafts.main() == 0
    assert "skipping" in capsys.readouterr().out


def test_model_list_and_gemini_fallback_configuration():
    models = ai_drafts.Models({"AI_MODELS": "a/b, c/d:free", "GEMINI_API_KEY": "k", "GEMINI_MODEL": "gemini-x"})
    assert models.models == ["a/b", "c/d:free"] and models.available and models.gemini_models == ["gemini-x"]
    assert ai_drafts.Models({}).order == ["gemini", "openrouter"]
    assert ai_drafts.Models({"AI_PROVIDERS": "openrouter,gemini"}).order == ["openrouter", "gemini"]
