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
                   "watch": None})


def test_python_prompt_matches_the_worker_and_the_page():
    worker = Path(__file__).resolve().parents[1] / "worker" / "src" / "index.js"
    match = re.search(r'export const STORY_SYSTEM = "((?:[^"\\]|\\.)*)";', worker.read_text())
    assert json.loads('"' + match[1] + '"') == D.STORY_SYSTEM


def test_valid_story_keeps_supported_lines_and_drops_new_numbers():
    sources = D.story_sources(FEED["events"][0], {D.moderation_url(r["url"]): r for r in FEED["items"]}, frozenset())
    lines = D.valid_story(json.loads(GOOD), sources)
    assert [line["field"] for line in lines] == ["what", "why"]
    bad = json.loads(GOOD)
    bad["what"]["text"] = "A tanker hit a mine and 40 crew were hurt."
    assert D.valid_story(bad, sources) == []


def test_update_stories_writes_once_and_reuses_the_entry_while_the_evidence_is_unchanged(tmp_path):
    path = tmp_path / "ai-stories.json"
    models = FakeModels(GOOD)
    written, pending, failures = D.update_stories(path, FEED, models, NOW, frozenset(), limit=8)
    store = json.loads(path.read_text())
    assert (written, failures) == (1, ["b: Story context failed validation"])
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
