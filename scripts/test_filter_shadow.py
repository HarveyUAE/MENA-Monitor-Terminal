"""Offline tests. No network, no credentials."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import ai_usage
import fetch_feeds as wire
import filter_shadow as trial
from ai_drafts import DraftError

NOW = datetime(2026, 12, 31, 8, 52, tzinfo=timezone.utc)


CASES = json.loads(trial.LABELLED.read_text())
UNWANTED = {trial.text_of(c) for c in CASES if c["expect"] != "keep"}


def reply(p=0.9, kind="conflict", serious=2.0, tokens=600):
    return {"answers": [{"type": "predicate", "name": "relevant", "probability": p}, {"type": "choice", "name": "kind", "choice": kind},
                        {"type": "score", "name": "serious", "score": serious}], "usage": {"input_tokens": tokens}}


def row(title, keep, reason="score"):
    return {"title": title, "source": "Outlet", "url": "https://example.org/" + title.replace(" ", "-"), "summary": "", "keep": keep, "reason": reason}


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_DAILY_USD", "3")
    (tmp_path / "ai-usage").mkdir()
    (tmp_path / "feed.json").write_text('{"health": {}}')
    return tmp_path


def reports(*rows):
    return lambda now, health, holds: ({trial.key_of(r): r for r in rows}, 3, 3)


def test_run_flags_lost_stories_and_noise_and_records_the_cost(data):
    before = (data / "feed.json").read_bytes()
    lost, copy_ = row("Tanker seized by armed men near Fujairah", False), row("Oman hosts nuclear talks between envoys today", False)
    kept, noise = row("Oman hosts nuclear talks between envoys", True), row("Festival opens with fireworks in Riyadh", True)

    def send(url, payload, headers, timeout):
        assert headers == {"Authorization": "Bearer k"} and payload["model"] == trial.MODEL
        return reply(0.05 if payload["input"] in UNWANTED or "Festival opens" in payload["input"] else 0.95)

    out = trial.run(data, NOW, "k", wire.Holds(), send, reports(lost, copy_, kept, noise))
    assert out["outcome"] == "ok" and out["judged"] == 4
    assert [r["title"] for r in out["lost"]] == [lost["title"]]      # the copy is already on the wire
    assert [r["title"] for r in out["noisy"]] == [noise["title"]]
    assert out["totals"]["score"] == {"judged": 2, "flagged": 2, "covered": 1}
    assert out["labelled"]["wanted"] + out["labelled"]["unwanted"] == 90
    assert ai_usage.spent(data / "ai-usage", "2026-12-31") == pytest.approx(94 * 600 * 1e-7)
    assert (data / "feed.json").read_bytes() == before
    again = trial.run(data, NOW + timedelta(hours=4), "k", wire.Holds(), send, reports(lost, copy_, kept, noise))
    assert again["judged"] == 0 and again["usd"] == 0                # nothing is asked twice
    held = wire.Holds({lost["url"]})
    assert any(f.get("wire") == kept["title"] for f in json.loads((data / "filter-shadow.json").read_text())["flags"])
    trial.run(data, NOW + timedelta(hours=8), "k", held, send, reports())
    assert lost["title"] not in (data / "filter-shadow.json").read_text()


def test_it_ends_after_a_week_and_respects_both_budgets(data, monkeypatch):
    never = lambda *a, **k: pytest.fail("called the model")
    path = data / "filter-shadow.json"
    held = row("Withheld story about a minister", False)
    path.write_text(json.dumps({"version": 1, "started": (NOW - timedelta(days=7)).isoformat(), "flags": [held], "samples": [held]}))
    assert "ended" in trial.run(data, NOW, "", wire.Holds({held["url"]}), never, never)["outcome"]
    assert held["title"] not in path.read_text()                     # withdrawn even after the trial
    assert "ended" in trial.run(data, NOW, "k", wire.Holds(), never, never)["outcome"]
    path.unlink()
    assert "ended" in trial.run(data, trial.SUNSET, "k", wire.Holds(), never, never)["outcome"]
    assert "not set" in trial.run(data, NOW, "", wire.Holds(), never, never)["outcome"]
    monkeypatch.setenv("AI_DAILY_USD", "0")                          # off, as in ai_usage
    assert trial.allowance(data / "ai-usage", NOW) == trial.DAILY_USD
    monkeypatch.setenv("AI_DAILY_USD", "0.0000001")
    trial.record(data / "ai-usage", NOW, 1, 10)
    assert "budget" in trial.run(data, NOW, "k", wire.Holds(), never, never)["outcome"]
    monkeypatch.setenv("AI_DAILY_USD", "3")
    trial.record(data / "ai-usage", NOW, 1, 3_000_000)
    assert "budget" in trial.run(data, NOW, "k", wire.Holds(), never, never)["outcome"]


def test_failures_stop_early_and_keep_provider_text_out(data):
    calls = []

    def refuse(*a, **k):
        calls.append(1)
        raise DraftError("HTTP 429: private account detail")

    out = trial.run(data, NOW, "k", wire.Holds(), refuse, reports(row("Tanker seized near Fujairah", False)))
    assert len(calls) <= trial.WORKERS and "HTTP 429" in out["outcome"]
    assert "private" not in (data / "filter-shadow.json").read_text()
    assert json.loads((data / "filter-shadow.json").read_text())["started"] == ""   # no credit: the week has not begun
    blocked = lambda *a, **k: (_ for _ in ()).throw(DraftError('HTTP 400: This request requires moderation'))
    assert trial.judge_all({"a": row("x", False)}, "k", blocked)[1] == ["a"]


@pytest.mark.parametrize("bad", [reply(p=1.2), reply(p=float("nan")), reply(kind="invented"), reply(serious=9), reply(tokens=0), {}])
def test_a_malformed_answer_is_a_failure(bad):
    done, _, _, outcome = trial.judge_all({"a": row("x", False)}, "k", lambda *a, **k: bad)
    assert not done and "unexpected answer" in outcome


def test_the_rules_run_unchanged_and_held_reports_stay_out(monkeypatch):
    titles = {"Iran fires missiles at Israel": "https://example.org/a", "Ten best brunches this weekend": "https://example.org/b",
              "Houthi drone attack hits Red Sea tanker": "https://example.org/held",
              "Houthi drone attack hits Red Sea tanker!": "https://mirror.example/copy"}
    judge = wire.relevance_decision

    def collect(now, health):
        assert "validator" not in health["f"]
        for title, url in titles.items():
            assert wire.relevance_decision(title, "Reuters", url) == judge(title, "Reuters", url)
        return [], 1, 1

    monkeypatch.setattr(wire, "collect", collect)
    health = {"f": {"validator": {"ETag": "x"}}}
    seen, *_ = trial.gather(NOW, health, wire.Holds({"https://example.org/held"}))
    assert {r["title"]: r["keep"] for r in seen.values()} == {"Iran fires missiles at Israel": True, "Ten best brunches this weekend": False}
    assert health["f"]["validator"] and wire.relevance_decision is judge


def test_publisher_text_cannot_add_markup_to_the_summary():
    assert trial.cell("a|b <img> [x](y)\n# @me") == "a&#124;b &#60;img&#62; &#91;x&#93;&#40;y&#41; &#35; &#64;me"


def test_spending_is_saved_when_reading_the_feeds_fails(data):
    def broken(*a):
        raise OSError("network")
    with pytest.raises(OSError):
        trial.run(data, NOW, "k", wire.Holds(), lambda url, ask, *a, **k: reply(0.1 if ask["input"] in UNWANTED else 0.9), broken)
    assert ai_usage.spent(data / "ai-usage", "2026-12-31") == pytest.approx(90 * 600 * 1e-7)
    assert trial.judge_all({"a": row("x", False)}, "k", lambda *a, **k: reply(p=2))[2] == 600   # malformed, but billed


def test_an_unrelated_story_is_not_called_covered():
    title = "Houthi missile workshop destroyed in Sanaa strike"
    kept = {title: wire.title_tokens(title) - wire.GENERIC_TOKENS}
    assert trial.on_wire("Russian military fires ballistic missiles at Kyiv", kept) == ""
    assert trial.on_wire("Strike destroyed Houthi missile workshop, Sanaa residents say", kept) == title


def test_a_refusal_is_billed_and_not_asked_again():
    refusal = {"answers": [{"type": "refusal", "name": "relevant"}], "usage": {"input_tokens": 50}}
    assert trial.judge_all({"a": row("x", False)}, "k", lambda *a, **k: refusal) == ({}, ["a"], 50, "ok")


@pytest.mark.parametrize("p", [0.1, 0.9])   # drops everything, or keeps everything
def test_a_poor_labelled_score_holds_the_trial(data, p):
    never = lambda *a, **k: pytest.fail("went on")
    out = trial.run(data, NOW, "k", wire.Holds(), lambda *a, **k: reply(p=p), never)
    assert "on hold" in out["outcome"] and "Labelled headlines" in trial.report(out)
    assert "on hold" in trial.run(data, NOW + timedelta(hours=4), "k", wire.Holds(), never, never)["outcome"]


def test_an_incomplete_or_refused_check_never_reaches_live_reports(data):
    never = lambda *a, **k: pytest.fail("went on")
    asked = []

    def one_timeout(url, payload, headers, timeout):
        asked.append(1)
        if len(asked) == 20:
            raise DraftError("TimeoutError: no reply")
        return reply(0.1 if payload["input"] in UNWANTED else 0.9)

    assert "1 failed" in trial.run(data, NOW, "k", wire.Holds(), one_timeout, never)["outcome"]
    assert json.loads((data / "filter-shadow.json").read_text())["started"] == ""
    refusal = {"answers": [{"type": "refusal", "name": "relevant"}], "usage": {"input_tokens": 50}}
    assert "on hold" in trial.run(data, NOW, "k", wire.Holds(), lambda *a, **k: refusal, never)["outcome"]
