import json
import re
from datetime import timedelta

import note_conflicts as nx
from test_story_notes import NOW, feed

HALT = "Iraq was unable to export oil on Wednesday after three tankers were attacked."
FLOW = "The Iraqi Oil Ministry said exports continue, but warned of further attacks."


def live(first=HALT, second=FLOW):
    f = feed()
    for event, text in zip(nx.ranked(f), (first, second)):
        event["note"] = {"kind": "ai", "summary": text}
    return f


class Checker:
    """Finds the clashing sentences by their words, wherever the batch puts them."""
    available = True

    def __init__(self, clashes=((HALT, FLOW),), controls=True, error=None):
        self.clashes = [*clashes, *((c[1] for c in nx.CONTROLS) if controls else ())]
        self.prompts, self.error = [], error

    def complete(self, prompt, max_tokens, task):
        self.prompts.append(prompt)
        if self.error:
            raise RuntimeError(self.error)
        ids = {text: cid for cid, text in re.findall(r"^\[(n\d+)\] \(.*?\) (.*)$", prompt, re.M)}
        return json.dumps({"conflicts": [
            {"a": ids[b], "b": ids[a], "kind": "contradiction", "quoteA": b[:-1], "quoteB": a[:-1], "detail": "clash"}
            for a, b in self.clashes if a in ids and b in ids]}), "google/checker"


def day(store):
    return next(iter(store["days"].values()))


def test_conflict_is_recorded_once_with_controls():
    store, models = nx.empty_store(), Checker()
    reading = nx.run(live(), store, models, NOW)
    assert reading == {"withNote": 2, "pairs": 1, "contradiction": 1, "outdated": 0, "pending": 0}
    (found,) = store["conflicts"].values()
    assert [s["summary"] for s in found["stories"]] == [HALT, FLOW] and found["quotes"] == [HALT[:-1], FLOW[:-1]]
    assert (day(store)["controls"], day(store)["controlsCaught"], day(store)["lookalikesFlagged"]) == (1, 1, 0)
    assert not any(c[0] in json.dumps(store) for c in nx.CONTROLS)  # invented pairs are never stored
    assert nx.run(live(FLOW, HALT), store, models, NOW + timedelta(minutes=15))["contradiction"] == 1
    assert len(models.prompts) == 1
    assert nx.run(live("Iraq resumed exports."), store, models, NOW + timedelta(minutes=30))["pending"] == 1
    assert len(models.prompts) == 1   # measured four times a day, not every run
    assert nx.run(live("Iraq resumed exports."), store, models, NOW + nx.EVERY)["contradiction"] == 0
    assert len(models.prompts) == 2


def test_missed_controls_and_flagged_lookalikes_are_counted():
    store = nx.empty_store()
    nx.run(live(), store, Checker([c[2] for c in nx.CONTROLS], controls=False), NOW)
    assert (day(store)["controls"], day(store)["controlsCaught"], day(store)["lookalikesFlagged"]) == (1, 0, 1)


def test_conflicts_need_real_quotes_from_both_summaries():
    good = {"a": "n1", "b": "n2", "kind": "contradiction", "quoteA": HALT, "quoteB": FLOW}
    bad = [{**good, "quoteB": "exports have stopped"}, {**good, "quoteA": "export oil"}, {**good, "quoteA": FLOW},
           {**good, "b": "n1"}, {**good, "b": "n99"}, {**good, "kind": "maybe"}, {**good, "quoteA": None}, "x"]
    models = Checker()
    models.complete = lambda prompt, max_tokens, task: (json.dumps({"conflicts": bad}), "m")
    store = nx.empty_store()
    assert nx.run(live(), store, models, NOW)["contradiction"] == 0
    assert day(store)["unverified"] == len(bad) and not store["conflicts"]


def test_failure_or_unusable_reply_pauses_and_leaves_pairs_pending():
    unusable = Checker()
    unusable.complete = lambda prompt, max_tokens, task: (unusable.prompts.append(prompt), ('{"other": 1}', "m"))[1]
    for models in (Checker(error="HTTP 429"), unusable):
        store = nx.empty_store()
        assert nx.run(live(), store, models, NOW)["pending"] == 1
        nx.run(live(), store, models, NOW + timedelta(minutes=15))
        assert len(models.prompts) == 1
        assert nx.run(live(), store, Checker(), NOW + timedelta(hours=2))["contradiction"] == 1


def test_hidden_notes_and_a_country_in_the_news_are_left_out():
    models = Checker()
    f = live()
    del nx.ranked(f)[0]["note"]
    assert nx.run(f, nx.empty_store(), models, NOW)["pairs"] == 0 and not models.prompts
    named = " ".join(c[0] for c in nx.CONTROLS[1:])
    assert nx.CONTROLS[0][1][0] in [r["summary"] for r in nx.controls([{"summary": named, "last": ""}], 7)]
    assert nx.controls([{"summary": named + nx.CONTROLS[0][0], "last": ""}], 0) == []


def test_command_never_changes_the_feed(tmp_path, monkeypatch):
    monkeypatch.setattr("ai_drafts.Models", lambda: Checker())
    path, out = tmp_path / "feed.json", tmp_path / "out.json"
    path.write_text(json.dumps(live()))
    before = path.read_bytes()
    assert nx.main(["--feed", str(path), "--output", str(out)]) == 0
    assert path.read_bytes() == before and json.loads(out.read_text())["conflicts"]
