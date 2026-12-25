import json
from datetime import datetime, timedelta, timezone

import pytest

import story_notes as sn

NOW = datetime(2026, 12, 21, 6, 0, tzinfo=timezone.utc)


BATCHING = {"test_a_call_waits_for_a_batch_an_age_or_a_grave_story", "test_the_wait_survives_saving_and_only_top_stories_are_sent"}


@pytest.fixture(autouse=True)
def ask_at_once(request, monkeypatch):
    """Most tests are about the notes, not about when a call is worth making."""
    if request.node.name not in BATCHING:
        monkeypatch.setattr(sn, "MIN_BATCH", 1)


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

    def complete(self, prompt, max_tokens, task):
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


def test_identical_inputs_can_reuse_note_after_rekey():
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


def test_an_outage_does_not_use_up_a_storys_tries():
    class Silent(FakeModels):
        def complete(self, *args, **kwargs):
            from ai_drafts import NoReply
            raise NoReply("TimeoutError: slow")

    store = sn.empty_store()
    for hours in (0, 1, 2, 3):   # asked again an hour later, however long it lasts
        assert sn.write_notes(feed(), store, Silent(), NOW + timedelta(hours=hours)) == (0, 2)
    assert sn.write_notes(feed(), store, FakeModels(), NOW + timedelta(hours=3, minutes=30)) == (0, 0)
    assert sn.write_notes(feed(), store, FakeModels(), NOW + timedelta(hours=4)) == (2, 2)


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


def test_cli_rebuilds_news_index(tmp_path, monkeypatch):
    path, notes = tmp_path / "feed.json", tmp_path / "story-notes.json"
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    monkeypatch.setattr(sn, "now_utc", lambda: NOW)
    notes.write_text(json.dumps(store))
    path.write_text(json.dumps(feed()))
    assert sn.main(["--feed", str(path), "--notes", str(notes), "--attach-only"]) == 0
    news = json.loads((tmp_path / "news.json").read_text())
    assert any(event.get("note", {}).get("kind") == "ai" for event in news["events"])


def test_known_notes_are_saved_before_any_model_is_asked(tmp_path, monkeypatch):
    # A stopped step used to publish the feed without the notes it already had.
    import ai_drafts
    path, notes = tmp_path / "feed.json", tmp_path / "story-notes.json"
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    store["notes"].popitem()   # one story still needs a note, so a model is asked
    notes.write_text(json.dumps(store))
    path.write_text(json.dumps(feed()))

    class Stopped(FakeModels):
        def complete(self, *args, **kwargs):
            raise KeyboardInterrupt

    monkeypatch.setattr(sn, "now_utc", lambda: NOW)
    monkeypatch.setattr(ai_drafts, "Models", Stopped)
    with pytest.raises(KeyboardInterrupt):
        sn.main(["--feed", str(path), "--notes", str(notes)])
    assert sum("note" in event for event in json.loads(path.read_text())["events"]) == 1


def test_revision_tracks_report_versions_publisher_text_and_lead():
    for field, value in (("sourceVersion", "revision2"), ("summary", "Fire contained by crew."), ("title", "Revised")):
        store, f = sn.empty_store(), feed()
        sn.write_notes(f, store, FakeModels(), NOW)
        sn.attach(f, store)
        f["items"][0][field] = value
        assert sn.attach(f, store) == 1
        assert "note" not in f["events"][0] and f["events"][0]["key"] not in store["notes"]
        assert all("why" not in r for r in f["items"][:2])
        assert f["items"][1]["theatre"] == "gulf" and f["items"][1]["tag"] == "Other"
        assert "theatreBy" not in f["items"][1] and "tagBy" not in f["items"][1]
        assert sn.attach(f, store) == 1
    f["events"][1]["title"] = "The fund denies opening the office"
    assert sn.attach(f, store) == 0
    assert f["events"][1]["tag"] == "Other"


def test_rekey_with_one_common_url_is_not_a_match():
    store, f = sn.empty_store(), feed()
    sn.write_notes(f, store, FakeModels(), NOW)
    f["events"][0].update(key="rekey", items=[f["items"][0]["url"]])
    f["items"][0]["eventKey"] = "rekey"
    assert sn.attach(f, store) == 1
    assert "note" not in f["events"][0]
    assert len(store["notes"]) == 1


def test_input_links_cover_lead_latest_correction_and_publisher_excerpt():
    store, f, models = sn.empty_store(), feed(), FakeModels()
    event = f["events"][0]
    lead, correction = f["items"][:2]
    event["title"] = lead["title"]
    correction.update(correction={"previousVersion": "old"}, sourceVersion="fixed")
    for i in range(21):
        f["items"].append(dict(lead, url=f"https://example.com/{i}", title=f"New update {i}",
                               t=f"2026-12-21T04:{i:02}:00Z"))
    event["last"], event["size"] = f["items"][-1]["t"], 23
    event["summary"] = {"url": f["items"][4]["url"], "text": "Publisher context"}
    assert sn.write_notes(f, store, models, NOW) == (2, 2)
    assert sn.attach(f, store) == 2
    assert sn.write_notes(f, store, models, NOW) == (0, 0)
    assert sn.attach(f, store) == 2
    note = event["note"]
    assert note["at"] == sn.iso(NOW) and len(note["inputRevision"]) == 64
    assert [ref["url"] for ref in note["refs"]] == [
        lead["url"], f["items"][-1]["url"], correction["url"], f["items"][4]["url"]]
    assert note["refs"][2]["sourceVersion"] == "fixed"
    assert "New update 20" in models.prompts[0] and "Publisher context" in models.prompts[0]
    assert "New update 19" not in models.prompts[0]
    event["summary"]["text"] = "Publisher retracted the original statement"
    assert sn.attach(f, store) == 1


def test_holds_and_stale_editions_clear_notes_including_orphans(monkeypatch):
    for flags, holds in (({"curatedOnly": True}, "[]"), ({"coverage": {"servedStale": True}}, "[]"),
                         ({}, '["https://gulfnews.com/a"]'), ({}, "invalid")):
        monkeypatch.delenv("MENA_HELD_NEWS_URLS", raising=False)
        store, f = sn.empty_store(), feed()
        sn.write_notes(f, store, FakeModels(), NOW)
        sn.attach(f, store)
        f["items"] += [{"auto": True, "why": "Legacy draft"}, {"whyBy": "desk", "why": "Reviewed"}]
        f.update(flags)
        monkeypatch.setenv("MENA_HELD_NEWS_URLS", holds)
        assert sn.attach(f, store) == 0
        assert not store["notes"] and not any(e.get("note") for e in f["events"])
        assert not any(r.get("why") for r in f["items"][:-1])
        assert f["items"][-1]["why"] == "Reviewed"
        assert sn.write_notes(f, store, FakeModels(), NOW) == (0, 0)


def test_failed_or_disabled_model_does_not_restore_stale_material():
    store, f = sn.empty_store(), feed()
    sn.write_notes(f, store, FakeModels(), NOW)
    sn.attach(f, store)
    f["events"][0]["evidenceRevision"] = "next"
    assert sn.write_notes(f, store, FakeModels(error="429"), NOW) == (0, 1)
    assert sn.attach(f, store) == 1
    assert "why" not in f["items"][0]
    f["events"][0]["evidenceRevision"] = "correction"
    assert sn.write_notes(f, store, FakeModels(), NOW) == (1, 1)
    f["events"][0]["evidenceRevision"] = "newer"
    assert sn.write_notes(f, store, None, NOW) == (0, 0)
    assert sn.attach(f, store) == 1


def test_drafting_budget_and_quota_stop():
    f = feed()
    for i in range(20):
        key, url = str(i), f"https://example.com/{i}"
        f["events"].append(dict(f["events"][0], key=key, items=[url]))
        f["items"].append(dict(f["items"][0], eventKey=key, url=url))
    models = FakeModels()
    assert sn.write_notes(f, sn.empty_store(), models, NOW, max_calls=2)[1] == 16
    assert len(models.prompts) == 2
    assert sn.write_notes(f, sn.empty_store(), FakeModels(), NOW, budget=0) == (0, 0)
    assert sn.write_notes(f, sn.empty_store(), FakeModels(), NOW)[1] == 22      # a backlog is cleared in one run
    limited = FakeModels(error="HTTP 429")
    assert sn.write_notes(f, sn.empty_store(), limited, NOW)[1] == 8
    assert len(limited.prompts) == 1


def test_numbers_must_come_from_actual_publisher_text():
    f = feed()
    f["items"][0]["source"] = "France 24"
    for count in (24, 21):  # publisher and publication day
        reply = dict(GOOD["s1"], summary=GOOD["s1"]["summary"].replace("2 projectiles", f"{count} projectiles"))
        assert sn.valid_note(reply, f["events"][0], f["items"][:2]) is None


def test_a_note_may_not_state_a_mine_strike_as_fact():
    event = {"key": "k", "title": "Two tankers hit by naval mines in Hormuz"}
    note = lambda summary: sn.valid_note({"summary": summary, "why": "It could raise insurance costs for Gulf shippers."}, event, [])
    assert note("Two tankers caught fire in the Strait of Hormuz after hitting naval mines overnight.") is None
    assert note("Iran says two tankers caught fire in the Strait of Hormuz after hitting naval mines overnight.")
    assert "one side's claim" in sn.story_block("s1", event, [])
    assert "one side's claim" not in sn.story_block("s1", {"key": "k", "title": "Kuwait signs a power deal"}, [])


def test_the_model_overrides_the_headline_rule_on_whether_a_story_bears_on_risk():
    note = {"bearing": "no"}
    fair, strike, marked = {"severity": 1}, {"severity": 4}, {"severity": 1, "offTheatre": True}
    for row in (fair, strike):
        sn.fill_bearing(row, note)
    assert fair["offTheatre"] is True and "offTheatre" not in strike
    sn.fill_bearing(marked, {"bearing": "yes"})
    assert "offTheatre" not in marked
    # A note drafted before the question was asked changes nothing.
    before = {"severity": 1, "offTheatre": True}
    sn.fill_bearing(before, {})
    assert before == {"severity": 1, "offTheatre": True}
    # Withdrawing the note puts the rule's own answer back.
    sn.clear_overlays({"items": [fair, marked]})
    assert "offTheatre" not in fair and marked["offTheatre"] is True


def test_new_instructions_do_not_take_down_the_notes_already_up(monkeypatch):
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    before = json.loads(json.dumps(store["notes"]))
    monkeypatch.setattr(sn, "METHOD", "changed")
    assert sn.attach(feed(), store) == 2 and store["notes"] == before            # still up under the new instructions
    assert sn.write_notes(feed(), store, FakeModels(error="HTTP 500"), NOW) == (0, 2) and store["notes"] == before
    assert sn.write_notes(feed(), store, FakeModels(), NOW + timedelta(hours=7)) == (2, 2)
    assert {n["method"] for n in store["notes"].values()} == {"changed"}
    assert sn.write_notes(feed(), store, FakeModels(), NOW + timedelta(hours=8)) == (0, 0)


def test_a_note_keyed_with_the_prompt_is_kept_and_rekeyed():
    store, f = sn.empty_store(), feed()
    sn.write_notes(f, store, FakeModels(), NOW)
    for event, reports, _ in sn.prepare(f, store):
        note = store["notes"][event["key"]]
        note.pop("method")
        note["inputRevision"] = sn.input_revision(event, reports, sn.PROMPT)
    assert sn.attach(feed(), store) == 2 and sn.write_notes(feed(), store, FakeModels(), NOW) == (0, 0)


def many(count, severity=3):
    items = [{"url": f"https://gulfnews.com/{i}", "eventKey": f"key{i:07}", "title": f"Port story number {i} in Oman", "source": "Gulf News",
              "label": "regional", "t": "2026-12-21T02:00:00Z", "tag": "Shipping", "theatre": "gulf"} for i in range(count)]
    events = [{"key": r["eventKey"], "title": r["title"], "theatre": "gulf", "tag": "Shipping", "severity": severity, "size": 1,
               "last": r["t"], "items": [r["url"]]} for r in items]
    return {"events": events, "items": items}


def test_a_call_waits_for_a_batch_an_age_or_a_grave_story():
    store, models = sn.empty_store(), FakeModels(replies={})
    assert sn.write_notes(many(2), store, models, NOW) == (0, 0) and not models.prompts
    assert sn.write_notes(many(2), store, models, NOW + timedelta(minutes=30)) == (0, 0)
    sn.write_notes(many(2), store, models, NOW + timedelta(minutes=46))
    assert len(models.prompts) == 1 and store["waiting"] == {}
    sn.write_notes(many(sn.MIN_BATCH), sn.empty_store(), models, NOW)
    assert len(models.prompts) == 2
    sn.write_notes(many(1, severity=5), sn.empty_store(), models, NOW)
    assert len(models.prompts) == 3


def test_the_wait_survives_saving_and_only_top_stories_are_sent(tmp_path):
    store, models, path = sn.empty_store(), FakeModels(replies={}), tmp_path / "notes.json"
    sn.write_notes(many(2), store, models, NOW)
    path.write_text(json.dumps(store))
    store = sn.load_store(path)
    sn.write_notes(many(2), store, models, NOW + timedelta(minutes=46))
    assert len(models.prompts) == 1
    models = FakeModels(replies={})
    _, attempted = sn.write_notes(many(sn.TOP_STORIES + 20), sn.empty_store(), models, NOW)
    assert attempted == sn.TOP_STORIES
    assert not any(f"number {sn.TOP_STORIES} " in p for p in models.prompts)
