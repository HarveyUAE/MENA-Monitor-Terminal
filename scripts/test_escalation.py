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
from test_refresh_risk import NOW as ODDS_NOW, scenario_review, scenario_set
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
    "US strikes Iranian navy vessel in Hormuz",
    "Israel strikes Iranian embassy in Damascus",
    "US strikes Iranian proxies in Iraq",
    "US hits Iranian oil network",
    "Netanyahu attacks Iran in UN speech",
    "US renews economic campaign against Iran",
    "US bombed Iran before truce talks, Araghchi tells UN",
    "US and Israel struck Iran hours before truce took hold",
    "US and Israel struck Iran until the truce",
    "Truce holds; US and Israel struck Iran for six days",
    "US, Israel struck Iran as truce was being finalised",
    "Ceasefire takes effect; US strikes hit Tehran overnight",
    "US and Iran agree truce; US strikes hit Tehran overnight",
    "Ceasefire begins after US strikes hit Tehran",
    "One year on: US and Israel strike Iran",
])
def test_talk_plans_and_other_targets_are_not_strikes(title):
    campaign = escalation.CAMPAIGNS[0]
    assert not escalation.happened(title, campaign, escalation._patterns(campaign))


def rows(count, hours=1.0, title="US and Israel launch strikes on Iran", grade="B2"):
    names = ["Reuters", "AFP", "Associated Press", "BBC", "Al Jazeera", "CNN", "Bloomberg", "The National", "Arab News", "France 24"]
    tails = ["officials confirm", "in early morning raid", "as tensions soar", "wounding four sailors", "sending crude higher",
             "Pentagon announces", "markets slide", "says defence ministry", "witnesses report smoke", "residents flee"]
    return [{"title": f"{title}, {tails[n]}", "url": f"https://example.org/{n}", "source": name, "grade": grade, "label": "global",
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
    assert "first reported 2 Jan." in line, "22:04 UTC on the 1st is the 2nd in the Gulf"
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


@pytest.mark.parametrize("title", [
    "US and Israel strike Iran after talks fail", "US and Israel strike Iran, shattering ceasefire",
    "US and Israel strike Iran as ceasefire talks continue in Muscat", "Israel strikes Tehran as Qatar pushes for ceasefire",
    "US bombs Iran, ending five-month ceasefire", "US strikes Iran; Trump rejects ceasefire",
    "US and Israel launch new wave of strikes on Iran after Tehran rejects talks",
    "US strikes Iran hours after missile attack on Riyadh embassy",
    "US and Israel strike Iran as truce collapses", "US strikes Iran hours after ceasefire took effect",
    "US strikes Iran despite ceasefire agreed in August", "Israel strikes Iran, breaking truce",
    "US and Israel strike Iran; Trump says attacks go on until Tehran surrenders",
    "US and Israel strike Iran, vow to continue until Hormuz reopens",
    "US strikes Iran until Khamenei surrenders, Trump says", "US strikes Iran as truce nears collapse",
    "US strikes Iran as ceasefire is declared dead", "US strikes Iran, ending ceasefire agreed in August",
    "US bombs Iran, tearing up truce agreed in August", "US strikes Iran in violation of ceasefire in force since August",
    "US strikes Iran; no ceasefire agreed, Trump says", "Israel strikes Iran as Gaza ceasefire holds",
    "US and Israel strike Iran as Lebanon truce takes effect", "Ceasefire over: US and Israel strike Iran",
])
def test_a_strike_that_breaks_a_truce_still_counts(title):
    campaign_row = escalation.CAMPAIGNS[0]
    assert escalation.happened(title, campaign_row, escalation._patterns(campaign_row))


def test_the_lead_story_is_named_by_its_lasting_id():
    told = rows(8)
    events = [{"key": "k1", "eventId": "e1", "items": [r["url"] for r in told]}]
    assert escalation.detect(told, events, None, NOW)["leadEventId"] == "e1"
    assert escalation.detect(told, [dict(events[0], eventId=None)], None, NOW)["leadEventId"] == "k1"


def test_one_limited_strike_is_not_a_campaign():
    assert not escalation.detect(rows(8, title="US strikes Iran radar site"), [], None, NOW)["active"]


def test_a_day_of_strikes_needs_two_newsrooms():
    first = escalation.detect(rows(8), [], None, NOW)
    next_day = NOW + timedelta(hours=24)
    one = [dict(rows(1)[0], url="https://example.org/d2", title="Israel strikes Iran", t=risk.iso(next_day))]
    assert escalation.detect(one, [], first, next_day)["days"] == 1
    two = one + [dict(rows(2)[1], url="https://example.org/d3", title="Israel bombs Iran overnight", t=risk.iso(next_day))]
    state = escalation.detect(two, [], first, next_day)
    assert (state["days"], state["usDays"]) == (2, 1)
    assert "do not by themselves prove consecutive US strikes" in ss.campaign_facts(campaign(days=2, usDays=1))


def test_times_ahead_of_the_clock_are_refused(tmp_path):
    for key in ("since", "lastMet", "checkedAt"):
        (tmp_path / "escalation.json").write_text(json.dumps(campaign(**{key: risk.iso(NOW + timedelta(minutes=6))})))
        assert escalation.read_active(tmp_path, NOW) is None, key


@pytest.mark.parametrize("title, summary", [
    ("Saudi Arabia intercepts ballistic missile over Jazan", "The Houthis, allied with Iran, claimed the attack."),
    ("Kuwait army says drones from Iraq hit border posts as Iran war widens", ""),
    ("Kuwait's foreign ministry responds to Iranian attack on Israel", ""),
    ("UAE foreign ministry counters Iranian claims of missile strikes", ""),
    ("UAE defence ministry says tanker hit by drone off Fujairah; Iran blamed", ""),
])
def test_other_fire_does_not_reach_a_gulf_state(title, summary):
    assert not escalation.states_under_fire(title, summary)


def test_fire_on_its_own_soil_still_counts():
    assert escalation.states_under_fire("UAE air defences respond to Iranian missile and drone attacks") == {"AE"}
    assert escalation.states_under_fire("Saudi Arabia intercepts Iranian missiles") == {"SA"}


def test_the_states_are_released_when_it_is_over(tmp_path):
    doc = {"cols": {"snapshot": [["latest", {"levelsMethod": levels.METHOD, "theatres": {"iran": {"level": 4}, "gulf": {"level": 2}},
                                             "states": {"SA": {"level": 2, "own": 2}}}]]}}
    risk.settle_escalation(doc, tmp_path, campaign(), NOW)
    snap = levels.snapshot_of(doc)
    assert snap["states"]["SA"]["underFire"] and snap["theatres"]["gulf"]["level"] == 3
    end = NOW + timedelta(days=3)
    risk.settle_escalation(doc, tmp_path, None, end)
    sa = snap["states"]["SA"]
    assert (sa["level"], sa["prev"], sa["changedAt"], "underFire" in sa) == (2, 3, risk.iso(end), False)
    assert "BH" not in snap["states"], "never rated by a review"
    assert snap["theatres"]["gulf"]["level"] == 2
    before = json.dumps(doc)
    risk.settle_escalation(doc, tmp_path, None, end + timedelta(hours=1))
    assert json.dumps(doc) == before


def wide_review(made, proposed, published=None):
    review = scenario_review(made=made, proposed=proposed, published=published)
    entry = review["sets"]["iran"]
    entry["cases"] = {cid: dict(refs=refs("Reuters", "AFP", "BBC"), note="Reuters reports US strikes on Iran.")
                      for cid in ("base", "esc", "settle")}
    entry["state"] = entry["signposts"] = None
    entry["campaign"] = campaign()["since"]
    return review


def test_the_wide_step_is_used_once_and_a_second_look_keeps_the_day():
    first = risk.scenarios([["iran", scenario_set()]], wide_review(NOW - timedelta(hours=1), dict(base=14, esc=77, settle=9)),
                           NOW, campaign=campaign())
    scen = first[0][1]
    assert scen["campaignReview"] == campaign()["since"]
    odds = dict(base=14, esc=77, settle=9)
    with pytest.raises(risk.DraftError):
        risk.scenarios(first, wide_review(NOW + timedelta(minutes=1), dict(base=46, esc=38, settle=16), odds),
                       NOW + timedelta(minutes=2), campaign=campaign())
    quiet = risk.scenarios(first, wide_review(NOW + timedelta(minutes=1), odds, odds), NOW + timedelta(minutes=2), campaign=campaign())
    assert quiet[0][1]["changes"][-1] == scen["changes"][-1]
    step = dict(base=20, esc=71, settle=9)
    moved = risk.scenarios(first, wide_review(NOW + timedelta(minutes=1), step, odds), NOW + timedelta(minutes=2), campaign=campaign())
    entry = moved[0][1]["changes"][-1]
    assert {m["id"]: (m["before"], m["after"]) for m in entry["moves"]} == {"base": (46, 20), "esc": (38, 71), "settle": (16, 9)}


def test_a_move_taken_back_the_same_day_is_said_plainly():
    first = risk.scenarios([["iran", scenario_set()]], scenario_review(), ODDS_NOW)
    back = scenario_review(made=ODDS_NOW + timedelta(minutes=1), published=dict(base=43, esc=41, settle=16),
                           proposed=dict(base=46, esc=38, settle=16))
    scen = risk.scenarios(first, back, ODDS_NOW + timedelta(minutes=2))[0][1]
    assert scen["changes"][-1]["text"].startswith("Back where the day began (46/38/16)") and scen["cases"][0]["trend"] == "flat"


def test_the_wide_step_rests_on_reports_of_the_campaign():
    for title, note in (("UAE reopens airspace", "Flights resumed after a partial closure."),
                        ("Brent climbs as market opens", "Oil rose sharply in Asian trading."),
                        ("Syria suspends Damascus flights", "Airport closed for 24 hours for safety.")):
        other = [dict(r, title=title, note=note) for r in refs("Reuters", "AFP", "BBC")]
        assert not ss.large_move_ok(40, other, ss.ESCALATION_STEP), title


@pytest.mark.parametrize("title", [
    "US/Israel Strikes in Iran Continue", "Children among the dead as US-Israeli strikes hit Iranian homes",
    "GCC condemns Iranian attacks", "One killed, 12 injured by debris from air defence interception in Dubai",
])
def test_reports_about_the_fighting_count_towards_a_wide_step(title):
    assert all(ss.about_fighting(r) for r in [{"title": title}, {"title": "Latest", "note": title}])


def test_one_page_is_offered_once():
    row = {"id": 1, "url": "https://example.com/a", "publishedAt": "2027-01-02T00:00:00Z", "publisher": "Reuters", "label": "", "grade": "B2"}
    assert len(ss.evidence_for("iran", {"iran": [row, dict(row, id=2)]})) == 1

@pytest.mark.parametrize("new", ["Khamenei survives US-Israeli strike on Tehran", "US and Israel halt strikes on Iran"])
def test_a_live_page_that_turns_round_is_not_the_same_news(new):
    old = "Khamenei killed in US-Israeli strike on Tehran" if "Khamenei" in new else "US and Israel launch strikes on Iran"
    page = "https://example.com/news/liveblog/x"
    assert not risk.same_news({"title": old, "url": page}, {"title": new, "url": page})


def test_a_toll_may_rise_but_not_fall_under_one_address():
    page = "https://example.com/news/liveblog/x"
    read = lambda title: {"title": title, "url": page}
    assert risk.same_news(read("Iranian missile kills 2 in Dubai"), read("Iranian missile kills 5 in Dubai"))
    assert not risk.same_news(read("Iranian missile kills 12 in Dubai"), read("Iranian missile kills one in Dubai"))


def test_after_three_unpublished_tries_the_retry_slows(tmp_path):
    (tmp_path / "desk.json").write_text(json.dumps({"cols": {"scenarios": [["iran", {"assessedAt": "2027-01-01T06:00:00Z", "cases": [{}]}]]}}))
    at = NOW
    for n in range(3):
        (tmp_path / "escalation.json").write_text(json.dumps(campaign(checkedAt=risk.iso(at), lastMet=risk.iso(at))))
        assert ss.escalation_due(tmp_path, at), n
        ss.note_try(tmp_path, at)
        at += timedelta(minutes=61)
    (tmp_path / "escalation.json").write_text(json.dumps(campaign(checkedAt=risk.iso(at), lastMet=risk.iso(at))))
    assert not ss.escalation_due(tmp_path, at)
    later = at + timedelta(hours=6)
    (tmp_path / "escalation.json").write_text(json.dumps(campaign(checkedAt=risk.iso(later), lastMet=risk.iso(later))))
    assert ss.escalation_due(tmp_path, later)


def test_a_call_count_conflict_keeps_the_published_copy(repos):  # noqa: F811
    origin, job, other = repos
    for repo, text in ((other, "theirs\n"), (job, "ours\n")):
        (repo / "data" / "ai-usage").mkdir(exist_ok=True)
        (repo / "data" / "ai-usage" / "facts.json").write_text(text)
    commit(other)
    git(other, "push", "-q", "origin", "main")
    commit(job, feed="new\n")
    assert publish(job) == 0
    assert (published(origin, "feed"), published(origin, "ai-usage/facts")) == ("new", "theirs")
