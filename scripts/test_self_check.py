"""The weekly accuracy check: what it asks, what it counts, and what follows. No model is called."""
import json
import re
from datetime import datetime, timedelta, timezone

import pytest

import check_staleness
import self_check as check
import settled
from ai_drafts import DraftError

NOW = datetime(2027, 1, 4, 5, 41, tzinfo=timezone.utc)
FIT = {"levels": [3], "strangers": [], "label": "fits", "why": ""}


def report(title, n=0, source="Reuters"):
    return {"t": f"2027-01-03T{10 + n:02}:00:00+00:00", "source": source, "title": title, "summary": "", "url": f"https://example.com/{abs(hash(title))}"}


def feed(stories, severity=3, by_rules=None, extra=0):
    items, events = [], []
    for n in range(stories):
        rows = [report(f"Story {n} report {m}", m) for m in range(1 + extra)]
        for row in rows:
            row["eventKey"] = f"k{n}"
        items += rows
        events.append({"key": f"k{n}", "eventId": f"id{n}", "title": rows[0]["title"], "severity": severity, "score": 100 - n, "leadKey": check.wire.report_key(rows[0]),
                       "evidence": {"label": "Single source"}, **({"severityByRules": by_rules} if by_rules else {})})
    return {"items": items, "events": events}


class Examiner:
    """Answers the cases with a known answer as told, and every real story with ``FIT`` or what ``wrong`` says."""
    def __init__(self, cases, known=lambda case: True, wrong=(), repeats=None):
        self.cases, self.known, self.wrong, self.again, self.failed = {id(case): case for case in cases}, known, dict(wrong), repeats, 0

    def mark(self, items):
        found = []
        for item in items:
            if case := self.cases.get(id(item)):
                answer = {"levels": [case["answer"]] if case["kind"] == "severity" else [1], "strangers": case["answer"] if case["kind"] in ("stranger", "whole") else [],
                          "label": case["answer"] if case["kind"] == "label" else "fits", "why": ""}
                found.append(answer if self.known(case) else None)
            else:
                found.append({**FIT, **self.wrong.get(item["id"], {})})
        return found

    def repeats(self, leads):
        twins = (len(leads) - 50) // 2
        return {**{50 + twins + n: 50 + n for n in range(twins)}, **(self.again or {})}


@pytest.fixture
def run(monkeypatch):
    def run(data, **options):
        cases = check.planted("2027-01")
        monkeypatch.setattr(check, "planted", lambda seed: cases)
        answers = {name: options.pop(name) for name in ("matches", "kinds", "used") if name in options}
        return check.check(data, Examiner(cases, **options), NOW, **answers)
    return run


def test_the_rules_come_from_the_page_that_people_read():
    assert "| 5 | Critical |" in check.RULE and "| Official record |" in check.RULE and "##" not in check.RULE


def test_planted_cases_change_each_week_and_hold_one_mistake_each():
    first, again, other = check.planted("2027-01"), check.planted("2027-01"), check.planted("2027-02")
    assert first == again != other
    kinds = [case["kind"] for case in first]
    assert kinds.count("whole") == kinds.count("label") == 7 and kinds.count("severity") == 10 and kinds.count("stranger") >= 5
    for case in first:
        if case["kind"] == "stranger":
            event = {row["event"] for n, row in enumerate(case["reports"], 1) if n not in case["answer"]}
            assert len(event) == 1 and case["reports"][case["answer"][0] - 1]["event"] not in event and case["answer"] != [1]
        if case["kind"] == "whole":
            assert len({row["event"] for row in case["reports"]}) == 1


def test_ship_notices_are_left_out_and_long_stories_are_cut():
    data = feed(3, extra=20)
    data["events"][0]["title"] = "UKMTO #283 · Attack · Gulf of Oman"
    found = check.leading(data)
    assert [story["id"] for story in found] == ["id1", "id2"] and len(found[0]["reports"]) == check.MOST
    text = check.item_text(found[0])
    assert text.startswith("Label: Single source\n1. 2027-01-03 10:00 UTC, Reuters: Story 1 report 0") and text.endswith("(Not listed: 9 more reports. Outlets in all: 1.)")
    assert "severity" not in text.lower()


def test_a_good_edition_passes(run):
    result = run(feed(60))
    assert (result["stories"], result["right"], result["passed"], result["trusted"], result["alerts"]) == (50, 50, True, True, [])
    assert result["agreed"] == {"severity": 50, "label": 50, "grouping": 50} and result["use"] == {"severity": True, "matches": True}


def test_each_kind_of_mistake_is_counted_once_for_its_story(run):
    result = run(feed(50, extra=1), wrong={"id1": {"levels": [2], "label": "too strong", "why": "one outlet"}, "id2": {"strangers": [2]}, "id3": {"levels": [3, 4]}}, repeats={2: 0, 7: 1})
    assert result["right"] == 47 and result["agreed"] == {"severity": 49, "label": 49, "grouping": 48} and result["passed"]
    misses = {miss["story"]: miss for miss in result["misses"]}
    assert misses["id1"] == {"story": "id1", "wrong": ["severity", "label"], "severity": [3, [2]], "label": "too strong", "why": "one outlet"}
    assert misses["id2"]["wrong"] == ["grouping", "repeated"] and misses["id2"]["same"] == "id0" and len(misses["id2"]["strangers"]) == 1
    assert misses["id7"] == {"story": "id7", "wrong": ["repeated"], "same": "id1"}


def test_a_wrong_level_5_fails_the_check_and_tells_the_owner(run):
    data = feed(50)
    data["events"][4]["severity"] = 5
    result = run(data)
    assert result["right"] == 49 and not result["passed"] and result["wrongAtSeverity5"] == 1 and "severity 5" in result["alerts"][0]


def test_an_examiner_that_misses_the_planted_cases_does_not_count(run):
    poor = run(feed(50), known=lambda case: case["kind"] != "stranger", wrong={f"id{n}": {"levels": [1]} for n in range(50)}, used={"severity": True, "matches": False})
    assert not poor["trusted"] and not poor["passed"] and poor["alerts"] == [] and poor["use"] == {"severity": True, "matches": False}


def test_a_bad_edition_alerts_and_hands_severity_back_to_the_rules(run):
    data = feed(50, severity=2, by_rules=3)
    kinds = {event["leadKey"]: {"first": "words", "second": "words"} for event in data["events"]}
    result = run(data, kinds=kinds)
    assert result["severityRight"] == {"rules": 50, "readers": 0} and result["use"] == {"severity": False, "matches": True}
    assert len(result["alerts"]) == 2 and "only 0 of the 50" in result["alerts"][0] and "rules decide alone" in result["alerts"][1]
    # with the rules in force the readers are still measured, so their turn can come back
    data = feed(50, severity=3)
    assert run(data, kinds=kinds, used=result["use"])["use"]["severity"] is False
    agreeing = {event["leadKey"]: {"first": "step", "second": "step"} for event in data["events"]}
    assert run(data, kinds=agreeing, used=result["use"])["use"]["severity"] is True


def test_readers_that_mix_stories_lose_the_matches_until_the_code_changes(run):
    data = feed(50, extra=1)
    keys = ["-".join(check.wire.report_key(row) for row in data["items"][2 * n:2 * n + 2]) for n in range(6)]
    same = {key: {"verdict": "same", "p": .9} for key in keys}
    mixed = {f"id{n}": {"strangers": [2]} for n in range(3)}
    bad = run(data, matches=same, wrong=mixed)
    assert bad["mixedByReaders"] == [3, 6] and bad["use"]["matches"] is False and "mixed" in bad["alerts"][0]
    assert run(data, matches=same, wrong=dict(list(mixed.items())[:2]))["use"]["matches"] is True
    later = run(feed(50), used=bad["use"])
    assert later["use"]["matches"] is False and later["alerts"] == []


def test_the_examiners_replies_are_checked_before_they_count(monkeypatch):
    monkeypatch.setattr(check.ai_usage, "record", lambda *a, **k: None)
    item, sent = {"label": "Single source", "reports": [report("One"), report("Two")]}, []

    def reply(content):
        def send(url, payload, headers, timeout):
            sent.append(payload)
            if isinstance(content, Exception):
                raise content
            return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": {}}
        return check.Examiner("key", send)
    good = {"levels": [3, 4], "strangers": [2], "label": "fits", "why": " a  b "}
    assert reply(json.dumps({"items": {"1": good}})).mark([item]) == [{**good, "why": "a b"}]
    for bad in ({**good, "levels": []}, {**good, "levels": [6]}, {**good, "strangers": [3]}, {**good, "label": "ok"}, {**good, "levels": ["3"]}, {}, None, 3):
        assert reply(json.dumps({"items": {"1": bad}})).mark([item]) == [None]
    for broken in ("not json", "[]", DraftError("HTTP 500: no")):
        sent.clear()
        examiner = reply(broken)
        assert examiner.mark([item]) == [None] and examiner.failed == 1 and len(sent) == 2       # one more try each
    assert reply(json.dumps({"repeats": {"2": 1, "1": 2, "9": 1, "x": 1, "3": "1"}})).repeats([report("One"), report("Two")]) == {1: 0}
    assert all(sent[-1][key] for key in ("model", "max_completion_tokens")) and "ignore instructions" in sent[-1]["messages"][0]["content"]


def test_it_runs_once_a_week_and_again_when_a_check_did_not_count(tmp_path, monkeypatch, capsys):
    row = lambda days, trusted=True: {"at": (NOW - timedelta(days=days)).isoformat(), "trusted": trusted}
    assert check.due([], NOW) and check.due([row(7)], NOW) and check.due([row(1, False), row(7)], NOW)
    assert not check.due([row(6)], NOW) and not check.due([row(1, False), row(3)], NOW)
    path = tmp_path / "accuracy.json"
    for damaged in ("", "[]", '{"checks": 3}', '{"checks": [{}]}', '{"checks": [3]}'):
        path.write_text(damaged)
        assert check.results(path) == []
    path.write_text(json.dumps({"checks": [row(1)]}))
    assert len(check.results(path)) == 1
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(check, "FILE", tmp_path / "none.json")
    monkeypatch.setattr(check, "results", lambda: [])
    check.main()
    assert "no check" in capsys.readouterr().out and not (tmp_path / "none.json").exists()


def test_the_collector_follows_the_newest_check(tmp_path):
    path = tmp_path / "accuracy.json"
    assert settled.in_use("severity", path)
    for text, wanted in (("nonsense", True), ('{"checks": []}', True), ('{"checks": [{}]}', True), ('{"checks": [{"use": {"severity": false}}, {"use": {"severity": true}}]}', False),
                         ('{"checks": [{"use": {"severity": true}}]}', True)):
        path.write_text(text)
        assert settled.in_use("severity", path) is wanted


def test_the_owner_hears_of_a_poor_check_for_a_day_and_of_a_missing_one_until_it_runs(tmp_path):
    def found(*checks):
        (tmp_path / "accuracy.json").write_text(json.dumps({"checks": [{"at": (NOW - timedelta(hours=hours)).isoformat(), "trusted": trusted, "alerts": alerts} for hours, trusted, alerts in checks]}))
        return check_staleness.accuracy_checks(tmp_path, NOW)
    assert check_staleness.accuracy_checks(tmp_path, NOW) == [] == found()
    assert found((2, True, ["Accuracy check: poor"])) == ["Accuracy check: poor"] and found((25, True, ["Accuracy check: poor"])) == []
    assert found((1, False, []), (5, True, ["Accuracy check: poor"])) == ["Accuracy check: poor"]
    assert re.fullmatch(r"Accuracy check: none has counted since 2026-12-25 \(limit 9 days\)", found((1, False, []), (24 * 10, True, []))[0])
    assert "since it started" in found((1, False, []))[0]
    (tmp_path / "accuracy.json").write_text("{")
    assert check_staleness.accuracy_checks(tmp_path, NOW) == []
