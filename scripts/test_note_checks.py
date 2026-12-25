import copy
import json

import pytest
from datetime import timedelta

import note_checks as nc
import story_notes as sn
from test_story_notes import NOW, FakeModels, feed

QUOTE = "A fire broke out after 2 projectiles hit the ship"


@pytest.fixture(autouse=True)
def ask_at_once(monkeypatch):
    monkeypatch.setattr(sn, "MIN_BATCH", 1)


def written():
    store = sn.empty_store()
    models = FakeModels({
        "s1": {"summary": "A bulk carrier in the Strait of Hormuz was hit by 2 projectiles, starting a fire off Iran.",
               "why": "Attacks on merchant ships in Hormuz can raise war-risk insurance costs.",
               "theatre": "hormuz", "tag": "Shipping"},
        "s2": {"summary": "Saudi Arabia's Public Investment Fund has opened an office in Tokyo, AGBI reports.",
               "why": "It signals the fund deepening ties with Japanese investors for Gulf deals.",
               "theatre": "gulf", "tag": "Markets"}})
    assert sn.write_notes(feed(), store, models, NOW)[0] == 2
    return store


class Checker:
    available = True

    def __init__(self, reply=None, error=None):
        self.prompts, self.reply, self.error = [], reply, error

    def complete(self, prompt, max_tokens, task):
        self.prompts.append(prompt)
        if self.error:
            raise RuntimeError(self.error)
        rows = self.reply if self.reply is not None else [
            {"id": "c1", "verdict": "supported", "quotes": [QUOTE]},
            {"id": "c2", "verdict": "unsupported", "quotes": ["PIF opens Tokyo office"], "problem": "attribution",
             "detail": "no attribution"},
            {"id": "c3", "verdict": "unsupported", "quotes": [QUOTE], "problem": "actor"}]
        return json.dumps({"checks": rows}), "google/checker"


def day(store):
    return next(iter(store["days"].values()))


def test_verdicts_control_and_no_repeat_calls():
    store, models, note_store = nc.empty_store(), Checker(), written()
    reading = nc.run(feed(), note_store, store, models, NOW)
    assert reading == {"topEvents": 2, "withNote": 2, "supported": 1, "unsupported": 1, "uncertain": 0, "pending": 0}
    assert "off Turkey" in models.prompts[0]  # the falsified copy
    assert (day(store)["controls"], day(store)["controlsCaught"]) == (1, 1)
    assert "Turkey" not in json.dumps(store["checks"])
    nc.run(feed(), note_store, store, models, NOW + timedelta(minutes=15))
    assert len(models.prompts) == 1 and len(day(store)["readings"]) == 2


def test_invented_quote_never_passes():
    for quotes in ([], ["the reports clearly confirm this happened"], [QUOTE, "made up words not present"], ["a fire"], "x"):
        store = nc.empty_store()
        reading = nc.run(feed(), written(), store, Checker([{"id": "c1", "verdict": "supported", "quotes": quotes}]), NOW)
        assert (reading["supported"], reading["uncertain"], reading["pending"]) == (0, 1, 1)


def test_missed_control_is_recorded():
    store = nc.empty_store()
    nc.run(feed(), written(), store, Checker([{"id": f"c{i}", "verdict": "supported", "quotes": [QUOTE]}
                                              for i in (1, 2, 3)]), NOW)
    assert (day(store)["controls"], day(store)["controlsCaught"]) == (1, 0)


def test_failure_pauses_and_unreadable_replies_stop_retrying():
    store, note_store, broken = nc.empty_store(), written(), Checker(error="HTTP 429")
    assert nc.run(feed(), note_store, store, broken, NOW)["pending"] == 2
    nc.run(feed(), note_store, store, broken, NOW + timedelta(minutes=15))
    assert len(broken.prompts) == 1
    empty = Checker([])
    for step in range(5):
        at = NOW + timedelta(hours=2) + step * nc.EVERY
        reading = nc.run(feed(), note_store, store, empty, at)
        nc.run(feed(), note_store, store, empty, at + timedelta(minutes=15))   # measured four times a day, not every run
    assert len(empty.prompts) == nc.MAX_ATTEMPTS and reading["uncertain"] == 2


def test_changed_evidence_needs_a_new_check_and_holds_stop_everything(monkeypatch):
    store, note_store, models = nc.empty_store(), written(), Checker()
    nc.run(feed(), copy.deepcopy(note_store), store, models, NOW)
    changed = feed()
    changed["items"][0]["summary"] = "A fire broke out after 2 projectiles hit the ship, and the crew left."
    assert nc.run(changed, copy.deepcopy(note_store), store, models, NOW)["withNote"] == 1
    monkeypatch.setenv("MENA_HELD_NEWS_URLS", '["https://gulfnews.com/a"]')
    assert nc.run(feed(), copy.deepcopy(note_store), store, models, NOW)["withNote"] == 0
    assert len(models.prompts) == 1


def test_command_writes_only_its_own_file(tmp_path, monkeypatch):
    for name in ("GEMINI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    f, n, out = (tmp_path / x for x in ("feed.json", "story-notes.json", "note-checks.json"))
    f.write_text(json.dumps(feed()))
    n.write_text(json.dumps(written()))
    before = f.read_bytes(), n.read_bytes()
    assert nc.main(["--feed", str(f), "--notes", str(n), "--output", str(out)]) == 0
    assert (f.read_bytes(), n.read_bytes()) == before
    assert day(json.loads(out.read_text()))["readings"]
