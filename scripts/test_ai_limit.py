import json
import sys
from datetime import datetime, timedelta, timezone

import pytest

import ai_usage
import check_staleness
from ai_drafts import Models, NoReply, exit_code

NOW = datetime(2026, 12, 25, 9, 0, tzinfo=timezone.utc)
DAY = "2026-12-25"


@pytest.fixture
def usage(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    monkeypatch.delenv("AI_DAILY_USD", raising=False)

    def job(name):
        monkeypatch.setattr(sys, "argv", [f"scripts/{name}.py"])
    job("facts")
    return tmp_path, job


def write(folder, name, rows, day=DAY):
    (folder / f"{name}.json").write_text(json.dumps({"version": 1, "days": {day: rows}}))


def test_cost_by_model_and_as_openrouter_states_it(usage):
    folder, _ = usage
    row = {"calls": 1, "in": 1_000_000, "out": 1_000_000}
    assert ai_usage.cost("gemini-helium", "standard", row) == 9.0
    assert ai_usage.cost("gemini-helium", "flex", row) == 4.5
    assert ai_usage.cost("gemini-pro-latest", "standard", row) == 18.0
    assert ai_usage.cost("openai/gpt-6-luna-20260922", "openrouter", row) == pytest.approx(0.6)
    assert ai_usage.cost("anthropic/claude-sonnet-5.6", "openrouter", row) == 12.0
    ai_usage.record("note", "openai/gpt-6-luna", "openrouter", {"prompt_tokens": 10, "total_tokens": 20, "cost": 0.25}, NOW)
    assert ai_usage.spent(folder, DAY) == 0.25
    # One reply without a stated cost, and the whole row is counted by its tokens again.
    ai_usage.record("note", "openai/gpt-6-luna", "openrouter", {"prompt_tokens": 1_000_000, "total_tokens": 1_000_000}, NOW)
    assert ai_usage.spent(folder, DAY) == pytest.approx(0.1, abs=1e-4)


def test_small_jobs_stop_first_and_the_brief_goes_on(usage):
    folder, job = usage
    write(folder, "story_notes", {"summary|gemini-helium|standard": {"calls": 9, "in": 0, "out": 1_010_000}})   # $7.58
    assert "daily AI limit reached" in ai_usage.over_limit(NOW)
    assert json.loads((folder / "facts.json").read_text())["limitedOn"] == DAY
    job("deep_brief")
    assert ai_usage.over_limit(NOW) == ""
    write(folder, "refresh_risk", {"analysis|gemini-helium|flex": {"calls": 9, "in": 0, "out": 700_000}})   # $2.63 more
    assert "daily AI limit reached" in ai_usage.over_limit(NOW)
    assert ai_usage.over_limit(NOW + timedelta(days=1)) == "", "a new UTC day starts from nothing"


@pytest.mark.parametrize("value,stopped", [("0", False), ("100", False), ("1", True), ("nonsense", True), ("", True), ("nan", False)])
def test_the_limit_can_be_changed_or_turned_off(usage, monkeypatch, value, stopped):
    folder, _ = usage
    write(folder, "story_notes", {"summary|gemini-helium|standard": {"calls": 9, "in": 0, "out": 2_000_000}})
    monkeypatch.setenv("AI_DAILY_USD", value)
    assert bool(ai_usage.over_limit(NOW)) is stopped


def test_unreadable_usage_never_stops_a_job(usage):
    folder, _ = usage
    (folder / "broken.json").write_text("{")
    write(folder, "odd", {"no bars": {"out": 9e9}})
    assert ai_usage.over_limit(NOW) == ""


def test_no_call_is_sent_past_the_limit_to_either_provider(usage, monkeypatch):
    folder, _ = usage
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    write(folder, "story_notes", {"summary|gemini-helium|standard": {"calls": 9, "in": 0, "out": 5_000_000}}, today)
    sent = []

    def post(url, payload, headers, timeout):
        sent.append(url)
        return {"choices": [{"message": {"content": "ok"}}], "model": "backup", "usage": {}}
    monkeypatch.setattr("ai_drafts.post_json", post)
    for keys in ({"GEMINI_API_KEY": "k"}, {"GEMINI_API_KEY": "k", "OPENROUTER_API_KEY": "o"}):
        for task in ("note", "judgment"):
            with pytest.raises(NoReply, match="daily AI limit"):
                Models(keys).complete("p", 10, task)
    assert sent == []


def test_a_costly_brief_does_not_stop_the_small_jobs(usage):
    folder, _ = usage
    write(folder, "deep_brief", {"judgment|gemini-helium|standard": {"calls": 9, "in": 0, "out": 1_100_000}})   # $8.25
    assert ai_usage.over_limit(NOW) == ""
    write(folder, "story_notes", {"summary|gemini-helium|standard": {"calls": 9, "in": 0, "out": 240_000}})
    assert "all jobs" in ai_usage.over_limit(NOW)


def test_a_long_job_finishes_and_a_small_one_stops(usage, monkeypatch):
    folder, job = usage
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    monkeypatch.setattr("ai_drafts.post_json", lambda *a, **k: {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 0, "total_tokens": 2_000_000}})
    for name, answers in (("deep_brief", 2), ("facts", 1)):
        for path in folder.glob("*.json"):
            path.unlink()
        write(folder, "refresh_risk", {}, today)
        job(name)
        models = Models({"GEMINI_API_KEY": "k", "AI_FLEX": "off"})
        models.complete("p", 10, "analysis")   # this one reply costs $15
        if answers == 2:
            models.complete("p", 10, "analysis")
            with pytest.raises(NoReply, match="daily AI limit"):   # the next run may not start
                Models({"GEMINI_API_KEY": "k"}).complete("p", 10, "analysis")
        else:
            with pytest.raises(NoReply, match="daily AI limit"):
                models.complete("p", 10, "analysis")


def test_reaching_the_limit_is_not_a_failed_run(monkeypatch):
    assert exit_code(3, 0) == 1
    assert exit_code(3, 0, no_account=True) == 0   # reported once, by the staleness check
    assert exit_code(3, 0, limited="daily AI limit reached") == 0


def test_the_alert_names_the_limit(tmp_path):
    (tmp_path / "ai-usage").mkdir()
    write(tmp_path / "ai-usage", "facts", {})
    assert check_staleness.limit_checks(tmp_path, NOW) == []
    (tmp_path / "ai-usage/facts.json").write_text(json.dumps({"limitedOn": DAY}))
    assert "facts wait until 00:00 UTC" in check_staleness.limit_checks(tmp_path, NOW)[0]
    assert check_staleness.limit_checks(tmp_path, NOW + timedelta(days=1)) == []


def test_the_alert_says_which_account_refuses_and_whether_the_other_answers(tmp_path):
    folder = tmp_path / "ai-usage"
    folder.mkdir()
    put = lambda **state: (folder / "facts.json").write_text(json.dumps(state))
    put(refusedSince="2026-12-25T01:00:00+00:00", openrouterLastReply="2026-12-25T00:00:00+00:00")
    assert check_staleness.credit_checks(tmp_path)[0].startswith("AI writing has stopped")
    put(refusedSince="2026-12-25T01:00:00+00:00", openrouterLastReply="2026-12-25T02:00:00+00:00")
    assert check_staleness.credit_checks(tmp_path)[0].startswith("AI writing runs on the backup")
    put(refusedSince="2026-12-25T01:00:00+00:00", openaiLastReply="2026-12-25T02:00:00+00:00")
    notices = []
    assert check_staleness.credit_checks(tmp_path, notices) == [] and "backup for AI writing is out of credit" in notices[0]
    put(refusedSince="2026-12-25T01:00:00+00:00", openaiLastReply="2026-12-25T02:00:00+00:00", openaiRefusedSince="2026-12-25T03:00:00+00:00")
    assert [p.split(":")[0] for p in check_staleness.credit_checks(tmp_path)] == ["AI writing has stopped", "AI writing"]
    put(lastReply="2026-12-25T01:00:00+00:00", openrouterRefusedSince="2026-12-25T02:00:00+00:00")
    (found,) = check_staleness.credit_checks(tmp_path)
    assert "OpenRouter refuses calls" in found
    same = "- " + found + "\n"
    now = datetime(2026, 12, 25, 3, tzinfo=timezone.utc)
    assert not check_staleness.alert(same, check_staleness.alert(same, "", now)[1], now)[0]



def test_no_account_goes_by_this_run_only():
    models = Models.__new__(Models)
    models.openai_key, models.no_openai, models.order = "", "", []
    models.gemini_key, models.openrouter_key, models.no_credit, models.no_openrouter, models.calls, models.answered = "k", "", "402", "", 1, 0
    assert models.no_account()
    for change in ({"answered": 1}, {"calls": 0}, {"no_credit": ""}, {"openrouter_key": "k"}):
        kept = dict(models.__dict__)
        models.__dict__.update(change)
        assert not models.no_account(), change
        models.__dict__ = kept
    models.openai_key = "k"                      # it has not refused
    assert not models.no_account()
    models.order = ["gemini", "openrouter"]      # but AI_PROVIDERS leaves it out
    assert models.no_account()
