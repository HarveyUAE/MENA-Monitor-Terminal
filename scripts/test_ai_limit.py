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


def test_cost_counts_flex_at_half_and_the_backup_at_nothing(usage):
    row = {"in": 1_000_000, "out": 1_000_000}
    assert ai_usage.cost("gemini-helium", "standard", row) == 9.0
    assert ai_usage.cost("gemini-helium", "flex", row) == 4.5
    assert ai_usage.cost("gemini-pro-latest", "standard", row) == 18.0
    assert ai_usage.cost("deepseek/deepseek-v4.1-flash", "openrouter", row) == 0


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


def test_no_call_is_sent_past_the_limit_but_the_backup_may_answer(usage, monkeypatch):
    folder, _ = usage
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    write(folder, "story_notes", {"summary|gemini-helium|standard": {"calls": 9, "in": 0, "out": 5_000_000}}, today)
    sent = []

    def post(url, payload, headers, timeout):
        sent.append(url)
        return {"choices": [{"message": {"content": "ok"}}], "model": "backup", "usage": {}}
    monkeypatch.setattr("ai_drafts.post_json", post)
    with pytest.raises(NoReply, match="daily AI limit"):
        Models({"GEMINI_API_KEY": "k"}).complete("p", 10, "summary")
    assert sent == []
    assert Models({"GEMINI_API_KEY": "k", "OPENROUTER_API_KEY": "o"}).complete("p", 10, "summary") == ("ok", "backup")
    assert len(sent) == 1 and "openrouter" in sent[0]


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


def test_reaching_the_limit_is_not_a_failed_run():
    assert exit_code(3, 0) == 1
    assert exit_code(3, 0, limited="daily AI limit reached") == 0


def test_the_alert_names_the_limit(tmp_path):
    (tmp_path / "ai-usage").mkdir()
    write(tmp_path / "ai-usage", "facts", {})
    assert check_staleness.limit_checks(tmp_path, NOW) == []
    (tmp_path / "ai-usage/facts.json").write_text(json.dumps({"limitedOn": DAY}))
    assert "facts wait until 00:00 UTC" in check_staleness.limit_checks(tmp_path, NOW)[0]
    assert check_staleness.limit_checks(tmp_path, NOW + timedelta(days=1)) == []
