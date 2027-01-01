"""The method in docs/SETTLING.md: rules first, two readers apart, and the careful default when they disagree."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import fetch_feeds as f
import measure_settling
import second_readers
import settle_severity
import settle_sources
import settle_stories
import settled
from ai_drafts import DraftError

NOW = datetime(2027, 1, 1, 12, tzinfo=timezone.utc)


def row(n, title, source="Reuters", hour=9, **more):
    return {"url": f"https://example.org/{n}", "title": title, "source": source, "t": f"2027-01-01T{hour:02}:00:00Z", "summary": "", "theatre": "gulf",
            "tag": "Conflict", "label": "", "grade": "B2", "countries": [], "entities": [], **more}


def key(a, b):
    return settle_stories.key_of(row(a, ""), row(b, ""))


NAMES = list("abcdef")


def same(pair, p=.9):
    return {pair: {"verdict": "same", "p": p}}


# ---------- applying the answers ----------

def test_two_stories_join_when_the_readers_say_so():
    assert settled.stories([[0, 1], [2], [3]], NAMES, same("b-c")) == [[0, 1, 2], [3]]


def test_no_answer_and_an_open_answer_change_nothing():
    assert settled.stories([[0], [1]], NAMES, {}) == [[0], [1]]
    assert settled.stories([[0], [1]], NAMES, {"a-b": {"verdict": "open", "p": .6}}) == [[0], [1]]


def test_reports_told_apart_keep_their_stories_apart():
    answers = same("a-c") | {"b-d": {"verdict": "different", "p": .1}}
    assert settled.stories([[0, 1], [2, 3]], NAMES, answers) == [[0, 1], [2, 3]]


def test_the_surest_match_goes_first():
    answers = same("a-b", .6) | same("b-c", .95) | {"a-c": {"verdict": "different", "p": .1}}
    assert settled.stories([[0], [1], [2]], NAMES, answers) == [[0], [1, 2]]


def test_nothing_joins_that_the_rules_know_to_be_apart():
    assert settled.stories([[0], [1]], NAMES, same("a-b"), lambda left, right: True) == [[0], [1]]


def test_a_report_leaves_the_story_it_does_not_belong_to():
    answers = {"a-c": {"verdict": "different", "p": .1, "leaves": "c"}}
    assert settled.stories([[0, 1, 2]], NAMES, answers) == [[0, 1], [2]]
    assert settled.stories([[0, 1], [2]], NAMES, answers) == [[0, 1], [2]]      # it was never there


def test_answers_about_reports_that_are_gone_are_ignored():
    assert settled.stories([[0], [1]], NAMES, same("a-z") | same("y-z")) == [[0], [1]]


@pytest.mark.parametrize("rules, first, second, level", [
    (4, "words", "words", 2),           # talk of a strike is no strike
    (4, "words", "violence", 3),        # the middle one
    (3, "words", "key_target", 3),
    (4, "words", None, 4),              # not settled yet
    (3, None, None, 3),
    (4, "key_target", None, 4),         # the first reader agrees: the second can change nothing
    (4, "critical", "critical", 5), (5, "critical", "key_target", 4), (5, "critical", "words", 4), (5, "words", "violence", 3),     # level 5 needs both
])
def test_severity_is_the_middle_of_three(rules, first, second, level):
    assert settled.severity(rules, {"first": first, "second": second}) == level


def test_severity_without_an_answer():
    assert settled.severity(4, None) == 4


def test_the_collector_applies_both_kinds_of_answer():
    rows = [row(1, "Blast reported near Basra airport"), row(2, "Explosion heard in southern Iraq city", "AFP"),
            row(3, "Trump weighs new strikes on Iran bases", "AP News")]
    plain = f.enrich([dict(r) for r in rows], NOW)
    lead = next(e for e in plain if "Trump" in e["title"])
    found = f.enrich(rows, NOW, matches={key(1, 2): {"verdict": "same", "p": .9}}, kinds={f.report_key(row(3, "")): {"first": "words", "second": "words"}})
    assert len(plain) == 3 and "severityByRules" not in lead
    assert rows[0]["eventKey"] == rows[1]["eventKey"] != rows[2]["eventKey"]
    event = next(e for e in found if "Trump" in e["title"])
    assert lead["severity"] > 2 == event["severity"] and event["severityByRules"] == lead["severity"] and event["leadKey"] == f.report_key(row(3, ""))


def test_the_collector_counts_the_reports_that_the_readers_settled():
    """"Britain evacuates embassy staff" tells of the diplomats, though it shares hardly a word with the headline, and the search doesn't tell of the two more."""
    def edition(tells):
        rows = [row(1, "UK withdraws diplomats from Iran", "Haaretz"), row(2, "Britain evacuates embassy staff from Tehran", "AFP"),
                row(3, "UK diplomats in Iran told to leave as search for sailors goes on", "AP News")]
        together = {key(1, 2): {"verdict": "same", "p": .9}, key(1, 3): {"verdict": "same", "p": .9}}
        event, = f.enrich(rows, NOW, matches=together, tells=tells)
        return event, {r["source"]: r.get("claimRole") for r in rows}
    name = lambda n: f"{f.report_key(row(1, ''))}-{f.report_key(row(n, ''))}"
    event, roles = edition({})
    assert event["leadKey"] == f.report_key(row(1, "")) and roles == {"Haaretz": None, "AFP": "related", "AP News": None}
    event, roles = edition({name(2): {"verdict": "tells"}, name(3): {"verdict": "other"}, name(1): {"verdict": "other"}})
    assert roles == {"Haaretz": None, "AFP": None, "AP News": "related"} and event["evidence"]["independentCount"] == 2
    assert edition({name(2): {"verdict": "open"}, name(3): {"verdict": "open"}})[1] == {"Haaretz": None, "AFP": "related", "AP News": None}


def test_a_story_past_the_events_limit_keeps_its_settled_severity():
    """The News page goes by the reports of a story that has no event, so a settled "words" came back there as Critical on 1 January."""
    rows = [row(1, "Iran closes the Strait of Hormuz in AI-made video"), row(2, "Hormuz video: Iran closes the strait in AI-made clip", "AFP")]
    plain = [dict(r) for r in rows]
    f.enrich(plain, NOW, matches={key(1, 2): {"verdict": "same", "p": .9}})
    event, = f.enrich(rows, NOW, matches={key(1, 2): {"verdict": "same", "p": .9}},
                      kinds={f.report_key(r): {"first": "words", "second": "words"} for r in rows})
    assert max(r["severity"] for r in plain) >= 4 and not any("storySeverity" in r for r in plain)
    assert event["severity"] == 2 and [r["storySeverity"] for r in rows] == [2, 2]
    assert [r["severity"] for r in rows] == [r["severity"] for r in plain], "the risk levels go by each report's own level"


def test_words_that_three_newsrooms_report_stay_in_the_news():
    rows = [row(1, "Trump weighs new strikes on Iran", "Reuters", 3), row(2, "Trump is weighing fresh strikes on Iran", "Bloomberg", 4),
            row(3, "US President Trump weighs resuming strikes on Iran", "AP News", 5)]
    words = {f.report_key(r): {"first": "words", "second": "words"} for r in rows}
    wide, = f.enrich([dict(r) for r in rows], NOW, kinds=words)
    one, = f.enrich([dict(rows[0])], NOW, kinds=words)
    plain, = f.enrich([dict(r) for r in rows], NOW)
    assert plain["severity"] >= 3 and "prominent" not in plain
    assert wide["severity"] == one["severity"] == 2 and wide["prominent"] is True and "prominent" not in one
    assert one["score"] < wide["score"] <= plain["score"]
    crash = [row(n, title, source, n) for n, (title, source) in enumerate((("Bus crash kills 23 in Oman", "Reuters"), ("23 die as bus overturns in Oman", "AFP"),
                                                                            ("Oman bus crash leaves 23 dead", "AP News")), 4)]
    assert all("prominent" not in event for event in f.enrich(crash, NOW))
    wide, = f.enrich([dict(r) for r in rows], NOW, kinds={name: {"first": "accident", "second": "accident"} for name in words})
    assert wide["severity"] == 2 and "prominent" not in wide


MATCH, KIND_ROW, TELLS = {"verdict": "same", "p": .9}, {"first": "words", "second": None}, {"verdict": "tells", "p": .9}


@pytest.mark.parametrize("read, key, good, bad", [
    (settled.matches, "a-b", MATCH, [{}, 3, None, KIND_ROW, {"verdict": "same"}, {**MATCH, "p": "high"}, {**MATCH, "p": None}, {**MATCH, "verdict": ["same"]},
                                     {**MATCH, "leaves": 4}, {**MATCH, "at": 5}]),
    (settled.sources, "a-b", TELLS, [{}, 3, None, MATCH, {"verdict": ["tells"]}, {**TELLS, "at": 5}]),
    (settled.kinds, "a", KIND_ROW, [{}, 3, None, MATCH, {"first": ["words"]}, {"first": "words", "second": "no such row"}, {**KIND_ROW, "at": 5}])])
def test_a_damaged_file_or_row_holds_no_answers(tmp_path, read, key, good, bad):
    path = tmp_path / "answers.json"
    assert read(path) == {}
    for text in ("{", "[]", '{"answers": [1]}', "3"):
        path.write_text(text)
        assert read(path) == {}
    for row_ in bad:
        settled.save(path, "about", {key: row_, key + key: good} if read is settled.kinds else {key: row_, "c-d": good})
        assert list(read(path).values()) == [good]
    settled.save(path, "about", {key: good})
    assert read(path) == {key: good} and json.loads(path.read_text())["about"] == "about"
    settled.save(path, "about", {})
    assert read(path) == {}


def test_a_match_needs_two_reports(tmp_path):
    settled.save(tmp_path / "answers.json", "about", {"a": MATCH, "a-b-c": MATCH})
    assert settled.matches(tmp_path / "answers.json") == {}


# ---------- asking ----------

class Fake:
    """Readers with fixed answers. ``seen`` holds every text they were given."""
    def __init__(self, first, second=()):
        self.answers, self.words, self.seen = list(first), list(second), []

    def first(self, texts, questions, task):
        self.seen += texts
        return [self.answers.pop(0) for _ in texts]

    def second(self, texts, rule, answers, task):
        self.seen += texts
        return [self.words.pop(0) for _ in texts]


def question(ask="join"):
    return {"ask": ask, "key": "a-b", "a": [row(1, "One")], "b": [row(2, "Two")], **({"leaves": "b"} if ask == "leave" else {})}


@pytest.mark.parametrize("ask, one, two, relation, said, verdict", [
    ("join", .9, .8, None, "same", "same"), ("join", .9, .8, None, "different", "open"), ("join", .9, .8, None, "unclear", "open"),
    ("join", .9, .3, None, None, "open"),               # only in one order: in doubt, so not asked further
    ("join", .3, None, None, None, "open"), ("join", .1, None, None, None, "different"),
    ("leave", .1, .2, "another_instance", "different", "different"), ("leave", .1, .2, "another_instance", "unclear", "different"),
    ("leave", .1, .2, "another_instance", "same", "open"), ("leave", .1, .7, "another_instance", None, "open"),
    ("leave", .3, None, "reaction", None, "open"), ("leave", .6, None, "same_event", None, "open"),
])
def test_a_story_changes_only_when_both_readers_agree(ask, one, two, relation, said, verdict):
    readers = Fake([{"same": one, "relation": relation}] + [{"same": two}] * (two is not None), [said] if said else [])
    found = settle_stories.ask([question(ask)], readers)["a-b"]
    assert found["verdict"] == verdict and not readers.words and not readers.answers        # and nothing is asked that is not needed
    assert found.get("leaves") == ("b" if said and ask == "leave" and verdict == "different" else None)
    assert readers.seen[0].index("One") < readers.seen[0].index("Two") and (two is None or readers.seen[1].index("Two") < readers.seen[1].index("One"))


def test_an_unanswered_question_is_asked_again_next_time():
    assert settle_stories.ask([question()], Fake([None])) == {} == settle_stories.ask([question()], Fake([{"same": .9}, None]))
    assert settle_stories.ask([question()], Fake([{"same": .9, "relation": "same_event"}, {"same": .9}], [None])) == {}


def edition(*rows):
    rows = [dict(r) for r in rows]
    f.enrich(rows, NOW)
    return rows


NEAR = (row(1, "Israel approves thousands of new settlement homes, as Eisenkot signals continuity"),
        row(2, "Eisenkot government approves settlement units in the occupied West Bank", "AFP", 12))


def test_only_matches_near_the_line_are_in_doubt_and_each_once():
    rows = edition(*NEAR, row(3, "Central Bank of Egypt holds interest rates", "Zawya"), row(4, "UKMTO #290 · Attack · Gulf of Oman", "UKMTO"))
    found = settle_stories.doubts(rows, {})
    assert [doubt["ask"] for doubt in found] == ["join"]
    for doubt in found:
        assert not {"Central Bank of Egypt holds interest rates", "UKMTO #290 · Attack · Gulf of Oman"} & {r["title"] for r in doubt["a"] + doubt["b"]}
    assert settle_stories.doubts(rows, {doubt["key"]: {"verdict": "open"} for doubt in found}) == []
    assert settle_stories.doubts(rows, {}, {rows[0]["eventKey"]}) == found and settle_stories.doubts(rows, {}, {"another"}) == []     # not ranked, not asked


def test_what_the_readers_see_holds_no_verdict_of_the_rules():
    text = settle_stories.pair([NEAR[0]], [NEAR[1]])
    assert text.startswith("STORY A\n- 2027-01-01 09:00 UTC, Reuters: Israel approves") and "STORY B\n- 2027-01-01 12:00 UTC, AFP: Eisenkot government" in text
    assert "score" not in text and "severity" not in text.lower()


def feed(severity=4, **event):
    lead = row(7, "Trump weighs new strikes on Iran") | {"eventKey": "k"}
    twin = row(8, lead["title"], "AFP") | {"eventKey": "k"}       # another outlet under the same headline
    return {"items": [twin, lead], "events": [{"key": "k", "leadKey": f.report_key(lead), "title": lead["title"], "severity": severity, "score": 1, **event}]}


def test_severity_asks_the_second_reader_only_when_it_can_matter():
    name = f.report_key(row(7, ""))
    todo = settle_severity.questions(feed(), {})
    assert [q["key"] for q in todo] == [name]
    assert settle_severity.ask(todo, Fake([{"kind": "words"}], ["words"])) == {name: {"first": "words", "second": "words"}}
    assert settle_severity.ask(settle_severity.questions(feed(2), {}), Fake([{"kind": "words"}])) == {name: {"first": "words"}}
    assert settle_severity.ask(settle_severity.questions(feed(), {}), Fake([None])) == {}


def test_severity_goes_on_where_it_stopped_and_then_rests():
    name = f.report_key(row(7, ""))
    waiting = {name: {"first": "words"}}
    todo = settle_severity.questions(feed(), waiting)
    assert settle_severity.ask(todo, Fake([], ["words"])) == {name: {"first": "words", "second": "words"}}
    done = {name: {"first": "words", "second": "words"}}
    assert settle_severity.questions(feed(2, severityByRules=4), done) == []
    assert settle_severity.questions(feed(2), waiting) == []


def labelled(*others, **event):
    lead = row(1, "UK withdraws diplomats from Iran", "Haaretz") | {"eventKey": "k"}
    return {"items": [lead, *(r | {"eventKey": "k"} for r in others)],
            "events": [{"key": "k", "leadKey": f.report_key(lead), "title": lead["title"], "severity": 3, "score": 1, "evidence": {}, **event}]}


def test_only_reports_that_could_count_are_asked_about():
    far, near = row(2, "Britain evacuates embassy staff from Tehran", "AFP"), row(3, "UK withdraws its diplomats from Iran as talks fail", "AP News")
    feed = labelled(far, near, row(4, "London pulls out envoys", "Haaretz"), row(5, "British spies flee", "IRNA", label="state"))
    todo = settle_sources.questions(feed, {})
    assert [(q["key"], q["rules"]) for q in todo] == [(f"{f.report_key(row(1, ''))}-{f.report_key(far)}", False)]     # the near one repeats the headline
    assert todo[0]["text"].startswith("HEADLINE\nUK withdraws diplomats from Iran\n\nREPORT\nBritain evacuates") and "related" not in todo[0]["text"]
    assert todo[0]["top"] and not any(q["top"] for q in settle_sources.questions({**feed, "events": [{"key": str(n), "score": 9} for n in range(10)] + feed["events"]}, {}))
    assert settle_sources.questions(feed, {todo[0]["key"]: {"verdict": "open"}}) == [] == settle_sources.questions(labelled(far, evidence={"official": True}), {})


@pytest.mark.parametrize("rules, p, said, verdict", [
    (False, .9, "yes", "tells"), (False, .9, "no", "open"), (False, .9, "unclear", "open"), (False, .6, None, "open"), (False, .1, None, "open"),
    (True, .1, "no", "other"), (True, .1, "yes", "open"), (True, .1, "unclear", "open"), (True, .4, None, "open"), (True, .9, None, "open"),
])
def test_a_report_counts_differently_only_when_both_readers_say_so(rules, p, said, verdict):
    readers = Fake([{"tells": p}], [said] if said else [])
    assert settle_sources.ask([{"key": "a-b", "rules": rules, "text": "?"}], readers) == {"a-b": {"p": p, "verdict": verdict}} and not readers.words
    assert settle_sources.ask([{"key": "a-b", "rules": rules, "text": "?"}], Fake([None])) == {}
    if said:
        assert settle_sources.ask([{"key": "a-b", "rules": rules, "text": "?"}], Fake([{"tells": p}], [None])) == {}       # asked again next time


def test_every_row_of_the_table_has_a_level():
    assert list(settle_severity.ROWS) == list(settled.LEVELS)


# ---------- the readers themselves ----------

@pytest.fixture
def ledger(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    monkeypatch.setattr("sys.argv", ["settle_stories.py"])
    return lambda: json.loads((tmp_path / "settle_stories.json").read_text())["days"]


QUESTION = {"type": "predicate", "name": "same", "instructions": "?"}
CHOICE = {"type": "choice", "name": "kind", "instructions": "?", "choices": [{"value": "words"}]}


@pytest.mark.parametrize("answers, expected", [
    ([{"name": "same", "probability": .25}], {"same": .25}),
    ([{"name": "same", "type": "refusal"}], None), ([{"name": "same", "probability": 7}], None), ([{"name": "same", "probability": True}], None), ([], None)])
def test_the_first_reader(ledger, answers, expected):
    readers = second_readers.Readers("key", lambda url, payload, headers, timeout: {"answers": answers, "usage": {"input_tokens": 50}})
    assert readers.first(["text"], [QUESTION], "match") == [expected]
    [[name, used]] = [*ledger().values()][0].items()
    assert name == "match|openai/gpt-6-luna|openai" and used == {"calls": 1, "in": 50, "out": 0}     # billed even when it can't be used


def test_a_choice_has_to_be_one_of_the_rows(ledger):
    say = lambda value: second_readers.Readers("key", lambda *a, **k: {"answers": [{"name": "kind", "choice": value}], "usage": {"input_tokens": 5}})
    assert say("words").first(["text"], [CHOICE], "severity") == [{"kind": "words"}] and say("nonsense").first(["text"], [CHOICE], "severity") == [None]


@pytest.mark.parametrize("content, expected", [
    ('{"answers": {"1": "same", "2": "different"}}', ["same", "different"]), ('{"answers": {"1": "same", "2": "maybe"}}', ["same", None]),
    ('{"answers": ["same"]}', [None, None]), ("no json", [None, None])])
def test_the_second_reader(ledger, content, expected):
    asked = []

    def send(url, payload, headers, timeout):
        asked.append(payload)
        return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 9, "total_tokens": 12}}
    assert second_readers.Readers("key", send).second(["one", "two"], "rule", ("same", "different"), "match") == expected
    assert "ITEM 1\none" in asked[0]["messages"][1]["content"] and "ITEM 2\ntwo" in asked[0]["messages"][1]["content"]
    assert [*ledger().values()][0] == {"match|openai/gpt-6.1-terra|openai-flex": {"calls": 1, "in": 9, "out": 3}}


def test_an_outage_ends_the_run_early(ledger):
    calls = []

    def send(*args, **kwargs):
        calls.append(1)
        raise DraftError("HTTP 500: no")
    readers = second_readers.Readers("key", send)
    assert readers.first(["text"] * 100, [QUESTION], "match") == [None] * 100
    assert readers.why.stop and len(calls) < 100 and readers.why.last == "HTTP 500"


def test_a_run_stops_in_time_and_counts_unusable_replies(ledger, monkeypatch):
    monkeypatch.setenv("AI_BUDGET_SECONDS", "0")
    late = second_readers.Readers("key", lambda *args, **kwargs: pytest.fail("asked after the time was up"))
    assert late.first(["text"], [QUESTION], "match") == [None] == late.second(["text"], "rule", ("same",), "match")
    monkeypatch.setenv("AI_BUDGET_SECONDS", "60")
    odd = second_readers.Readers("key", lambda *args, **kwargs: {"answers": "?", "usage": {"input_tokens": 1}})
    assert odd.first(["text"] * 40, [QUESTION], "match") == [None] * 40 and odd.why.stop


def run(path, answers, key="key", daily=1.0, live=()):
    return second_readers.update(path, "about", answers, ["q1", "q2"], set(live), lambda todo, readers: {"new-one": {"verdict": "same", "p": .9}} if todo == ["q1"] else {},
                                 1, "settle_stories", daily, NOW, key)


def test_a_run_keeps_what_still_matters(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path / "usage"))
    path = tmp_path / "answers.json"
    old = {"at": "2026-12-20T00:00:00+00:00", "verdict": "same", "p": .9}
    assert run(path, {"a-b": old, "a-c": old, "d-e": {**old, "at": "2027-01-01T00:00:00+00:00"}}, live={"a", "b"})
    assert set(settled.matches(path)) == {"a-b", "d-e", "new-one"} and settled.matches(path)["new-one"]["at"] == "2027-01-01T12:00:00+00:00"


@pytest.mark.parametrize("key, daily", [("", 1.0), ("key", 0)])
def test_without_a_key_or_budget_the_rules_decide(tmp_path, monkeypatch, key, daily):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path / "usage"))
    assert run(tmp_path / "answers.json", {}, key, daily) == {} and settled.matches(tmp_path / "answers.json") == {}


def test_questions_wait_half_an_hour_for_company_unless_they_are_urgent(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path / "usage"))
    ago = lambda minutes: {"a-b": {"verdict": "same", "p": .9, "at": (NOW - timedelta(minutes=minutes)).isoformat(timespec="seconds")}}
    asked = lambda minutes, **more: bool(second_readers.update(tmp_path / "answers.json", "about", ago(minutes), ["q1"], {"a", "b"}, lambda *_: {"c-d": MATCH}, 1,
                                                               "settle_stories", 1.0, NOW, "key", **more))
    assert [asked(15), asked(27), asked(15, urgent=["q1"])] == [False, True, True]
    assert set(settled.matches(tmp_path / "answers.json")) == {"a-b", "c-d"}


def test_a_days_money_is_spread_over_the_day():
    at = lambda hour: second_readers.so_far(.04, NOW.replace(hour=hour))
    assert at(0) == pytest.approx(.01) and at(12) == pytest.approx(.025) and at(6) < at(18) < .04


def test_only_urgent_questions_may_use_the_rest_of_the_days_money(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path / "usage"))

    def asked(spent, urgent):
        seen = []
        monkeypatch.setattr(second_readers.ai_usage, "spent", lambda *_: spent)
        second_readers.update(tmp_path / "answers.json", "about", {}, ["q1", "q2"], set(), lambda todo, _: seen.extend(todo) or {}, 9, "settle_sources", .04, NOW, "key", urgent=urgent)
        return seen
    assert asked(.02, ["q2"]) == ["q1", "q2"]                               # at noon .025 of the .04 may be gone
    assert asked(.03, ["q2"]) == ["q2"] and asked(.03, []) == []
    assert asked(.04, ["q2"]) == []


def test_the_jobs_together_stay_within_what_the_page_says():
    import settle_filter
    daily = [job.DAILY_USD for job in (settle_stories, settle_severity, settle_sources, settle_filter)]
    assert sum(daily) <= .13, "with the weekly check, two cents a day, docs/SETTLING.md promises at most 15"


# ---------- what it achieves ----------

def test_the_recorded_answers_mend_days_the_method_had_not_seen():
    store = measure_settling.recorded()
    day = next(d for d in measure_settling.fit_same_event.days() if d["day"] == "2026-12-23")
    before, after = (measure_settling.fit_same_event.agreement(day, answers) for answers in (None, store["matches"][day["day"]]))
    assert after["split"] <= .7 * before["split"] and after["mixed"] <= before["mixed"]
    found = measure_settling.severity(store["severity"])["check"]
    assert found["settled"] >= .85 * found["stories"] > .6 * found["stories"] > found["rules"] and found["settledWrongAt5"] == 0
