"""Offline integration tests. No network, no developer credentials."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import ai_usage
import news_shadow as shadow
import news_trial_budget as budget
from fetch_feeds import Holds, title_key

NOW = datetime(2026, 12, 26, 18, 10, tzinfo=timezone.utc)


def row(i, title="Port closes after storm"):
    return dict(sourceId=str(i), t=(NOW - timedelta(minutes=100-i)).isoformat(),
                url=f"https://example.org/{i}", title=title, severity=4, eventKey="port")


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_DAILY_USD", "3")
    monkeypatch.setenv("NEWS_SHADOW_DAILY_USD", "0.36")
    (tmp_path / "ai-usage").mkdir()
    for f in ("ai-usage/news_shadow.json", "news-shadow.json"):
        pristine = ({"version": 1, "days": {}, "totalMicro": 0} if "ai-usage" in f
                    else {"version": 1, "cache": {}, "history": []})
        (tmp_path / f).write_text(json.dumps(pristine))
    feed = {"updated": NOW.isoformat(), "items": [row(0), row(1, "Port reopens"), row(2, "Port reopens again")]}
    (tmp_path / "feed.json").write_text(json.dumps(feed))
    return tmp_path


def fake(url, payload, headers, timeout):
    usage = {"prompt_tokens": 100, "total_tokens": 100}
    if payload["model"] == budget.EMBED:
        return {"usage": usage, "data": [{"index": i, "embedding": [0.1] * shadow.DIMS}
                                          for i in reversed(range(len(payload["input"])))]}
    usage["total_tokens"] += 75
    items = json.loads(payload["messages"][1]["content"])
    rows = []
    for r in items:
        parent = 0 if r["earlier"] else -1
        rows.append([r["i"], parent, "change" if parent == 0 else "new",
                     "reported", "Port", "invented", "", ""])
    return {"usage": usage, "choices": [{"message": {"content": json.dumps({"rows": rows})}}]}


def test_reserve_run_settle_and_skip(data):
    original = (data / "feed.json").read_bytes()
    def run(mode, now=NOW):
        return shadow.run(data, now, "job", mode, "fake", Holds(), fake)
    assert run("plan")["eligible"] == 3
    with pytest.raises(ValueError):
        run("run")
    assert run("reserve")["reserved"]
    assert ai_usage.spent(data / "ai-usage", "2026-12-26") == .03
    assert not run("reserve")["reserved"]
    out = run("run")
    assert out["classified"] == 3 and out["calls"] == 2
    assert out["microUSD"] == 2 + 48
    assert ai_usage.spent(data / "ai-usage", "2026-12-26") == .00005
    with pytest.raises(ValueError):
        run("run")
    assert not run("reserve", NOW + timedelta(hours=2))["reserved"]
    text = (data / "news-shadow.json").read_text()
    assert "invented" not in text and "Port" not in text and "example.org" not in text
    cache = json.loads(text)["cache"]
    assert cache["1"]["result"]["spans"] == {"actor": [0, 4]}
    assert (data / "feed.json").read_bytes() == original


def test_cost_limits_and_outage(data, monkeypatch):
    folder = data / "ai-usage"
    ledger = {"days": {}, "totalMicro": 0}
    monkeypatch.setenv("NEWS_SHADOW_DAILY_USD", "0")
    assert not budget.reserve(ledger, NOW, folder, "x")
    monkeypatch.setenv("NEWS_SHADOW_DAILY_USD", "100")
    monkeypatch.setenv("AI_DAILY_USD", ".10")
    (folder / "facts.json").write_text(json.dumps({"days": {"2026-12-26": {
        "test|openai/gpt-6-luna|openai": {"in": 500000}}}}))
    assert not budget.reserve(ledger, NOW, folder, "x")
    monkeypatch.setenv("AI_DAILY_USD", "3")
    assert budget.reserve(ledger, NOW, folder, "x")
    assert not budget.reserve(ledger, NOW + timedelta(days=14), folder, "y")
    assert not budget.reserve(ledger, budget.SUNSET, folder, "y")
    calls = []
    def timeout(*args, **kwargs):
        calls.append(1)
        raise TimeoutError("never log model content or keys")
    shadow.run(data, NOW, "job", "reserve", "", Holds())
    out = shadow.run(data, NOW, "job", "run", "fake", Holds(), timeout)
    assert len(calls) == 1 and 0 < out["microUSD"] <= budget.SLOT
    assert out["outcome"] == "provider or usage unavailable"
    assert out["classified"] == 0


def test_slot_and_hard_maximum(data):
    calls = []
    def no_call(*args, **kwargs):
        calls.append(1)
    meter = budget.Meter("fake", budget.period(NOW), no_call, lambda: NOW)
    with pytest.raises(budget.StopTrial):
        meter.call({"model": budget.REVIEW, "max_completion_tokens": 6001, "messages": []})
    assert calls == []
    ledger = {"days": {}, "totalMicro": 0}
    for i in range(168):
        assert budget.reserve(ledger, NOW + timedelta(hours=2*i), data / "ai-usage", str(i))
    assert ledger["totalMicro"] == 5_040_000


def test_filter_and_revision(data):
    f = json.loads((data / "feed.json").read_text())
    f["heldTitleKeys"] = [title_key(f["items"][0]["title"])]
    assert "0" not in shadow.eligible(f, Holds(), NOW)
    assert not shadow.eligible(f, Holds({"https://example.org/1"}), NOW)
    assert not shadow.eligible(f, Holds(), NOW + timedelta(hours=4))
    f["coverage"] = {"servedStale": True}
    assert not shadow.eligible(f, Holds(), NOW)
    rows = {"0": row(0), "1": row(1)}
    cache = shadow.prepare(rows, {})
    cache["1"].update(result={"parent": "0"}, parentRev=cache["0"]["rev"])
    rows["0"]["title"] = "Correction to port closure"
    assert "result" not in shadow.prepare(rows, cache)["1"]


def test_invalid_parent_cannot_attach_to_another_event():
    def spoof(url, payload, headers, timeout):
        r = fake(url, payload, headers, timeout)
        r["choices"][0]["message"]["content"] = '{"rows":[[0,4,"repeat","reported","","","",""]]}'
        return r
    meter = budget.Meter("fake", budget.period(NOW), spoof, lambda: NOW)
    assert not shadow.classify(["0"], {"0": row(0)}, {"0": []}, meter, budget.ROUTINE)


def test_independent_review_bounded():
    rows = {str(i): row(i) for i in range(12)}
    cache = shadow.prepare(rows, {})
    requests = []
    def different(url, payload, headers, timeout):
        answer = fake(url, payload, headers, timeout)
        if payload["model"] == budget.ROUTINE:
            content = answer["choices"][0]["message"]
            content["content"] = content["content"].replace('0, "change"', '-1, "unclear"')
        if payload["model"] == budget.REVIEW:
            requests.append(len(json.loads(payload["messages"][1]["content"])))
        return answer
    shadow.process(rows, cache, budget.Meter("fake", budget.period(NOW), different, lambda: NOW))
    assert requests == [4]
    assert sum("review" in e["result"] for e in cache.values()) == 4


def test_timing_and_review_context_invalidate_only_dependent_decisions():
    rows = {str(i): row(i) for i in range(3)}
    cache = shadow.prepare(rows, {})
    cache["1"].update(result={"parent": "", "relation": "new"})
    cache["2"].update(result={"parent": "0", "reviewParent": "1", "review": "repeat"},
                      parentRev=cache["0"]["rev"], reviewRev=cache["1"]["rev"])
    rows["1"]["t"] = NOW.isoformat()
    updated = shadow.prepare(rows, cache)
    assert "result" not in updated["1"]
    assert updated["2"]["result"] == {"parent": "0"}
