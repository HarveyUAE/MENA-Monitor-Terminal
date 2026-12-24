import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import ai_usage
import hormuz_memory as hm
from ai_drafts import iso

NOW = datetime(2026, 12, 24, 12, tzinfo=timezone.utc)
UID = "9ab667fe-666c-46f7-9c98-b8874197cabd"


def at(hours):
    return iso(NOW + timedelta(hours=hours))


def notice(n=267, text="The CSO has reported the tanker has been struck", hours=-4, kind="Attack"):
    return {"scope": "hormuz", "reports": [{"source": "ukmto", "recordId": f"ukmto:{n}", "title": f"UKMTO #{n} · {kind} · Gulf of Oman",
            "excerpt": text, "publishedAt": at(hours), "url": f"https://www.ukmto.org/recent-incidents#{UID}"}]}


def event(title, key="e1", independent=2, hours=-1, grades=None, **extra):
    return {"key": key, "eventId": key, "title": title, "first": at(hours), "last": at(hours), "sources": ["Reuters"],
            "items": [f"https://example.com/{key}"], "grades": grades or {"C3": 1},
            "evidence": {"independentCount": independent, "official": False, "partisanOnly": False}, **extra}


def fact(status="confirmed", now="Two tankers were hit.", hours=-3, firm=True, url="https://example.com/f"):
    return {"id": "f1", "theatre": "hormuz", "topic": "t", "status": status, "now": now, "changedAt": at(hours), "firm": firm,
            "refs": [{"title": "t", "url": url, "publisher": "Reuters", "publishedAt": at(hours)}]}


def ports(current, through="2026-12-20"):
    return {"ok": True, "through": through, "rows": [{"name": "Strait of Hormuz", "current": current, "prior": 26}]}


def run(*steps, holds=frozenset()):
    """Each step is a dict of inputs, a quarter of an hour apart. The first only sets the baseline."""
    store = {}
    for n, step in enumerate(({"events": True}, *steps)):
        store = hm.update(store, {"events": step.get("notices", [])}, {"events": step.get("wire", [])}, {"facts": step.get("facts", [])},
                          step.get("ports", {}), NOW + timedelta(minutes=15 * n), holds)
    return store


def changes(store):
    return [(h["level"], h["change"]) for h in store["history"]]


def test_the_first_run_is_a_baseline_and_repeats_are_only_counted():
    first = hm.update({}, {"events": [notice()]}, {"events": [event("Iraq halts oil exports after tanker attacks")]}, {}, {}, NOW)
    assert first["history"] == [] and len(first["records"]) == 2
    again = hm.update(first, {"events": [notice()]}, {"events": [event("Iraq halts oil exports after tanker attacks")]}, {}, {}, NOW)
    assert again["history"] == [] and again["counts"][at(0)[:10]]["unchanged"] == 2


def test_a_corrected_notice_keeps_what_it_said_before():
    fixed = notice(text="UPDATE 001: UKMTO has confirmed the tanker was not struck.", hours=-2)
    store = run({"notices": [notice()]}, {"notices": [notice(), fixed]}, {"notices": [notice(), fixed]})
    assert changes(store) == [("material", "new notice"), ("material", "corrected")]
    assert "has been struck" in store["history"][1]["before"]
    assert store["records"]["notice:267"]["corrected"] is True


def test_a_reworded_fact_is_not_a_change():
    store = run({"facts": [fact()]}, {"facts": [fact(now="Two tankers have been hit.")]},
                {"facts": [fact(now="Three tankers: 3 were hit.", hours=-1)]})
    assert changes(store) == [("material", "new fact"), ("detail", "new figures")]


def test_a_status_the_model_rejudged_on_the_same_reports_is_only_a_detail():
    assert changes(run({"facts": [fact()]}, {"facts": [fact("disputed")]}))[-1] == ("detail", "confirmed to disputed, same reports")
    assert changes(run({"facts": [fact()]}, {"facts": [fact("disputed", hours=-1)]}))[-1] == ("material", "confirmed to disputed")


def test_a_fact_resting_on_a_known_notice_is_not_counted_twice():
    url = f"https://www.ukmto.org/recent-incidents?incident={UID}"
    assert changes(run({"notices": [notice()], "facts": [fact(url=url)]})) == [("material", "new notice"), ("detail", "new fact")]


def test_one_weak_report_is_a_detail_until_others_support_it():
    title = "Iraq halts oil exports after tanker attacks"
    assert changes(run({"wire": [event(title, independent=1)]}, {"wire": [event(title)]})) == [
        ("detail", "new report"), ("material", "now supported")]
    partisan = event(title, grades={"B3": 1})
    partisan["evidence"]["partisanOnly"] = True
    assert changes(run({"wire": [partisan]})) == [("detail", "new report")]


def test_a_cluster_that_moves_on_to_a_known_story_does_not_log_it_again():
    known, other = "Iraq halts oil exports after tanker attacks", "UN reports clear progress on Hormuz mechanism"
    store = run({"wire": [event(known, "a"), event(other, "b")]}, {"wire": [event(known, "b")]})
    assert changes(store) == [("material", "new report")] * 2


def test_one_headline_in_two_clusters_is_logged_once():
    title = "Iraq halts oil exports after tanker attacks"
    old = event(title, "a", hours=-100)
    assert changes(run({"wire": [old]}, {"wire": [old, event(title, "b")]})) == [("material", "new report")]


def test_opposite_reports_on_the_same_exports_point_at_each_other():
    store = run({"wire": [event("Iraqi oil exports continue despite Basra tanker attacks", "a")]},
                {"wire": [event("Iraq halts oil exports after tankers targeted off Basra", "b")]})
    assert store["history"][1]["contradicts"] == ["wire:a"]


def test_a_press_report_of_a_notified_attack_is_a_detail_but_another_country_is_not():
    store = run({"notices": [notice()], "wire": [event("Tanker struck by projectile off Oman's Shinas coast", "a"),
                                                 event("Oil tanker targeted by drone at Basra port", "b")]})
    assert changes(store) == [("material", "new notice"), ("detail", "new report"), ("material", "new report")]


def test_daily_mine_claims_are_one_standing_claim():
    store = run({"wire": [event("IRGC says two tankers hit mines in Hormuz", "a")]}, {"wire": [event("Four more violating tankers explode in Strait of Hormuz", "b")]})
    assert changes(store) == [("detail", "standing claim")]


@pytest.mark.parametrize("title", ["Israeli blockade of Gaza halts aid", "Houthi missile hits Saudi port", "Oil prices steady as Hormuz attacks continue",
                                   "Iran war live: tankers hit in Hormuz", "Egypt halts wheat exports"])
def test_other_stories_are_left_out(title):
    assert hm.topic_of(title) is None


def test_a_live_page_is_read_through_its_first_plain_report():
    live = event("Iran war live: day 200", timeline=[{"title": "Iraq halts oil exports off Basra", "url": "https://example.com/x", "source": "AFP", "t": at(-1)}])
    entry = run({"wire": [live]})["history"][0]
    assert entry["text"].startswith("Iraq halts") and entry["refs"][0]["url"] == "https://example.com/x"


def test_transits_are_material_only_when_they_move():
    store = run({"ports": ports(26, "2026-12-13")}, {"ports": ports(26)}, {"ports": ports(12, "2026-12-27")}, {"ports": ports(12, "2026-12-27")})
    assert changes(store) == [("detail", "weekly transits"), ("material", "weekly transits")]


def test_a_missing_input_leaves_its_record_alone_and_holds_withdraw_an_entry():
    step = {"wire": [event("Iraq halts oil exports after tanker attacks")]}
    kept = run(step, {})
    assert "wire:e1" in kept["records"] and len(kept["history"]) == 1
    held = hm.update(kept, {}, {}, {}, {}, NOW + timedelta(hours=1), frozenset({"https://example.com/e1"}))
    assert held["records"] == {} and held["history"] == []


def test_old_matters_leave_the_records_before_the_history():
    store = run({"notices": [notice()]})
    later = hm.update(store, {}, {}, {}, {}, NOW + timedelta(days=20))
    assert later["records"] == {} and len(later["history"]) == 1
    assert hm.update(later, {}, {}, {}, {}, NOW + hm.KEEP + timedelta(days=1))["history"] == []


def test_an_unreadable_store_is_not_written_over(tmp_path, monkeypatch):
    (tmp_path / hm.OUTPUT).write_text("{broken")
    monkeypatch.setattr(sys, "argv", ["hormuz_memory.py", "--data", str(tmp_path)])
    with pytest.raises(SystemExit):
        hm.main()
    assert (tmp_path / hm.OUTPUT).read_text() == "{broken"


def test_usage_adds_up_by_day_and_never_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["scripts/facts.py"])
    monkeypatch.delenv("AI_USAGE_DIR", raising=False)
    ai_usage.record("check", "m", "flex", {})
    assert not list(tmp_path.iterdir())
    monkeypatch.setenv("AI_USAGE_DIR", str(tmp_path))
    ai_usage.record("check", "m", "flex", {"prompt_tokens": 10, "total_tokens": 25}, NOW - timedelta(days=60))
    for _ in range(2):
        ai_usage.record("check", "m", "flex", {"prompt_tokens": 100, "total_tokens": 160}, NOW)
    store = json.loads((tmp_path / "facts.json").read_text())
    assert store["days"] == {"2026-12-24": {"check|m|flex": {"calls": 2, "in": 200, "out": 120}}}
    assert ai_usage.totals(tmp_path, "2026-12-24") == {("facts", "check", "m", "flex"): {"calls": 2, "in": 200, "out": 120}}
    (tmp_path / "facts.json").write_text("{broken")
    ai_usage.record("check", "m", "flex", None, NOW)


def test_the_exposure_table_adds_up_and_names_its_source():
    table = json.loads((Path(hm.ROOT) / "data/hormuz-exposure.json").read_text())
    assert table["source"]["url"].startswith("https://www.iea.org/") and len(table["countries"]) == 7
    for row in table["countries"]:
        assert row["bypass"] and abs(row["crude"] + row["products"] - row["total"]) <= .011
