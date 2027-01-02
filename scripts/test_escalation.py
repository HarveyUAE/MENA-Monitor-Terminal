"""The large-scale campaign rule (escalation.py) and what it changes. The replay uses the feed of 1-2 January 2027."""
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

import deep_brief as deep
import escalation
import owner_alerts as alerts
import refresh_risk as risk
import scenario_shadow as ss
import theatre_levels as levels
from test_publish_snapshot import commit, git, publish, published, repos  # noqa: F401
from test_refresh_risk import scenario_review, scenario_set
from test_state_levels import rows as rows_for

FIXTURES = Path(__file__).parent / "fixtures"
ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2027, 1, 2, 8, tzinfo=timezone.utc)


def replay(name, previous=None):
    feed = json.loads((FIXTURES / f"escalation-{name}.json").read_text(encoding="utf-8"))
    return escalation.detect(feed["items"], feed["events"], previous, escalation.parse_time(feed["now"]))


# --- the permanent replay

def test_replay_of_the_january_strikes():
    assert replay("2100")["active"] is False
    first = replay("2346")
    assert first["active"] and first["since"] == "2027-01-01T22:04:51Z" and first["newsrooms"] >= 8
    later = replay("0800", first)
    assert later["active"] and later["since"] == first["since"] and later["set"] == "iran"
    assert later["reach"] == ["SA", "AE", "QA", "KW", "BH"] and later["attackers"] == ["US", "IL"]
    assert later["theatres"] == ["iran"] and later["leadEventId"] and 0 < len(later["refs"]) <= 5
    assert replay("0800")["active"], "a first run with no earlier file finds it too"


def test_it_ends_two_days_after_the_last_report_and_remembers_it():
    state = replay("0800")
    last = escalation.parse_time(state["lastMet"])
    assert escalation.detect([], [], state, last + timedelta(hours=48))["active"]
    over = escalation.detect([], [], state, last + timedelta(hours=49))
    assert over["active"] is False and over["last"]["since"] == state["since"] and "active" not in over["last"]
    assert escalation.detect([], [], over, last + timedelta(hours=50))["last"] == over["last"]


# --- what must not count

@pytest.mark.parametrize("title", [
    "Fresh US strikes in Iran add to risks for Gulf energy trade",       # republished in December from September
    "Trump weighs strikes on Iran",
    "US threatens to strike Iran",
    "US denies it struck Iran",
    "Did Israel strike Iran?",
    "How the US struck Iran last June",
    "US strikes Iran-backed militias in Iraq",
    "US forces strike Iranian tanker off Oman",
    "Iran strikes Israel",
])
def test_talk_plans_and_other_targets_are_not_strikes(title):
    campaign = escalation.CAMPAIGNS[0]
    assert not escalation.happened(title, campaign, escalation._patterns(campaign))


def rows(count, hours=1.0, title="US and Israel strike Iran", grade="B2"):
    names = ["Reuters", "AFP", "Associated Press", "BBC", "Al Jazeera", "CNN", "Bloomberg", "The National", "Arab News", "France 24"]
    return [{"title": f"{title}, {name} says", "url": f"https://example.org/{n}", "source": name, "grade": grade, "label": "global",
             "t": risk.iso(NOW - timedelta(hours=hours) + timedelta(minutes=n))} for n, name in enumerate(names[:count])]


def test_the_thresholds():
    assert escalation.detect(rows(8), [], None, NOW)["active"]
    assert not escalation.detect(rows(7), [], None, NOW)["active"]
    assert not escalation.detect(rows(8, grade="C3"), [], None, NOW)["active"], "four must be B3 or better"
    spread = rows(8)
    spread[0]["t"] = risk.iso(NOW - timedelta(hours=9))
    assert not escalation.detect(spread, [], None, NOW)["active"], "within six hours"


def test_a_held_report_is_never_counted():
    held = rows(8)
    assert not escalation.detect(held, [], None, NOW, holds=frozenset({escalation.moderation_url(held[0]["url"])}))["active"]


def test_the_run_writes_the_file_and_skips_a_stale_feed(tmp_path):
    feed = {"items": rows(8), "events": [], "lastSuccessfulCheck": risk.iso(NOW)}
    (tmp_path / "feed.json").write_text(json.dumps(feed))
    assert escalation.run(tmp_path, NOW, frozenset())["active"]
    assert escalation.read_active(tmp_path)["since"] and escalation.current(tmp_path, NOW)
    assert not escalation.current(tmp_path, NOW + timedelta(hours=7)), "a file nobody renews stops counting"
    assert escalation.run(tmp_path, NOW + timedelta(hours=2), frozenset()) is None
    (tmp_path / "escalation.json").write_text("{broken")
    assert escalation.current(tmp_path, NOW) is None


# --- what it changes

def campaign(**extra):
    return {"version": 1, "checkedAt": risk.iso(NOW), "active": True, "since": "2027-01-01T22:04:51Z",
            "lastMet": risk.iso(NOW - timedelta(hours=1)), "set": "iran", "attackers": ["US", "IL"], "theatres": ["iran"],
            "newsrooms": 23, "reach": ["SA", "BH"], "refs": [], **extra}


def test_levels_move_once_and_nothing_is_lowered():
    snap = {"levelsMethod": levels.METHOD, "theatres": {"iran": {"level": 4}, "gulf": {"level": 2}},
            "states": {"SA": {"level": 4, "line": "own"}}}
    assert escalation.escalate(snap, campaign(), NOW)
    iran = snap["theatres"]["iran"]
    assert (iran["level"], iran["prev"], iran["trend"], iran["lastMet"]["5"]) == (5, 4, "up", campaign()["lastMet"])
    assert iran["line"] == "US and Israeli strikes on Iran since 2 January, reported by 23 newsrooms."
    assert (snap["states"]["SA"]["level"], snap["states"]["SA"]["line"]) == (4, "own")
    assert (snap["states"]["BH"]["level"], snap["states"]["BH"]["underFire"]) == (3, True)
    assert snap["theatres"]["gulf"]["level"] == 3
    assert not escalation.escalate(snap, campaign(), NOW + timedelta(minutes=15)), "stamped once"


def test_the_strait_rule_leaves_a_state_under_fire_alone():
    row = {"level": 3, "own": 1, "underFire": True, "line": "Reported under Iranian fire since 2 January.", "reasons": [escalation.UNDER_FIRE]}
    states = {"BH": dict(row)}
    levels.with_strait(states, {"chokepoints": {"hormuz": {"ladder": "Restricted"}}}, NOW, {"BH": dict(row)})
    assert states["BH"]["line"] == row["line"] and states["BH"]["level"] == 3


def test_the_levels_are_set_without_a_model(tmp_path):
    doc = {"cols": {"snapshot": [["latest", {"levelsMethod": levels.METHOD, "theatres": {"iran": {"level": 4}}, "states": {}}]]}}
    risk.settle_escalation(doc, tmp_path, campaign(), NOW)
    assert levels.snapshot_of(doc)["theatres"]["iran"]["level"] == 5
    assert (tmp_path / "level-history.json").exists()


def test_reviews_come_sooner_and_old_analysis_is_overtaken():
    assert risk.level_interval({}, {}, campaign()) == timedelta(hours=2)
    assert risk.level_interval({}) == timedelta(hours=4)
    assert risk.text_overtaken("iran", {"textAssessedAt": "2027-01-01T06:00:00Z"}, campaign())
    assert not risk.text_overtaken("iran", {"textAssessedAt": "2027-01-02T06:00:00Z"}, campaign())
    assert not risk.text_overtaken("red", {}, campaign()) and not risk.text_overtaken("iran", {}, None)


@pytest.mark.parametrize("ladder", ["Restricted", "Open"])
def test_a_gulf_state_stays_on_the_map_during_a_campaign(monkeypatch, ladder):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    report = {"id": 1, "title": "Drone seen over Manama", "url": "https://example.org/b", "publisher": "Blog", "grade": "E5",
              "label": "aggregator", "origin": "Blog", "publishedAt": risk.iso(NOW), "severity": 4,
              "note": ""}
    evidence = {key: rows_for(key, 10 * n + 10) for n, key in enumerate(levels.STATE_IDS)} | {"BH": [report]}
    reply = {key: {"level": 4, "criterion": "Strikes", "refs": [r["id"] for r in evidence[key]]} for key in levels.STATE_IDS}
    reply["BH"] = {"level": 1, "criterion": "Calm", "refs": [1]}
    model = Mock()
    model.complete.return_value = json.dumps({"theatres": reply}), "test"
    snapshot = {"chokepoints": {"hormuz": {"ladder": ladder}}}
    assert "BH" not in risk.state_levels({}, evidence, model, NOW, [], {}, snapshot)
    out = risk.state_levels({}, evidence, model, NOW, [], {}, snapshot, campaign())
    if ladder == "Open":
        assert "BH" not in out, "only where the strait sets a minimum"
    else:
        assert out["BH"]["unconfirmed"] and out["BH"]["level"] == 3 and out["BH"]["line"].startswith(levels.UNCONFIRMED)


# --- the scenario step

def refs(*origins, grade="B2"):
    return [{"title": f"US strikes Iran, {o} reports", "url": f"https://example.com/{o}", "publisher": o, "origin": o,
             "publishedAt": risk.iso(NOW - timedelta(hours=2)), "grade": grade} for o in origins]


def test_a_wide_step_needs_a_campaign_and_three_strong_sources():
    three, two = refs("Reuters", "AFP", "BBC"), refs("Reuters", "AFP")
    assert ss.large_move_ok(51, three, ss.ESCALATION_STEP)
    assert not ss.large_move_ok(51, two, ss.ESCALATION_STEP)
    assert not ss.large_move_ok(51, refs("Reuters", "AFP", "BBC", grade="C3"), ss.ESCALATION_STEP)
    assert not ss.large_move_ok(51, three), "no campaign, no wide step"
    assert not ss.large_move_ok(61, three, ss.ESCALATION_STEP)
    assert ss.large_move_ok(15, two[:1])


@pytest.mark.parametrize("active, accepted", [(campaign(), True), (None, False), (campaign(set="red"), False)])
def test_publication_checks_the_step_against_the_campaign(active, accepted):
    made = NOW - timedelta(hours=1)
    review = scenario_review(made=made, proposed=dict(base=14, esc=77, settle=9))
    entry = review["sets"]["iran"]
    three = refs("Reuters", "AFP", "BBC")
    entry["cases"] = {cid: dict(refs=three) for cid in ("base", "esc", "settle")}
    entry["state"] = entry["signposts"] = None
    try:
        out = risk.scenarios([["iran", scenario_set()]], review, NOW, campaign=active)
    except risk.DraftError:
        out = None
    assert (out is not None and out[0][1]["cases"][1]["prob"] == 77) is accepted


def test_the_extra_scenario_run_is_due_only_for_a_campaign(tmp_path):
    (tmp_path / "desk.json").write_text(json.dumps({"cols": {"scenarios": [["iran", {"assessedAt": "2027-01-01T06:00:00Z", "cases": [{}]}]]}}))
    assert not ss.escalation_due(tmp_path, NOW)
    (tmp_path / "escalation.json").write_text(json.dumps(campaign()))
    assert ss.escalation_due(tmp_path, NOW)
    ss.note_try(tmp_path, NOW)
    assert not ss.escalation_due(tmp_path, NOW + timedelta(minutes=30))
    assert ss.escalation_due(tmp_path, NOW + timedelta(minutes=61))
    (tmp_path / ss.OUTPUT).write_text(json.dumps({"method": ss.METHOD, "generatedAt": risk.iso(NOW)}))
    (tmp_path / "desk.json").write_text(json.dumps({"cols": {"scenarios": [["iran", {"assessedAt": risk.iso(NOW), "cases": [{}]}]]}}))
    assert not ss.escalation_due(tmp_path, NOW + timedelta(hours=2))
    (tmp_path / "escalation.json").write_text(json.dumps(campaign(checkedAt=risk.iso(NOW + timedelta(hours=6)),
                                                                  lastMet=risk.iso(NOW + timedelta(hours=5)))))
    assert ss.escalation_due(tmp_path, NOW + timedelta(hours=6)), "every six hours while it lasts"


# --- brief, owner, publication, workflow

def test_the_brief_is_written_again_once():
    made = {"generatedAt": "2027-01-01T06:00:00Z", "brief": {"depth": "deep", "date": "2027-01-02"}}
    assert deep.due(made, NOW, False, since=campaign()["since"])
    assert not deep.due(made, NOW, False)
    assert not deep.due(dict(made, generatedAt=risk.iso(NOW - timedelta(hours=3))), NOW, False, since=campaign()["since"])


def test_the_owner_is_told_once():
    told, line = alerts.campaign_alert({}, campaign())
    assert told == campaign()["since"] and "23 newsrooms" in line
    assert alerts.campaign_alert({"escalation": told}, campaign()) == (told, "")
    assert alerts.campaign_alert({"escalation": told}, {"active": False}) == (told, "")


def test_a_scenario_review_conflict_keeps_the_published_copy(repos):  # noqa: F811
    origin, job, other = repos
    commit(other, scenario_shadow="theirs\n")
    git(other, "push", "-q", "origin", "main")
    commit(job, scenario_shadow="ours\n", feed="new\n")
    assert publish(job) == 0
    assert (published(origin, "feed"), published(origin, "scenario-shadow")) == ("new", "theirs")


def test_the_headline_run_checks_and_commits_it():
    text = (ROOT / ".github/workflows/refresh-headlines.yml").read_text()
    for part in ("scripts/escalation.py", "scenario_shadow.py --escalation", "data/escalation.json", "data/scenario-shadow.json"):
        assert part in text
