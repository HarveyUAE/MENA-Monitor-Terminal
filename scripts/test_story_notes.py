import json
from datetime import datetime, timedelta, timezone

import pytest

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
    "s1": {"why": "Attacks on merchant ships in Hormuz can raise war-risk insurance and slow Gulf energy exports."},
    "s2": {"why": "It could deepen ties between Saudi investors and partners in Tokyo for Gulf deals."},
}


def many(extra):
    f = feed()
    for i in range(extra):
        key, url = str(i), f"https://example.com/{i}"
        f["events"].append(dict(f["events"][0], key=key, items=[url]))
        f["items"].append(dict(f["items"][0], eventKey=key, url=url))
    return f


class FakeModels:
    available = True

    def __init__(self, replies=None, error=None):
        self.prompts, self.replies, self.error = [], replies or GOOD, error

    def complete(self, prompt, max_tokens, task):
        self.prompts.append(prompt)
        if self.error:
            raise RuntimeError(self.error)
        return json.dumps({"stories": [dict(self.replies[sid], id=sid) for sid in self.replies if f"[{sid}]" in prompt]}), "google/test"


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
    assert "summary" not in hormuz["note"]            # what happened is told in the publisher's words
    assert gn["why"] == gc["why"] == hormuz["note"]["why"] and gn["whyBy"] == "ai"
    assert (gc["tag"], gc["theatre"], pif["tag"]) == ("Other", "gulf", "Other")   # the rules' choices stand


def test_only_the_leading_stories_are_asked_about():
    f = many(20)
    models = FakeModels()
    sn.write_notes(f, sn.empty_store(), models, NOW)
    assert len(models.prompts) == 1 and f"[s{sn.TOP_STORIES}]" in models.prompts[0] and f"[s{sn.TOP_STORIES + 1}]" not in models.prompts[0]


def test_another_outlet_repeating_the_story_does_not_buy_a_new_line_but_a_correction_does():
    store, f = sn.empty_store(), feed()
    f["events"][0]["title"] = f["items"][0]["title"]
    sn.write_notes(f, store, FakeModels(), NOW)
    extra = dict(f["items"][0], url="https://example.com/x", source="Example", title="Bulk carrier hit, reports say", summary="", t="2026-12-21T05:00:00Z")
    f["items"].append(extra)
    f["events"][0].update(size=3, last=extra["t"], evidenceRevision="next")
    assert sn.write_notes(f, store, FakeModels(), NOW) == (0, 0)
    for change in ({"title": "UPDATE 001: bulk carrier was not struck"}, {"label": "official"}, {"summary": "UKMTO corrected its first account."}):
        g, kept = json.loads(json.dumps(f)), json.loads(json.dumps(store))
        g["items"][-1].update(change)
        assert sn.write_notes(g, kept, FakeModels(), NOW) == (1, 1), change
    g = json.loads(json.dumps(f))
    g["events"][0]["severity"] = 5
    assert sn.attach(g, json.loads(json.dumps(store))) == 1


def test_a_line_is_written_again_after_six_hours_and_gone_after_nine():
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    at = lambda hours: NOW + timedelta(hours=hours)
    assert sn.write_notes(feed(), store, FakeModels(), at(5)) == (0, 0)
    assert sn.write_notes(feed(), store, FakeModels(error="HTTP 500"), at(7)) == (0, 2) and len(store["notes"]) == 2
    sn.prune(store, at(10))
    assert not store["notes"]


def test_a_name_that_no_report_mentions_is_refused():
    f = feed()
    check = lambda why: sn.valid_note({"why": why}, f["events"][0], f["items"][:2])
    assert check("Attacks on merchant ships in Hormuz can raise war-risk insurance.")
    assert check("Attacks in the Arabian Peninsula could raise insurance costs for ships.")
    assert check("Iran and Hezbollah may respond, which could raise insurance costs for ships.") is None
    assert check("Tehran could exploit this, which could raise insurance costs for ships.") is None
    assert check("Attacks blamed on Ansar al-Sharia could raise war-risk insurance for ships.") is None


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
    bad = {"s1": {"why": "A hit by 40 projectiles could raise war-risk insurance for ships in Hormuz."},
           "s2": dict(GOOD["s2"], why="See https://example.com for why this matters to Gulf investors and deals.")}
    store = sn.empty_store()
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW) == (0, 2)
    assert set(store["failed"]) == {"aaa1111111", "bbb2222222"}
    # Retried every two hours, and given up after three attempts.
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW + timedelta(hours=1)) == (0, 0)
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW + timedelta(hours=2)) == (0, 2)
    assert sn.write_notes(feed(), store, FakeModels(bad), NOW + timedelta(hours=4)) == (0, 2)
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
    store["notes"] = {"old": {"at": "2026-11-01T00:00:00Z"}, "new": {"at": "2026-12-21T00:00:00Z"}}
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


def test_a_line_comes_down_when_what_it_rests_on_changes():
    for row, field, value in ((1, "sourceVersion", "revision2"), (1, "summary", "Fire contained by crew."), (1, "title", "Revised")):
        store, f = sn.empty_store(), feed()
        sn.write_notes(f, store, FakeModels(), NOW)
        assert sn.attach(f, store) == 2
        f["items"][row][field] = value   # the lead: no headline matches the event's, so the newest report stands for it
        assert sn.attach(f, store) == 1
        assert "note" not in f["events"][0] and f["events"][0]["key"] not in store["notes"]
        assert all("why" not in r for r in f["items"][:2])
    f["events"][1]["title"] = "The fund denies opening the office"
    assert sn.attach(f, store) == 0


def test_rekey_with_one_common_url_is_not_a_match():
    store, f = sn.empty_store(), feed()
    sn.write_notes(f, store, FakeModels(), NOW)
    f["events"][0].update(key="rekey", items=[f["items"][0]["url"]])
    f["items"][0]["eventKey"] = "rekey"
    assert sn.attach(f, store) == 1
    assert "note" not in f["events"][0]
    assert len(store["notes"]) == 1


def test_a_line_rests_on_the_lead_its_summary_the_newest_correction_and_the_official_report():
    f = feed()
    event, base = f["events"][0], f["items"][0]
    rows = [dict(base, url=f"https://example.com/{i}", title=f"New update {i}", summary="", t=f"2026-12-21T04:{i:02}:00Z") for i in range(20)]
    rows[3]["title"] = event["title"]
    rows[5]["title"] = "UKMTO corrects its account"
    rows[7]["label"] = "official"
    event["summary"] = {"url": rows[9]["url"], "text": "Publisher context"}
    picked = sn.select_reports(event, rows)
    assert [r["url"][-1] for r in picked] == ["3", "9", "5", "7"]
    assert "Publisher context" in sn.story_block("s1", event, picked)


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
    f["events"][0]["severity"] = 5
    assert sn.write_notes(f, store, FakeModels(error="429"), NOW) == (0, 1)
    assert sn.attach(f, store) == 1
    assert "why" not in f["items"][0]
    f["events"][0]["severity"] = 3
    assert sn.write_notes(f, store, FakeModels(), NOW) == (1, 1)
    f["events"][0]["severity"] = 2
    assert sn.write_notes(f, store, None, NOW) == (0, 0)
    assert sn.attach(f, store) == 1


def test_a_spent_budget_starts_no_call():
    assert sn.write_notes(many(3), sn.empty_store(), FakeModels(), NOW, budget=0) == (0, 0)


def test_numbers_must_come_from_actual_publisher_text():
    f = feed()
    f["items"][0]["source"] = "France 24"
    for count in (24, 21):  # publisher and publication day
        reply = {"why": f"A strike by {count} projectiles could raise insurance costs for ships in Hormuz."}
        assert sn.valid_note(reply, f["events"][0], f["items"][:2]) is None


def test_a_note_may_not_state_a_mine_strike_as_fact():
    event = {"key": "k", "title": "Two tankers hit by naval mines in Hormuz"}
    note = lambda why: sn.valid_note({"why": why}, event, [{"url": "https://a.test/1", "title": event["title"] + ", Iran says", "source": "Outlet"}])
    assert note("Two tankers hitting naval mines in Hormuz could raise insurance costs.") is None
    assert note("Iran says two tankers hit naval mines in Hormuz, which could raise insurance costs.")
    assert "one side's claim" in sn.story_block("s1", event, [])
    assert "one side's claim" not in sn.story_block("s1", {"key": "k", "title": "Kuwait signs a power deal"}, [])


def test_what_an_earlier_version_changed_is_put_back():
    row = {"theatre": "iran", "theatreBy": "ai", "offTheatre": True, "aiOverrides": {"theatre": "gulf", "offTheatre": False}}
    sn.clear_overlays({"items": [row]})
    assert row == {"theatre": "gulf"}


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


def test_a_line_the_facts_contradict_is_forgotten_and_does_not_come_back(tmp_path, monkeypatch):
    import facts
    path, notes = tmp_path / "feed.json", tmp_path / "story-notes.json"
    store = sn.empty_store()
    sn.write_notes(feed(), store, FakeModels(), NOW)
    notes.write_text(json.dumps(store))
    path.write_text(json.dumps(feed()))
    monkeypatch.setattr(sn, "now_utc", lambda: NOW)
    original = facts.finder
    monkeypatch.setattr(facts, "finder", lambda *_: lambda where, *__: where == "story:aaa1111111")
    run = lambda: sn.main(["--feed", str(path), "--notes", str(notes), "--attach-only"])
    run()
    monkeypatch.setattr(facts, "finder", original)   # the next list of facts finds nothing to say about it
    run()
    first, second = json.loads(path.read_text())["events"]
    assert "note" not in first and "note" in second
    assert sn.write_notes(feed(), json.loads(notes.read_text()), FakeModels(), NOW) == (1, 1)   # a new line may be written at once
