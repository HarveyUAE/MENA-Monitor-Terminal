"""Replay the actual collector, reader history, index and automated evidence gates."""
from datetime import datetime, timedelta, timezone

import fetch_feeds as f
import hormuz_memory
import news_evidence as evidence
import news_index

NOW = datetime(2026, 12, 25, 12, tzinfo=timezone.utc)
CLOSE = "Iran closes Strait of Hormuz"
DENY = "Iran denies closing the Strait of Hormuz"


def row(n, title, grade="A1", hour=0):
    return dict(title=title, source=f"Paper {n}", url=f"https://{n}.example/news", grade=grade,
                label="regional", theatre="hormuz", tag="Shipping", t=f.iso(NOW + timedelta(hours=hour)))


def edition(items, previous=None, check=4):
    previous = previous or {}
    old = previous.get("items", [])
    now = NOW + timedelta(hours=check)
    events = f.enrich(items, now, previous_items=old)
    evidence.prepare(items, events, old, previous.get("events", []), f.iso(now))
    return dict(items=items, events=events, lastSuccessfulCheck=f.iso(now))


def test_dispute_removes_confirmation_and_survives_refresh_expiry_and_lead_rotation():
    def rows():
        return [row(1, CLOSE), row(2, CLOSE + " amid tensions", hour=1)]
    before = edition(rows())
    assert before["events"][0]["evidence"]["status"] == "confirmed"
    active = edition([*rows(), row(3, DENY, hour=2)], before, 5)
    e, = active["events"]
    proof = e["evidence"]
    assert proof["status"] == "disputed" and proof["confirmers"] == []
    assert e["score"] < before["events"][0]["score"]
    assert not any(p["kind"] == "confirmation" for p in e["timeline"])
    assert e["impact"]["scenarios"] == []
    assert not hormuz_memory.usable(e)
    assert proof["contest"]["challengeVersion"] == active["items"][2]["sourceVersion"]
    assert active["items"][2]["claimRole"] == "related"
    assert [r["kind"] for r in e["changeLog"]].count("dispute") == 1
    assert news_index.build(active)["events"][0]["evidence"]["contest"] == proof["contest"]
    repeat = edition([*rows(), row(3, DENY, hour=2)], active, 6)
    assert repeat["events"][0]["changeLog"] == e["changeLog"]
    assert repeat["events"][0]["materialRevision"] == e["materialRevision"]
    after = edition([row(1, CLOSE, "C3"), row(4, "Iran closed Strait of Hormuz", hour=3)], repeat, 7)
    remaining = after["events"][0]
    assert remaining["evidence"]["contest"] == {"state": "unresolved", "scope": "Closure"}
    assert remaining["evidence"]["status"] == "disputed"
    assert not remaining.get("changeLog")
    later = edition([row(5, CLOSE, hour=20)], after, 21)
    assert "contest" not in later["events"][0]["evidence"]


def test_event_is_not_confirmed_by_disputed_carrier_when_paraphrase_leads():
    for title in (CLOSE + " amid tensions", CLOSE + " to shipping", CLOSE + " amid growing tensions"):
        feed = edition([row(1, CLOSE, "C3"), row(2, DENY, "C3", 1), row(3, title, hour=2)])
        assert all(e["evidence"]["status"] != "confirmed" for e in feed["events"])
        assert all(r.get("contested") for r in feed["items"])


def test_cross_story_challenge_advances_material_cursor_without_moving_or_copying_the_claim(monkeypatch):
    # The two reports usually share a story (below). This is the edition in which they did not.
    monkeypatch.setattr(f.same_event, "groups", lambda edition, *_, **__: [[i] for i in range(len(edition.reports))])
    title = "Death toll rises to three in airstrike on Iraq’s Jurf Al-Sakhr"
    before = edition([row(1, title)])
    active = edition([row(1, title), row(2, "Iraq finds no evidence of Jurf al-Sakhar airstrike", hour=2)], before, 5)
    assert len(active["events"]) == 2
    e = next(e for e in active["events"] if e["title"] == title)
    old = before["events"][0]
    assert e["eventId"] == old["eventId"] and e["evidenceSources"] == old["evidenceSources"]
    assert e["materialRevision"] != old["materialRevision"] and e["evidenceRevision"] != old["evidenceRevision"]
    assert e["changeLog"][0]["kind"] == "dispute"
    for r in active["items"]:
        r["approvedUpdate"] = {"kind": "reviewed-claim", "text": r["title"]}
    assert not evidence.scoped_updates(active["items"], active["events"], "")
    assert f.contested_urls(active) == {r["url"] for r in active["items"]}


def test_a_strike_and_its_denial_make_one_disputed_story():
    event, = edition([row(1, "Death toll rises to three in airstrike on Iraq’s Jurf Al-Sakhr"),
                      row(2, "Iraq finds no evidence of Jurf al-Sakhar airstrike", hour=2)])["events"]
    assert event["size"] == 2 and event["evidence"]["status"] == "disputed"


def test_a_newer_toll_does_not_take_the_dispute_off_a_story():
    event, = edition([row(1, "Death toll rises to three in airstrike on Iraq’s Jurf Al-Sakhr"),
                      row(2, "Iraq finds no evidence of Jurf al-Sakhar airstrike", hour=2),
                      row(3, "Five killed in airstrike on Iraq’s Jurf Al-Sakhr", hour=3)])["events"]
    assert event["evidence"]["status"] == "disputed"


def test_only_direct_numbered_correction_can_supply_the_official_amendment():
    direct = dict(row(1, "UKMTO #267 · Attack · Gulf of Oman"), source="UKMTO", label="official",
                  url="https://www.ukmto.org/267", summary="UPDATE 001: The tanker was not struck. A tug was hit.")
    event = edition([dict(direct)])["events"][0]
    assert event["evidence"]["amendment"] == {"label":"UKMTO update 001", "sourceId":evidence.digest(direct["url"])}
    assert event["timeline"][0]["t"] == direct["t"]
    assert not event["impact"]["scenarios"]
    for patch in (dict(url="https://other.example/267"), dict(summary="UPDATE 001: The crew are safe.")):
        assert "amendment" not in edition([dict(direct, **patch)])["events"][0]["evidence"]


def test_unchanged_paraphrase_cannot_regain_confirmation_after_both_sources_leave():
    title = CLOSE + " amid growing tensions"
    prior = edition([row(1, CLOSE, "C3"), row(2, DENY, "C3", 1), row(3, title, hour=2)])
    for check in (5, 6):
        prior = edition([row(3, title, hour=2), row(4, CLOSE + " amid rising tensions", hour=3)], prior, check)
        event, = prior["events"]
        assert event["evidence"]["status"] == "reported"
        assert event["evidence"]["withheld"]
        assert not hormuz_memory.usable(event)
        assert not prior["items"][1].get("contestedCarrier")
    changed = edition([row(3, "Iran reopens Strait of Hormuz", hour=4)], prior, 7)
    assert not changed["items"][0].get("contested")
