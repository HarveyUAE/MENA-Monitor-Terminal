import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ai_drafts
from ai_drafts import DraftError, desk_note, story_candidates, update_story_cards, valid_brief

NOW = datetime(2026, 12, 16, 13, tzinfo=timezone.utc)


def item(key, n, source, title, url=None, summary="", t=None):
    return {"eventKey": key, "source": source, "title": title, "summary": summary,
            "url": url or f"https://{source.lower()}.example/{key}/{n}", "t": t or "2026-12-16T11:00:00Z"}


def feed():
    return {
        "events": [
            {"key": "top", "title": "Saudi Arabia intercepts Houthi missile", "theatre": "redsea", "severity": 4, "score": 14},
            {"key": "mid", "title": "Tanker struck near Basra", "theatre": "gulf", "severity": 2, "score": 9},
            {"key": "lone", "title": "Single severe report", "theatre": "levant", "severity": 3, "score": 8},
            {"key": "weak", "title": "Single minor report", "theatre": "levant", "severity": 1, "score": 7},
            {"key": "held", "title": "Held story", "theatre": "levant", "severity": 4, "score": 20},
        ],
        "items": [
            item("top", 1, "Reuters", "Saudi Arabia intercepts Houthi missile and drone attacks"),
            item("top", 2, "AP", "Saudi air defences down 4 Houthi drones, ministry says"),
            item("mid", 1, "Reuters", "Drone hits tanker near Basra oil port"),
            item("mid", 2, "AFP", "Officials report tanker fire off Basra"),
            item("lone", 1, "Reuters", "Blast reported at Beirut depot"),
            item("weak", 1, "Reuters", "Minor protest in Amman"),
            item("held", 1, "Reuters", "Held story report", url="https://held.example/a"),
            item("held", 2, "AP", "Held story second report"),
        ],
    }


def reply_for(story, **changes):
    ids = [r["id"] for r in story["reports"]]
    lead = story["reports"][0]
    raw = {"headline": lead["title"][:80],
           "what": {"text": f"{lead['publisher']} reports: {lead['title']}.", "refs": ids[:2]},
           "why": {"text": "Continued attacks could raise shipping risk.", "refs": ids[:1]},
           "watch": {"text": "Check for an official statement.", "refs": []}}
    raw.update(changes)
    return json.dumps(raw)


class Models:
    def __init__(self, reply=None):
        self.prompts, self.reply = [], reply

    def complete(self, prompt, max_tokens):
        self.prompts.append(prompt)
        story = next(s for s in story_candidates(feed(), frozenset()) if s["reports"][0]["title"] in prompt)
        reply = self.reply(story) if callable(self.reply) else self.reply
        if isinstance(reply, Exception):
            raise reply
        return reply if reply is not None else reply_for(story), "google/test-model"


def test_selection_ranks_by_score_and_needs_two_reports_or_severity_three():
    keys = [s["key"] for s in story_candidates(feed(), frozenset({"https://held.example/a"}))]
    assert keys == ["top", "mid", "lone"]  # weak: one report, severity 1; held: withdrawn whole
    assert [s["key"] for s in story_candidates(feed(), frozenset(), top=2)] == ["held", "top"]


def test_card_shape_and_limits():
    store, written, needed, failures = update_story_cards(feed(), {}, Models(), NOW, 1, holds=frozenset({"https://held.example/a"}))
    assert (written, needed, failures) == (1, 3, [])
    assert store["version"] == 3 and store["model"] == "google/test-model"
    entry = store["entries"]["top"]
    assert set(entry) == {"evidenceVersion", "generatedAt", "headline", "severity", "theatre",
                          "what", "why", "watch", "sources"}
    assert entry["severity"] == 4 and entry["theatre"] == "redsea" and len(entry["headline"]) <= 90
    assert len(entry["what"]["text"]) <= 240 and len(entry["watch"]["text"]) <= 160
    assert {s["id"] for s in entry["sources"]} == set(entry["what"]["refs"])
    assert set(entry["sources"][0]) == {"id", "publisher", "title", "url", "t"}


def test_unchanged_evidence_is_skipped_and_changed_evidence_is_redrafted():
    holds = frozenset({"https://held.example/a"})
    models = Models()
    store, written, _, _ = update_story_cards(feed(), {}, models, NOW, 12, holds=holds)
    assert written == 2 or written == 3
    before = len(models.prompts)
    store2, written2, needed2, _ = update_story_cards(feed(), store, models, NOW + timedelta(hours=1), 12, holds=holds)
    assert (written2, needed2) == (0, 0) and len(models.prompts) == before
    assert store2["entries"] == store["entries"]
    changed = feed()
    changed["items"].append(item("top", 3, "Arab News", "Houthis claim new strike"))
    _, written3, needed3, _ = update_story_cards(changed, store, models, NOW + timedelta(hours=1), 12, holds=holds)
    assert needed3 == 1 and written3 == 1


def test_limit_budgets_model_calls():
    models = Models()
    _, written, needed, _ = update_story_cards(feed(), {}, models, NOW, 1)
    assert written == 1 and needed >= 2 and len(models.prompts) == 1


def test_entries_are_pruned_after_72_hours():
    old = {"version": 3, "entries": {
        "gone": {"evidenceVersion": "x", "generatedAt": "2026-12-12T12:00:00Z", "sources": []},
        "kept": {"evidenceVersion": "x", "generatedAt": "2026-12-14T14:00:00Z", "sources": []}}}
    store, *_ = update_story_cards({"events": [], "items": []}, old, Models(), NOW, 5)
    assert list(store["entries"]) == ["kept"]
    # A store from another schema version is discarded.
    store, *_ = update_story_cards({"events": [], "items": []}, {"version": 2, "entries": {"kept": {}}}, Models(), NOW, 5)
    assert store["entries"] == {}


def test_validation_rejections_leave_no_entry():
    holds = frozenset({"https://held.example/a"})
    bad = {
        "unknown ref": lambda s: reply_for(s, what={"text": "Reuters reports a missile was intercepted.", "refs": ["nope"]}),
        "no ref on what": lambda s: reply_for(s, what={"text": "Reuters reports a missile was intercepted.", "refs": []}),
        "invented number": lambda s: reply_for(s, why={"text": "It could affect 77 ships.", "refs": []}),
        "invented percent": lambda s: reply_for(s, watch={"text": "Prices could rise 12%.", "refs": []}),
        "ungrounded name": lambda s: reply_for(s, what={"text": "Reuters reports Zorblax intercepted a missile.", "refs": [s["reports"][0]["id"]]}),
        "too long": lambda s: reply_for(s, watch={"text": "Check " + "x " * 100, "refs": []}),
        "not json": lambda s: "no json here",
        "model error": lambda s: DraftError("HTTP 429"),
    }
    for name, make in bad.items():
        store, written, needed, failures = update_story_cards(feed(), {}, Models(make), NOW, 1, holds=holds)
        assert written == 0 and store["entries"] == {} and len(failures) == 1, name


def test_headline_falls_back_to_the_event_title_when_invalid():
    store, *_ = update_story_cards(feed(), {}, Models(lambda s: reply_for(s, headline="x" * 120)), NOW, 1,
                                  holds=frozenset({"https://held.example/a"}))
    assert store["entries"]["top"]["headline"] == "Saudi Arabia intercepts Houthi missile"


def test_held_urls_block_drafting_and_withdraw_published_cards(tmp_path):
    holds = frozenset({"https://held.example/a"})
    models = Models()
    _, _, needed, _ = update_story_cards(feed(), {}, models, NOW, 12, holds=holds)
    assert not any("Held story" in p for p in models.prompts)
    # A card already published that cites a now-held URL is dropped on the next run and by the withdraw step.
    entry = {"evidenceVersion": "x", "generatedAt": "2026-12-16T10:00:00Z",
             "sources": [{"id": "s1", "url": "https://wire.example/held", "publisher": "A", "t": ""}]}
    store = {"version": 3, "entries": {"a": entry, "b": {**entry, "sources": []}}}
    held = frozenset({"https://wire.example/held"})
    kept, *_ = update_story_cards({"events": [], "items": []}, store, models, NOW, 5, holds=held)
    assert list(kept["entries"]) == ["b"]
    (tmp_path / "ai-stories.json").write_text(json.dumps(store))
    assert ai_drafts.withdraw_held_drafts(tmp_path, held) == ["ai-stories.json"]
    assert list(json.loads((tmp_path / "ai-stories.json").read_text())["entries"]) == ["b"]


def test_main_wires_story_cards(monkeypatch, tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "feed.json").write_text(json.dumps(feed()))
    monkeypatch.setattr(ai_drafts, "ROOT", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "g")
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setattr(sys, "argv", ["ai_drafts.py"])
    monkeypatch.setattr(ai_drafts, "held_news_urls", lambda: set())
    monkeypatch.setattr(ai_drafts, "update_insights", lambda *a, **k: "fresh")
    monkeypatch.setattr(ai_drafts, "update_assessments", lambda *a, **k: ({"version": 1, "entries": {}}, 0, 0, []))
    monkeypatch.setattr(ai_drafts, "update_brief", lambda *a, **k: ({}, "fresh"))
    monkeypatch.setattr(ai_drafts.Models, "complete", lambda self, prompt, max_tokens: (
        reply_for(next(s for s in story_candidates(feed(), frozenset()) if s["reports"][0]["title"] in prompt)), "m"))
    assert ai_drafts.main() == 0
    assert "top" in json.loads((tmp_path / "data" / "ai-stories.json").read_text())["entries"]


# ---- deskNote ----

def test_desk_note_is_derived_from_the_brief_and_onepara_follows_bottomline():
    sources = [{"title": f"Report {i}", "publisher": "Reuters", "url": f"https://r.example/{i}"} for i in range(1, 5)]
    for i, s in enumerate(sources):
        s["title"] = f"Iran seizes tanker {i + 1}"
    raw = {"bottomLine": "model text that must not be used", "onePara": "ignored",
           "sections": [{"h": "What changed", "points": [
               {"t": "Reuters reports Iran seizes tanker 1.", "s": [1]},
               {"t": "Reuters reports Iran seizes tanker 2.", "s": [2]},
               {"t": "Reuters reports Iran seizes tanker 3.", "s": [3]}]}],
           "keyJudgments": [{"t": "Likely to continue.", "conf": "moderate"}, {"t": "Unlikely to end.", "conf": "high"},
                            {"t": "Third.", "conf": "low"}],
           "watch": ["Check A", "Check B", "Check C"]}
    brief = valid_brief(raw, sources)
    assert brief["onePara"] == brief["bottomLine"] != "model text that must not be used"
    note = brief["deskNote"]
    assert set(note) == {"bottomLine", "judgments", "watch", "refs"}
    assert note["bottomLine"] == brief["bottomLine"]
    assert note["judgments"] == [{"text": "Likely to continue.", "confidence": "moderate"},
                                 {"text": "Unlikely to end.", "confidence": "high"}]
    assert note["watch"] == ["Check A", "Check B"] and note["refs"] == brief["leadRefs"] == [0]
    assert "onePara" not in ai_drafts.brief_prompt(sources_for_prompt(), [], [])


def sources_for_prompt():
    return [{"publisher": "R", "time": "t", "title": "T", "note": ""}]


def test_desk_note_with_nothing_to_add():
    assert desk_note({"bottomLine": "x"}) == {"bottomLine": "x", "judgments": [], "watch": [], "refs": []}


def test_card_sources_carry_titles_and_a_held_title_mirror_is_withdrawn(tmp_path):
    from fetch_feeds import Holds, title_key
    store, written, _, _ = update_story_cards(feed(), {}, Models(), NOW, 12)
    entry = store["entries"]["top"]
    assert written and all(s["title"] for s in entry["sources"])
    mirror = entry["sources"][0]["title"]
    # A Google News mirror has a different URL but the same headline: the title hold must withdraw the card.
    holds = Holds({"https://held.example/other"}, {title_key(mirror + " - Google News")})
    kept, *_ = update_story_cards({"events": [], "items": []}, store, Models(), NOW, 5, holds=holds)
    assert "top" not in kept["entries"]
    (tmp_path / "ai-stories.json").write_text(json.dumps(store))
    assert ai_drafts.withdraw_held_drafts(tmp_path, holds) == ["ai-stories.json"]
    assert "top" not in json.loads((tmp_path / "ai-stories.json").read_text())["entries"]


def test_failed_regeneration_drops_the_old_card():
    models = Models()
    store, *_ = update_story_cards(feed(), {}, models, NOW, 12)
    assert "top" in store["entries"]
    changed = feed()
    changed["items"].append(item("top", 3, "Arab News", "Houthis claim new strike"))
    bad = Models(reply="not json")
    store2, written, needed, failures = update_story_cards(changed, store, bad, NOW + timedelta(hours=1), 12)
    assert needed == 1 and written == 0 and failures
    assert "top" not in store2["entries"] and "mid" in store2["entries"]
