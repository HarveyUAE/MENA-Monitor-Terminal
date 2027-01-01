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
    def __init__(self, cases, known=lambda case: True, wrong=(), repeats=None, habit=None):
        self.cases, self.known, self.wrong, self.again, self.habit, self.failed = {id(case): case for case in cases}, known, dict(wrong), repeats, habit or {}, 0

    def mark_all(self, items):
        found = []
        for item in items:
            if case := self.cases.get(id(item)):
                answer = {"levels": [case["answer"]] if case["kind"] == "severity" else [1], "strangers": case["answer"] if case["kind"] in ("stranger", "whole") else [],
                          "label": case["answer"] if case["kind"].endswith("label") else "fits", "why": ""}
                found.append({**answer, **self.habit} if self.known(case) else None)
            else:
                found.append({**FIT, **self.wrong.get(item["id"], {}), **self.habit})
        return found

    def repeats(self, leads):
        twins = (len(leads) - 50) // 2
        if self.again == "all":
            return {n: 0 for n in range(1, len(leads))}
        return {**{50 + twins + n: 50 + n for n in range(twins)}, **(self.again or {})}


@pytest.fixture
def run(monkeypatch):
    def run(data, **options):
        cases = check.planted("2027-01")
        monkeypatch.setattr(check, "planted", lambda seed: cases)
        answers = {name: options.pop(name) for name in ("matches", "kinds", "past") if name in options}
        return check.check(data, Examiner(cases, **options), NOW, **answers)
    return run


def test_the_rules_come_from_the_page_that_people_read():
    assert "| 5 | Critical |" in check.RULE and "| Official record |" in check.RULE and "##" not in check.RULE


def test_planted_cases_change_each_week_and_hold_one_mistake_each():
    first, again, other = check.planted("2027-01"), check.planted("2027-01"), check.planted("2027-02")
    assert first == again != other
    kinds = [case["kind"] for case in first]
    assert kinds.count("whole") == kinds.count("strong label") == kinds.count("fitting label") == 7 and kinds.count("severity") == 11 and kinds.count("stranger") >= 5
    assert sum(case["kind"] == "severity" and case["answer"] == 5 for case in first) == 2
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
    # no alert when the readers have lowered it since the last edition, unless their severities are switched off
    lowered = {data["events"][4]["leadKey"]: {"first": "step", "second": "step"}}
    result = run(data, kinds=lowered)
    assert result["right"] == 49 and result["wrongAtSeverity5"] == 0 and result["alerts"] == []
    off = run(feed(50) | {"events": [event | {"severity": 5 if n == 4 else 3} for n, event in enumerate(data["events"])]},
              kinds=lowered | {event["leadKey"]: {"first": "words", "second": "words"} for event in data["events"][5:]})
    assert off["use"]["severity"] is False and off["wrongAtSeverity5"] == 1 and not off["passed"]


def counted(joined=(0, 0), **use):
    return {"at": "2026-12-28T05:41:00+00:00", "trusted": True, "mixedByReaders": list(joined), "use": {"severity": True, "matches": True, **use}}


@pytest.mark.parametrize("options", [
    {"known": lambda case: case["kind"] != "stranger"}, {"habit": {"label": "too strong"}}, {"habit": {"label": "fits"}}, {"habit": {"levels": [2, 4]}}, {"habit": {"levels": [3]}},
    {"habit": {"strangers": []}}, {"habit": {"strangers": [1, 2]}}, {"repeats": "all"}])
def test_an_examiner_with_a_habit_does_not_count(run, options):
    poor = run(feed(50, severity=2, extra=1), past=[counted(matches=False)], **options)
    assert not poor["trusted"] and not poor["passed"] and poor["alerts"] == [] and poor["use"] == {"severity": True, "matches": False}


def test_a_check_with_gaps_does_not_count(run):
    short = run(feed(49))
    assert not short["complete"] and not short["trusted"] and not short["passed"]


def test_a_bad_edition_alerts_and_hands_severity_back_to_the_rules(run):
    data = feed(50, severity=2, by_rules=3)
    kinds = {event["leadKey"]: {"first": "words", "second": "words"} for event in data["events"]}
    result = run(data, kinds=kinds)
    assert result["severityRight"] == {"rules": 50, "readers": 0} and result["use"] == {"severity": False, "matches": True}
    assert len(result["alerts"]) == 2 and "nothing wrong with only 0 of the 50" in result["alerts"][0] and "rules decide alone" in result["alerts"][1]
    # with the rules in force the readers are still measured, so their turn can come back
    data = feed(50, severity=3)
    assert run(data, kinds=kinds, past=[result])["use"]["severity"] is False
    agreeing = {event["leadKey"]: {"first": "step", "second": "step"} for event in data["events"]}
    assert run(data, kinds=agreeing, past=[result])["use"]["severity"] is True


def test_readers_that_keep_mixing_stories_lose_the_matches_for_some_weeks(run):
    data = feed(50, extra=2)
    names = [check.wire.report_key(row) for row in data["items"]]
    same = {f"{names[3 * n]}-{names[3 * n + 1]}": {"verdict": "same", "p": .9} for n in range(8)}
    theirs, rules = {f"id{n}": {"strangers": [3]} for n in range(8)}, {f"id{n}": {"strangers": [2]} for n in range(8)}     # the newest report comes second
    bad = run(data, matches=same, wrong=theirs)
    assert bad["mixedByReaders"] == [8, 8] and bad["use"]["matches"] is True, "one check holds too few to judge"
    assert run(data, matches=same, wrong=rules, past=[counted((8, 8))] * 3)["mixedByReaders"] == [0, 8], "a report that the rules put there is not the readers' mistake"
    off = run(data, matches=same, wrong=theirs, past=[bad, counted((1, 8))])
    assert off["use"]["matches"] is False and "mixed" in off["alerts"][0]
    past, states = [off, bad, counted((1, 8))], []
    for _ in range(4):      # with the matches off no story is joined, and the bad checks go out of the count
        past.insert(0, run(feed(50), past=past))
        states.append((past[0]["use"]["matches"], past[0]["alerts"]))
    assert states[0] == (False, []) and states[-1] == (True, [])
    assert run(data, matches=same, wrong=dict(list(theirs.items())[:2]), past=[counted((2, 8))] * 3)["use"]["matches"] is True, "the rate that was seen in tests"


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


def test_an_unusable_answer_gets_a_second_try_and_time_runs_out(monkeypatch):
    examiner, asked = check.Examiner("key"), []
    monkeypatch.setattr(examiner, "mark", lambda items: asked.append(list(items)) or setattr(examiner, "failed", len(asked) == 1) or [
        None if item == "b" and len(asked) == 1 else item.upper() for item in items])
    examiner.failed = 0
    assert examiner.mark_all(["a", "b", "c"]) == ["A", "B", "C"] and asked[1] == ["b"] and examiner.failed == 0
    late = check.Examiner("key", None)
    late.end = 0
    assert late.repeats([report("One")]) == {} and late.failed == 1


def test_it_runs_once_a_week_and_the_next_day_when_a_check_did_not_count(tmp_path, monkeypatch, capsys):
    row = lambda hours, trusted=True: {**counted(), "at": (NOW - timedelta(hours=hours)).isoformat(), "trusted": trusted}
    assert check.due([], NOW) and check.due([row(7 * 24)], NOW) and check.due([row(24, False), row(7 * 24)], NOW)
    assert not check.due([row(6 * 24)], NOW) and not check.due([row(24, False), row(72)], NOW) and not check.due([row(12, False)], NOW)
    path = tmp_path / "accuracy.json"
    for damaged in ("", "[]", '{"checks": 3}', '{"checks": [{}]}', '{"checks": [3]}', json.dumps({"checks": [{"at": NOW.isoformat(), "trusted": True}]})):
        path.write_text(damaged)
        assert check.results(path) == []
    monkeypatch.setattr(check, "FILE", path)
    monkeypatch.setattr(check, "due", lambda past, now: True)
    monkeypatch.setattr(check, "results", lambda read=check.results: read(path))
    monkeypatch.setattr(check.ai_usage, "over_limit", lambda: "")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    path.write_text(json.dumps({"checks": []}))
    check.main()
    assert "no check" in capsys.readouterr().out and json.loads(path.read_text()) == {"checks": []}
    # thirty days of checks that don't count push out old ones, but never the last one that counts
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    path.write_text(json.dumps({"checks": [row(24 * n, False) for n in range(1, 31)] + [row(24 * 31), row(24 * 38)]}))
    monkeypatch.setattr(check, "check", lambda *a: {**row(0, False), "complete": False, "misses": []})
    check.main()
    saved = json.loads(path.read_text())
    assert len(saved["checks"]) == check.KEEP + 1 and saved["checks"][-1]["trusted"] and saved["since"] == check.SINCE and "did not answer everything" in capsys.readouterr().out


def test_the_collector_follows_the_newest_check(tmp_path):
    path = tmp_path / "accuracy.json"
    assert settled.in_use("severity", path)
    for text, wanted in (("nonsense", True), ('{"checks": []}', True), ('{"checks": [{}]}', True), ('{"checks": [{"use": {"severity": false}}, {"use": {"severity": true}}]}', False),
                         ('{"checks": [{"use": {"severity": true}}]}', True)):
        path.write_text(text)
        assert settled.in_use("severity", path) is wanted


def test_the_owner_hears_once_of_a_poor_check_and_of_missing_ones_until_one_counts(tmp_path):
    def found(*checks, since="2027-01-01"):
        (tmp_path / "accuracy.json").write_text(json.dumps({"since": since, "checks": [
            {"at": (NOW - timedelta(hours=hours)).isoformat(), "trusted": trusted, "alerts": alerts} for hours, trusted, alerts in checks]}))
        return check_staleness.accuracy_checks(tmp_path, NOW)
    assert check_staleness.accuracy_checks(tmp_path, NOW) == [] == found()
    poor = ["Accuracy check: poor"]
    assert found((2, True, poor)) == poor == found((1, False, []), (5, True, poor)) and found((23.1, True, poor)) == []
    assert check_staleness.ONCE < check_staleness.REMIND
    assert found((1, False, []), (24 * 10, True, [])) == ["Accuracy check: none has counted since 2026-12-25 (limit 9 days)"]
    assert found((1, False, []), since="2026-12-20") == ["Accuracy check: none has counted since 2026-12-20 (limit 9 days)"] == found(since="2026-12-20")
    for damaged in ("{", "[]", '{"since": 3, "checks": []}'):
        (tmp_path / "accuracy.json").write_text(damaged)
        assert check_staleness.accuracy_checks(tmp_path, NOW) == []
