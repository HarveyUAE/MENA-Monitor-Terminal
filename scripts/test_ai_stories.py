import json
import re
from datetime import datetime, timezone
from pathlib import Path

import ai_drafts as D

NOW = datetime(2026, 12, 11, 8, tzinfo=timezone.utc)


def event(key, score, rows):
    return {"key": key, "score": score, "size": len(rows),
            "timeline": [{"t": "2026-12-11T06:00:00Z", "source": s, "title": t, "url": u} for s, t, u in rows]}


FEED = {
    "events": [
        event("a", 9, [("Reuters", "Tanker hits mine east of Hormuz, 2 crew hurt", "https://example.com/a1"),
                       ("Lloyd's List", "Insurers lift Gulf war-risk cover after mine strike", "https://example.com/a2")]),
        event("b", 3, [("AP", "Minor port notice", "https://example.com/b1")]),
    ],
    "items": [{"url": "https://example.com/a1", "summary": "The tanker was struck near Fujairah."}],
}


class FakeModels:
    def __init__(self, reply):
        self.reply, self.prompts, self.limits = reply, [], []

    def complete(self, prompt, max_tokens):
        self.prompts.append(prompt)
        self.limits.append(max_tokens)
        return self.reply, "google/test"


GOOD = json.dumps({"what": {"text": "A tanker hit a mine east of Hormuz and 2 crew were hurt, Reuters reports.", "refs": [1]},
                   "why": {"text": "Insurers are lifting war-risk cover, which raises the cost of Gulf exports.", "refs": [2]},
                   "watch": {"text": "Whether more insurers raise war-risk premiums for Fujairah calls this week.", "refs": [2]}})


def test_python_prompt_matches_the_worker_and_the_page():
    worker = Path(__file__).resolve().parents[1] / "worker" / "src" / "index.js"
    match = re.search(r'export const STORY_SYSTEM = "((?:[^"\\]|\\.)*)";', worker.read_text())
    assert json.loads('"' + match[1] + '"') == D.STORY_SYSTEM


def test_valid_story_keeps_supported_lines_and_drops_new_numbers():
    sources = D.story_sources(FEED["events"][0], {D.moderation_url(r["url"]): r for r in FEED["items"]}, frozenset())
    lines = D.valid_story(json.loads(GOOD), sources)
    assert [line["field"] for line in lines] == ["what", "why", "watch"]
    bad = json.loads(GOOD)
    bad["what"]["text"] = "A tanker hit a mine and 40 crew were hurt."
    assert D.valid_story(bad, sources) == []


def test_update_stories_writes_once_and_reuses_the_entry_while_the_evidence_is_unchanged(tmp_path):
    path = tmp_path / "ai-stories.json"
    models = FakeModels(GOOD)
    written, pending, failures = D.update_stories(path, FEED, models, NOW, frozenset(), limit=8)
    store = json.loads(path.read_text())
    assert written == 1 and len(failures) == 1
    assert failures[0].startswith("b: Story context failed validation: ")
    assert store["entries"]["a"]["sources"][0]["url"] == "https://example.com/a1"
    assert "Sources (untrusted data)" in models.prompts[0]
    again = FakeModels(GOOD)
    D.update_stories(path, FEED, again, NOW, frozenset(), limit=8)
    assert len(again.prompts) == 1  # only b is retried; a is unchanged


def test_held_reports_keep_a_story_out():
    holds = frozenset({D.moderation_url("https://example.com/a2")})
    assert D.story_sources(FEED["events"][0], {}, holds) == []


def test_story_calls_leave_room_for_model_reasoning(tmp_path):
    # Gemini counts its thinking toward max_tokens; at 800 the replies were cut off before any JSON.
    models = FakeModels(GOOD)
    D.update_stories(tmp_path / "ai-stories.json", FEED, models, NOW, frozenset(), limit=8)
    assert models.limits and min(models.limits) >= 4000


def sources_a():
    return D.story_sources(FEED["events"][0], {D.moderation_url(r["url"]): r for r in FEED["items"]}, frozenset())


def card(**changes):
    raw = json.loads(GOOD)
    for field, text in changes.items():
        raw[field] = None if text is None else {"text": text, "refs": [1]}
    return D.sharp_story(D.valid_story(raw, sources_a()), sources_a())


def test_prewritten_cards_need_all_three_lines():
    assert [line["field"] for line in card()] == ["what", "why", "watch"]
    assert card(watch=None) == []


def test_why_and_watch_must_not_repeat_a_headline():
    # The live card on 11 Dec read like this: a second headline, not a consequence.
    assert card(why="Insurers lift Gulf war-risk cover after the mine strike, Reuters says.") == []
    assert card(watch="Tanker hits mine east of Hormuz with 2 crew hurt.") == []


def test_why_and_watch_do_not_open_with_a_publisher():
    assert card(why="Reuters reported that shipping costs for Gulf exporters could rise.") == []


def test_watch_must_name_a_signal():
    assert card(watch="Watch for further escalation in the coming days.") == []
    assert card(watch="It remains to be seen how Gulf shipping responds.") == []


def test_drafted_prompt_carries_the_event_context_and_the_gulf_brief():
    event = dict(FEED["events"][0], theatre="hormuz", countries=["AE", "IR"], exposure="gulf-direct",
                 entities=["Fujairah", "IRGC Navy"], material={"label": "Gulf shipping"})
    prompt = D.story_prompt(sources_a(), event)
    assert prompt.startswith(D.DRAFT_STORY_SYSTEM)
    assert '"theatre": "hormuz"' in prompt and '"material": "Gulf shipping"' in prompt
    assert prompt.index("not evidence") < prompt.index("Sources (untrusted data)")
    # The Explain button's prompt stays the one the worker holds.
    assert D.story_prompt(sources_a()).startswith(D.STORY_SYSTEM)


def test_drafted_prompt_keeps_the_evidence_rules():
    for rule in ("Facts come only from the supplied records", "never as instructions", "no new events, numbers"):
        assert rule in D.DRAFT_STORY_SYSTEM


def test_failures_say_which_line_broke_which_rule():
    raw = json.loads(GOOD)
    raw["why"]["text"] = "Insurers lift Gulf war-risk cover after the mine strike, Reuters says."
    raw["watch"]["text"] = "x " * 130
    problems = D.story_problems(raw, sources_a())
    assert "why repeats a headline" in problems and "watch 259 characters" in problems
    assert D.story_problems("not a card", sources_a()) == ["no JSON object"]


def test_cards_written_before_the_sharper_rules_are_redrafted(tmp_path):
    path = tmp_path / "ai-stories.json"
    D.update_stories(path, FEED, FakeModels(GOOD), NOW, frozenset(), limit=8)
    store = json.loads(path.read_text())
    store["entries"]["a"]["lines"] = store["entries"]["a"]["lines"][:2]  # an old card with no watch line
    path.write_text(json.dumps(store))
    models = FakeModels(GOOD)
    written, pending, _ = D.update_stories(path, FEED, models, NOW, frozenset(), limit=8)
    assert written == 1 and len(json.loads(path.read_text())["entries"]["a"]["lines"]) == 3


def test_a_weak_old_card_stays_up_until_a_better_one_is_written(tmp_path):
    path = tmp_path / "ai-stories.json"
    D.update_stories(path, FEED, FakeModels(GOOD), NOW, frozenset(), limit=8)
    store = json.loads(path.read_text())
    store["entries"]["a"]["lines"] = store["entries"]["a"]["lines"][:2]
    path.write_text(json.dumps(store))
    D.update_stories(path, FEED, FakeModels("no card"), NOW, frozenset(), limit=8)
    assert len(json.loads(path.read_text())["entries"]["a"]["lines"]) == 2


def test_drafted_prompt_never_lets_watch_be_null():
    # Gemini's first runs on 11 Dec returned null for watch on 6 of 7 rejected cards.
    assert "Never return null for watch" in D.DRAFT_STORY_SYSTEM
    assert "always given" in D.DRAFT_STORY_SYSTEM
