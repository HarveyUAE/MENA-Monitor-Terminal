import json
from datetime import datetime, timedelta, timezone

import story_notes as sn

NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)


def feed():
    return {
        "events": [
            {"key": "aaa1111111", "title": "UKMTO reports projectile strike on bulk carrier in Strait of Hormuz",
             "theatre": "hormuz", "tag": "Shipping", "severity": 4, "size": 2, "last": "2026-12-21T03:00:00Z",
             "items": ["https://gulfnews.com/a", "https://gcaptain.com/b"]},
            {"key": "bbb2222222", "title": "Saudi wealth fund opens office in Tokyo", "theatre": "gulf",
             "tag": "Other", "severity": 2, "size": 1, "last": "2026-12-21T04:00:00Z",
             "items": ["https://agbi.com/c"]},
        ],
        "items": [
            {"url": "https://gulfnews.com/a", "eventKey": "aaa1111111", "title": "Projectile hits bulk carrier",
             "source": "Gulf News", "label": "regional", "summary": "A fire broke out after 2 projectiles hit the ship.",
             "t": "2026-12-21T02:00:00Z", "tag": "Shipping", "theatre": "hormuz", "theatreAssigned": True},
            {"url": "https://gcaptain.com/b", "eventKey": "aaa1111111", "title": "Two vessels struck in Hormuz",
             "source": "gCaptain", "label": "business", "t": "2026-12-21T03:00:00Z", "tag": "Other",
             "theatre": "gulf", "theatreAssigned": False},
            {"url": "https://agbi.com/c", "eventKey": "bbb2222222", "title": "PIF opens Tokyo office",
             "source": "AGBI", "label": "business", "t": "2026-12-21T04:00:00Z", "tag": "Other", "theatre": "gulf",
             "theatreAssigned": True},
        ],
    }


GOOD = {
    "s1": {"summary": "UKMTO says a bulk carrier in the Strait of Hormuz was hit by 2 projectiles, starting a fire.",
           "why": "Attacks on merchant ships in Hormuz can raise war-risk insurance and slow Gulf energy exports.",
           "theatre": "hormuz", "tag": "Shipping"},
    "s2": {"summary": "Saudi Arabia's Public Investment Fund has opened an office in Tokyo, AGBI reports.",
           "why": "It signals the fund deepening ties with Japanese investors and partners for Gulf deals.",
           "theatre": "gulf", "tag": "Markets"},
}


class FakeModels:
    available = True

    def __init__(self, replies=None, error=None):
        self.prompts, self.replies, self.error = [], replies or GOOD, error

    def complete(self, prompt, max_tokens):
        self.prompts.append(prompt)
        if self.error:
            raise RuntimeError(self.error)
        ids = [sid for sid in self.replies if f"[{sid}]" in prompt]
        return json.dumps({"stories": [dict(self.replies[sid], id=sid) for sid in ids]}), "google/test"


def test_writes_once_and_attaches():
    store, f, models = sn.empty_store(), feed(), FakeModels()
    written, attempted = sn.write_notes(f, store, models, NOW)
    assert (written, attempted) == (2, 2)
    assert len(models.prompts) == 1
    # Highest severity first.
    assert models.prompts[0].index("[s1] Headline: UKMTO") < models.prompts[0].index("[s2]")
    # Second run: nothing new to draft.
    assert sn.write_notes(feed(), store, models, NOW) == (0, 0)
    f = feed()
    assert sn.attach(f, store) == 2
    hormuz, pif = f["events"]
    assert hormuz["note"]["kind"] == "ai" and "Hormuz" in hormuz["note"]["why"]
    gn, gc, agbi = f["items"]
    assert gn["why"] == hormuz["note"]["why"] and gn["tag"] == "Shipping"
    # Gaps only: topic "Other" and an unassigned theatre are filled; rule tags stay.
    assert gc["tag"] == "Shipping" and gc["tagBy"] == "ai" and gc["theatre"] == "hormuz"
    assert pif["tag"] == "Markets" and agbi["tag"] == "Markets" and agbi["theatre"] == "gulf"


def test_note_found_by_url_after_rekey():
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    f = feed()
    f["events"][0]["key"] = "ccc3333333"
    for row in f["items"][:2]:
        row["eventKey"] = "ccc3333333"
    models = FakeModels()
    assert sn.write_notes(f, store, models, NOW) == (0, 0)
    assert sn.attach(f, store) == 2 and f["events"][0]["note"]["why"]


def test_rejects_invented_numbers_and_links():
    bad = {"s1": dict(GOOD["s1"], summary="UKMTO says 40 projectiles hit a bulk carrier in Hormuz, starting a fire."),
           "s2": dict(GOOD["s2"], why="See https://example.com for why this matters to Gulf investors and deals.")}
    store = sn.empty_store()
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW) == (0, 2)
    assert set(store["failed"]) == {"aaa1111111", "bbb2222222"}
    # Not retried before 6 hours, retried after, and given up after two attempts.
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW + timedelta(hours=1)) == (0, 0)
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW + timedelta(hours=7)) == (0, 2)
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW + timedelta(hours=14)) == (0, 0)


def test_model_failure_never_raises():
    store = sn.empty_store()
    assert sn.write_notes(feed(), store, FakeModels(error="HTTP 429: quota"), NOW) == (0, 2)
    assert store["notes"] == {}


def test_held_feed_and_no_key_skip_drafting():
    store = sn.empty_store()
    f = dict(feed(), curatedOnly=True)
    assert sn.write_notes(f, store, FakeModels(), NOW) == (0, 0)
    no_key = FakeModels()
    no_key.available = False
    assert sn.write_notes(feed(), store, no_key, NOW) == (0, 0)


def test_prune_drops_old_notes():
    store = sn.empty_store()
    store["notes"] = {"old": {"at": "2026-11-01T00:00:00Z"}, "new": {"at": "2026-12-20T00:00:00Z"}}
    sn.prune(store, NOW)
    assert list(store["notes"]) == ["new"]


def test_cli_rebuilds_news_index(tmp_path):
    path, notes = tmp_path / "feed.json", tmp_path / "story-notes.json"
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    store["notes"] = {k: dict(v, at="2099-01-01T00:00:00Z") for k, v in store["notes"].items()}
    notes.write_text(json.dumps(store))
    path.write_text(json.dumps(feed()))
    assert sn.main(["--feed", str(path), "--notes", str(notes), "--attach-only"]) == 0
    news = json.loads((tmp_path / "news.json").read_text())
    assert any(event.get("note", {}).get("kind") == "ai" for event in news["events"])
