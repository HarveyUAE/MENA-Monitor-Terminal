"""The review of the news filter trial, and the second look that it can open. No model is called."""
import json
from datetime import datetime, timedelta, timezone

import pytest

import fetch_feeds as wire
import filter_review as review
import settle_filter
import settled
from second_readers import Trouble

START = datetime(2026, 12, 30, 18, 33, tzinfo=timezone.utc)
NOW = START + timedelta(days=7, hours=2)
DROPPED = "Kingdom Holding sells $2 billion in foreign stakes"


class Readers:
    def __init__(self, first, second=lambda text: "keep"):
        self.why, self.late, self.one, self.two, self.asked = Trouble(), False, first, second, []

    def first(self, texts, questions, task):
        return [None if (p := self.one(text)) is None else {"belongs": p} for text in texts]

    def second(self, texts, rule, answers, task):
        self.asked += texts
        return [self.two(text) for text in texts]


class Examiner:
    failed = 0

    def __init__(self, says):
        self.says = says

    def ask(self, rule, text):
        items = text.split("ITEM ")[1:]
        return {"answers": {item.split("\n")[0]: self.says(item) for item in items}}


def row(n, **more):
    return {"title": f"Wanted report number {n} about a port", "source": "Outlet", "url": f"https://example.com/{n}", "rule": "score", "p": .9, **more}


def trial(back=40, on_wire=5):
    flags = [row(n, **({"wire": "told already"} if n < on_wire else {})) for n in range(back)] + [row(900, title="A kept report that reads like noise", rule="kept")]
    return {"started": START.isoformat(), "flags": flags, "samples": [row(0), row(901, title="Sample of sport that stays out")]}


CASES = [{"title": f"Known headline {n} to keep", "source": "Outlet", "expect": "keep"} for n in range(10)] + [
    {"title": f"Known headline {n} to drop", "source": "Outlet", "expect": "drop"} for n in range(10)]
WANTS = lambda text: .95 if "Wanted" in text else .1


def truth(item):
    return "keep" if "Wanted" in item or "to keep" in item else "leave out"


def test_the_readers_are_let_in_when_all_four_hold():
    result = review.review(trial(), CASES, Readers(WANTS), Examiner(truth), NOW)
    assert result["on"] is True and result["known"] == [20, 20]
    assert (result["read"], result["broughtBack"], result["agreed"], result["notOnTheWire"], result["aDay"]) == (41, 40, 40, 35, 5.0)


def test_the_examiner_also_reads_what_only_the_first_reader_wanted():
    seen = []
    says = lambda item: seen.append(item) or truth(item)
    result = review.review(trial(), CASES, Readers(WANTS, lambda text: "unclear" if "number 1" in text else "keep"), Examiner(says), NOW)
    assert (result["broughtBack"], result["refused"], result["refusedAlike"]) == (29, 11, 0) and len(seen) == 60


@pytest.mark.parametrize("state, says", [
    (trial(), lambda item: "keep"),                                                              # an examiner that wants everything
    (trial(), lambda item: "unclear" if any(f"number {n} " in item for n in range(5)) else truth(item)),    # it agrees with 35 of 40
    (trial(back=19, on_wire=0), truth),                                                          # too few to judge
    (trial(back=40, on_wire=20), truth)])                                                        # nearly all on the wire already
def test_the_rules_stay_when_one_does_not(state, says):
    assert review.review(state, CASES, Readers(WANTS), Examiner(says), NOW)["on"] is False


def test_it_waits_for_the_end_and_decides_once(tmp_path, monkeypatch, capsys):
    assert not review.ended({"started": ""}, NOW) and not review.ended({"started": START.isoformat()}, START + timedelta(days=6))
    assert review.ended({"started": START.isoformat()}, NOW) and review.ended({"started": (START + timedelta(days=9)).isoformat()}, review.trial.SUNSET)
    (tmp_path / "filter-shadow.json").write_text(json.dumps({**trial(), "started": "2020-01-01T00:00:00+00:00"}))
    monkeypatch.setattr(review.trial, "DATA", tmp_path)
    monkeypatch.setattr(settled, "REVIEW", tmp_path / "filter-review.json")
    monkeypatch.setattr(review.ai_usage, "over_limit", lambda: "")
    monkeypatch.setenv("OPENAI_API_KEY", "key")
    readers, examiner = Readers(WANTS), Examiner(truth)
    monkeypatch.setattr(review, "Readers", lambda key: readers)
    monkeypatch.setattr(review, "Examiner", lambda key: examiner)
    readers.why.failed = 1
    with pytest.raises(SystemExit):
        review.main()
    assert not settled.REVIEW.exists()          # a review with gaps decides nothing
    readers.why.failed, readers.late = 0, True
    with pytest.raises(SystemExit):
        review.main()                           # and neither does one that ran out of time
    assert not settled.REVIEW.exists()
    readers.late = False
    readers.two = lambda text: None if "number 2" in text else "keep"
    with pytest.raises(SystemExit):
        review.main()                           # or one with answers left out
    assert not settled.REVIEW.exists()
    readers.two = lambda text: "keep"
    review.main()
    assert json.loads(settled.REVIEW.read_text())["read"] == 41
    monkeypatch.setattr(review, "review", None)
    review.main()
    assert "No review is due" in capsys.readouterr().out


def test_both_readers_have_to_want_a_report_and_the_second_sees_only_what_the_first_wants():
    questions = [(f"k{n}", {"title": title, "source": "Outlet"}) for n, title in enumerate(("Wanted by both", "Wanted by one", "Sport", "Not answered"))]
    readers = Readers(lambda text: None if "Not answered" in text else WANTS(text), lambda text: "unclear" if "by one" in text else "keep")
    found = settle_filter.ask(questions, readers)
    assert found == {"k0": {"p": .95, "second": "keep", "verdict": "keep"}, "k1": {"p": .95, "second": "unclear", "verdict": "open"}, "k2": {"p": .1, "verdict": "open"}}
    assert len(readers.asked) == 2


@pytest.fixture
def files(tmp_path, monkeypatch):
    monkeypatch.setattr(settled, "filter_open", lambda path=tmp_path / "filter-review.json", real=settled.filter_open: real(path))
    monkeypatch.setattr(settled, "reports", lambda path=tmp_path / "story-relevance.json", real=settled.reports: real(path))
    settled.brought_back.cache_clear()
    yield tmp_path
    settled.brought_back.cache_clear()


def test_a_report_comes_back_only_after_the_review_said_yes(files):
    assert wire.relevance_rules(DROPPED, "Asharq Al-Awsat")[0] is False
    settled.save(files / "story-relevance.json", "about", {wire.title_key(DROPPED): {"p": .9, "second": "keep", "verdict": "keep"}, "other": {"verdict": "nonsense"}, "open": {"verdict": "open"}})
    for text, wanted in ((None, False), ("{", False), ('{"on": "yes"}', False), ('{"on": false}', False), ('{"on": true}', True)):
        if text:
            (files / "filter-review.json").write_text(text)
        settled.brought_back.cache_clear()
        assert wire.relevance_decision(DROPPED, "Asharq Al-Awsat") == ((True, "readers") if wanted else wire.relevance_rules(DROPPED, "Asharq Al-Awsat"))
    assert settled.brought_back() == {wire.title_key(DROPPED)}


def test_the_readers_cannot_bring_back_what_other_rules_drop(files):
    (files / "filter-review.json").write_text('{"on": true}')
    accident = "Egypt: 12 die as a minibus overturns on the desert road"
    assert wire.relevance_rules(accident)[1] == "accident"
    settled.save(files / "story-relevance.json", "about", {wire.title_key(accident): {"verdict": "keep"}})
    assert wire.relevance_decision(accident) == (False, "accident")


def test_nothing_is_asked_before_the_review(files, monkeypatch, capsys):
    monkeypatch.setattr(settle_filter, "filter_open", lambda: False)
    monkeypatch.setattr(settle_filter, "update", None)
    settle_filter.main()
    assert "rules decide alone" in capsys.readouterr().out


def test_each_dropped_report_is_asked_about_once(files, monkeypatch):
    path, asked = files / "dropped.json", {}
    rows = [{"title": title, "source": "Outlet", "url": "https://example.com", "summary": "", "t": t} for title, t in
            ((DROPPED, "2027-01-07T01:00:00+00:00"), (DROPPED + " - Outlet", "2027-01-07T02:00:00+00:00"), ("Answered before, and still in the feed", "2027-01-07T03:00:00+00:00"), ("Short", "2027-01-07T03:00:00+00:00"))]
    path.write_text(json.dumps(rows))
    known = {wire.title_key(rows[2]["title"]): {"verdict": "open"}}
    monkeypatch.setenv("DROPPED_REPORTS", str(path))
    monkeypatch.setattr(settle_filter, "filter_open", lambda: True)
    monkeypatch.setattr(settle_filter, "reports", lambda: known)
    monkeypatch.setattr(settle_filter, "update", lambda path, about, answers, todo, live, *rest: asked.update(todo=todo, live=live) or {})
    settle_filter.main()
    assert [key for key, _ in asked["todo"]] == [wire.title_key(DROPPED)] and known.keys() <= asked["live"]
