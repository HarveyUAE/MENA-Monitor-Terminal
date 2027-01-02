import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import refresh_risk as risk
from sync_desk import apply_holds, merge_desk

NOW = datetime(2026, 12, 20, 15, tzinfo=timezone.utc)
OLD = "2026-11-27"
ROW = dict(title="Reports of attacks in Iran", url="https://example.com/report", id=1, grade="A1", label="",
           publishedAt=risk.iso(NOW), publisher="Reuters", origin="Reuters", note="Air strikes reported")


ROW_BEFORE = dict(ROW, id=2, url="https://example.com/before", publishedAt=risk.iso(NOW - timedelta(days=1)))


def fixture(tmp_path, monkeypatch, method=risk.levels.METHOD):
    snap = dict(updated=OLD, levelsMethod=method, states={}, theatres={k: dict(level=3) for k in risk.levels.THEATRE_IDS})
    cards = [dict(id=k, name=k, why={}, **dict.fromkeys(risk.DIMS, 4)) for k in sorted(risk.COUNTRIES)]
    score = dict(asOf=OLD, countries=cards, anchors={}, weights=dict.fromkeys(risk.DIMS, 1/6))
    doc = dict(cols=dict(snapshot=[["latest", snap]], scorecards=[["latest", score]]))
    for name, obj in [('desk', doc), ('feed', dict(lastSuccessfulCheck=risk.iso(NOW))),
                      ('wire-archive', {}), ('situation', {})]:
        (tmp_path / (name+'.json')).write_text(json.dumps(obj))
    monkeypatch.setattr(risk.levels, 'gather_evidence', lambda *args: dict.fromkeys(snap["theatres"], [ROW, ROW_BEFORE]))
    monkeypatch.setattr(risk, 'country_reports', lambda *args, assessed_at=None: dict.fromkeys(risk.COUNTRIES, [ROW]))
    reply = dict(theatres=dict.fromkeys(snap["theatres"], dict(level=4, criterion="Attack", refs=[1, 2])),
                 countries=dict.fromkeys(risk.COUNTRIES, dict(note="Hold", refs=[1], changes={})))
    return reply


def test_a_new_scale_starts_clean_and_merged_theatres_do_not_block_it(tmp_path, monkeypatch):
    reply = fixture(tmp_path, monkeypatch, method=None)
    path = tmp_path / "desk.json"
    doc = json.loads(path.read_text())
    snap = risk.levels.snapshot_of(doc)
    snap["levelsAssessedAt"] = risk.iso(NOW - timedelta(minutes=20))   # recent, but on the old scale
    held = dict(level=5, lastMet={"5": risk.iso(NOW)}, prev=4, changedAt=risk.iso(NOW - timedelta(days=1)))
    snap["theatres"]["iran"] = dict(held)
    snap["theatres"]["syria"] = dict(held)                             # stored before the theatre was merged
    path.write_text(json.dumps(doc))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(reply), "test"
    risk.refresh(tmp_path, model, NOW, set())
    snap = risk.levels.snapshot_of(json.loads(path.read_text()))
    assert "syria" not in snap["theatres"]
    iran = snap["theatres"]["iran"]
    assert (iran["level"], iran["trend"], "prev" in iran) == (4, "flat", False)
    assert (snap["levelsMethod"], snap["levelsMethodAt"]) == (risk.levels.METHOD, risk.iso(NOW))
    assert not (tmp_path / "level-history.json").exists() or json.loads((tmp_path / "level-history.json").read_text())["changes"] == []


def test_clocks_and_retry(tmp_path, monkeypatch):
    reply = fixture(tmp_path, monkeypatch)
    del reply["countries"]["AE"]
    model = Mock(limited="")
    model.complete.return_value = json.dumps(reply), "test"
    with pytest.raises(risk.DraftError, match="countries"):
        risk.refresh(tmp_path, model, NOW, set())
    read = lambda: json.loads((tmp_path / 'desk.json').read_text())
    snap = risk.levels.snapshot_of(read())
    assert snap['updated'] == OLD
    assert snap['levelsAssessedAt'] == snap['theatres']['iran']['changedAt'] == risk.iso(NOW)
    assert read()['cols']['scorecards'][0][1]['asOf'] == OLD
    reply["countries"]["AE"] = dict(note="Hold", refs=[], changes={})
    model.complete.return_value = json.dumps(reply), "test"
    model.reset_mock()
    risk.refresh(tmp_path, model, NOW + timedelta(minutes=15), set())   # a rejected review waits an hour
    assert model.complete.call_count == 0
    later = NOW + timedelta(minutes=61)
    (tmp_path / "feed.json").write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(later))))
    risk.refresh(tmp_path, model, later, set())
    scores = read()['cols']['scorecards'][0][1]
    assert scores['asOf'] == risk.iso(later)
    assert scores['countries'][0]['basisDates']['energy'] == OLD
    assert scores['countries'][0]['confidence'] == "low"
    assert model.complete.call_count == 4
    risk.refresh(tmp_path, model, later + timedelta(minutes=30), set())
    assert model.complete.call_count == 4
    with pytest.raises(risk.DraftError, match="stale"):
        risk.refresh(tmp_path, model, NOW + timedelta(days=7), set())
    incoming = dict(asOf="2026-12-20", cols=dict(snapshot=[["latest", dict(updated="2026-12-19")]]))
    merged = merge_desk(read(), incoming)
    assert risk.levels.snapshot_of(merged)['levelsAssessedAt'] == risk.iso(NOW)
    assert risk.levels.snapshot_of(merged)['updated'] == "2026-12-19"


def test_moves_require_valid_citations_and_bounded_steps():
    card = dict(energy=4, why={})
    for value, ref, why in [(6, 1, "Supply"), (5, 9, "Supply"), (5, 1, "Lost 700 ships"), (5, 1, "Supply")]:
        risk.update_country(card, dict(note="Review", refs=[], changes=dict(
            energy=dict(value=value, ref=ref, why=why))), [ROW], OLD)
        assert card['energy'] == (5 if (value, ref, why) == (5, 1, "Supply") else 4)
    assert card['basisDates']['energy'] == '2026-12-20'
    doc = dict(cols=dict(scorecards=[["latest", dict(countries=[card])]]))
    assert apply_holds(doc, {ROW["url"]}) == 2
    assert ROW["url"] not in json.dumps(card)


def test_held_dimensions_get_this_reviews_reason():
    card = dict(energy=4, political=3, fx=2, why=dict(energy="Old", political="Old", fx="Old"),
                src=dict(fx="https://old.example"))
    risk.update_country(card, dict(note="Review", refs=[1], changes={}, holds=dict(
        political=dict(why="Leadership stable.", ref="1"), fx=dict(why="Peg holds."),
        energy=dict(why="Lost 700 ships."))), [ROW], OLD, "2026-12-23")
    assert card["why"]["political"] == "Leadership stable." and card["src"]["political"] == ROW["url"]
    assert card["basisDates"]["political"] == "2026-12-20"
    assert card["why"]["fx"] == "Peg holds." and "fx" not in card["src"] and card["basisDates"]["fx"] == "2026-12-23"
    assert card["why"]["energy"] == "Old"                              # ungrounded number: prior reason kept
    assert card["restatedDimensions"] == ["political", "fx"]


def test_empty_evidence_does_not_reset_clock(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    model = Mock(limited="")
    model.complete.return_value = json.dumps(dict(theatres=dict.fromkeys(
        risk.levels.THEATRE_IDS, dict(level=5, refs=[99], criterion="Claim")))), "test"
    path = tmp_path / 'desk.json'
    old = json.loads(path.read_text())
    with pytest.raises(risk.DraftError, match="regional, countries"):
        risk.refresh(tmp_path, model, NOW, set())
    new = json.loads(path.read_text())
    assert new.pop("failedReviews") == dict.fromkeys(("regional", "countries"), risk.iso(NOW))
    assert new == risk.retire(old)


def scenario_set(**extra):
    return scenario_base() | extra


def scenario_base():
    return dict(asOf="19 Dec 2026", method="Desk assessment by Claude from the cited sources; probabilities are "
                "judgments. Cases are conditional on the Iran set's current base case.",
                review=dict(by="Desk (Claude)"), currentState="Old state.",
                history=[dict(d="2026-12-19", p=dict(base=46, esc=38, settle=16))],
                changes=[dict(d="2026-12-19", text="No change.")],
                cases=[dict(id="base", name="Armed stalemate", prob=46, signposts=[dict(text="Talks", status="watch")]),
                       dict(id="esc", name="Escalation", prob=38), dict(id="settle", name="Settlement", prob=16)])


def scenario_review(made=NOW - timedelta(hours=1), published=None, proposed=None, **extra):
    ref = dict(title="Report", url="https://example.com/r", publisher="Reuters", publishedAt=risk.iso(made), grade="B2")
    return dict(method=1, generatedAt=risk.iso(made), model="google/gemini-flash-latest", sets=dict(iran=dict(
        published=published or dict(base=46, esc=38, settle=16), proposed=proposed or dict(base=43, esc=41, settle=16),
        cases=dict(base=dict(refs=[ref]), esc=dict(note="Reuters reports strikes spread.", refs=[ref])),
        signposts=[dict(case="base", n=1, text="Talks", published="watch", proposed="seen", direction="supports", refs=[ref])],
        state=dict(text="Strikes spread to Basra.", refs=[ref]), **extra)))


def test_scenario_review_publishes_gemini_odds():
    rows = [["iran", scenario_set()]]
    out = risk.scenarios(rows, scenario_review(), NOW)
    scen = out[0][1]
    assert [c["prob"] for c in scen["cases"]] == [43, 41, 16]
    assert [c["trend"] for c in scen["cases"]] == ["down", "up", "flat"]
    assert scen["cases"][0]["signposts"][0]["status"] == "seen"
    assert scen["changes"][-1]["text"].startswith("Armed stalemate 46\u219243; Escalation 38\u219241; Settlement unchanged at 16.")
    assert "Reuters reports strikes spread." in scen["changes"][-1]["text"]
    assert scen["history"][-1] == dict(d="2026-12-20", p=dict(base=43, esc=41, settle=16))
    assert scen["currentState"] == "Strikes spread to Basra."
    assert "Claude" not in scen["method"] and "conditional on the Iran set" in scen["method"]
    assert scen["review"]["by"].startswith("google/") and scen["asOf"] == "20 Dec 2026"
    assert rows[0][1]["cases"][0]["prob"] == 46                      # pure: input untouched
    again = risk.scenarios(out, scenario_review(made=NOW + timedelta(minutes=1), published=dict(base=43, esc=41, settle=16),
                                               proposed=dict(base=43, esc=41, settle=16)), NOW + timedelta(minutes=2))
    assert len(again[0][1]["history"]) == 2 and again[0][1]["changes"][-1] == scen["changes"][-1], "a quiet second look keeps the day's move"


def test_scenario_review_needs_a_fresh_matching_result():
    rows = [["iran", scenario_set()]]
    with pytest.raises(risk.DraftError):
        risk.scenarios(rows, scenario_review(made=NOW - timedelta(hours=9)), NOW)
    with pytest.raises(risk.DraftError):                              # made against other published odds
        risk.scenarios(rows, scenario_review(published=dict(base=50, esc=34, settle=16)), NOW)
    with pytest.raises(risk.DraftError):                              # rules failed in the review
        risk.scenarios(rows, scenario_review(proposed=None) | dict(sets=dict(iran=dict(proposed=None))), NOW)


def review_from_fixture(**kwargs):
    review = scenario_review(**kwargs)
    result = review["sets"]["iran"]
    for claim in [result["cases"]["base"], result["cases"]["esc"], result["state"], result["signposts"][0]]:
        claim["refs"] = [ROW_BEFORE]
    return review


def test_refresh_publishes_scenarios_daily(tmp_path, monkeypatch):
    reply = fixture(tmp_path, monkeypatch)
    doc = json.loads((tmp_path / 'desk.json').read_text())
    doc["cols"]["scenarios"] = [["iran", scenario_set()]]
    (tmp_path / 'desk.json').write_text(json.dumps(doc))
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps(review_from_fixture()))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(reply), "test"
    risk.refresh(tmp_path, model, NOW, set())
    read = lambda: json.loads((tmp_path / 'desk.json').read_text())['cols']['scenarios'][0][1]
    assert read()["cases"][0]["prob"] == 43 and read()["assessedAt"] == risk.iso(NOW)
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps(review_from_fixture(
        made=NOW + timedelta(hours=5), published=dict(base=43, esc=41, settle=16), proposed=dict(base=40, esc=44, settle=16))))
    fresh = lambda at: (tmp_path / 'feed.json').write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(at))))
    fresh(NOW + timedelta(hours=6))
    risk.refresh(tmp_path, model, NOW + timedelta(hours=6), set())
    assert read()["cases"][0]["prob"] == 43                           # once a day
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps({}))
    fresh(NOW + timedelta(days=1))
    risk.refresh(tmp_path, model, NOW + timedelta(days=1), set())    # no usable review is not a failure
    assert read()["cases"][0]["prob"] == 43


def profile(**extra):
    base = dict(id="AE", name="UAE", asOf="27 Nov 2026", summary="Old desk text.", politics="Old politics.",
                exposure=dict(hormuz="medium — old", redsea="low — old", oilPrice="mixed — old"),
                watch=["Old item"], keyActors=[dict(name="MBZ", role="President", stance="Old stance")],
                whatMoves=[dict(driver="Fujairah", channel="oil", sensitivity="high", why="Old why")],
                economy=dict(notes="Old note", gdp2026="n/a"), sources=[dict(t="Old", url="https://old.example")])
    return {**base, **extra}


PROFILE_ROWS = [dict(ROW, title="Tanker hit off Fujairah", note="Four tankers were hit near Fujairah on 22 Dec.")]


def reply(**extra):
    return reply_base() | extra


def reply_base():
    return dict(summary="Tanker attacks near Fujairah put UAE export routes at risk.", politics="Leadership is stable.",
                exposureRefs={"hormuz": [1]},
                exposure=dict(hormuz="high — four tankers were hit nearby", redsea="moderate — wrong word",
                              oilPrice="mixed — revenue up, volumes at risk"),
                watch=["Fujairah loadings", "Escort capacity", "Insurance premiums"],
                actors={"0": "Backs Gulf maritime coalition."}, moves={"0": "Fujairah is the bypass for Hormuz.", "5": "x"},
                economyNote="", refs=[1])


def test_profile_update_rules():
    prof = profile()
    assert risk.update_profile(prof, reply(), PROFILE_ROWS, NOW, "google/gemini-flash-latest")
    assert prof["summary"].startswith("Tanker attacks") and prof["politics"] == "Leadership is stable."
    assert prof["exposure"]["hormuz"].startswith("high") and "redsea" not in prof["exposure"]
    assert prof["watch"][0] == "Fujairah loadings" and prof["keyActors"][0]["stance"].startswith("Backs")
    assert prof["whatMoves"][0]["why"].startswith("Fujairah is") and "notes" not in prof["economy"]
    assert prof["sources"] == [dict(t="Reuters: Tanker hit off Fujairah", url=ROW["url"])]
    assert prof["asOf"] == "20 Dec 2026" and prof["review"]["status"] == "Automated, no human review"
    made_up = profile()
    assert not risk.update_profile(made_up, reply(summary="At least 9 tankers were hit."), PROFILE_ROWS, NOW, "m")
    assert made_up["summary"] == "Old desk text."                     # numbers must come from the reports
    uncited = profile()
    assert not risk.update_profile(uncited, reply(refs=[]), PROFILE_ROWS, NOW, "m")
    one = profile()
    assert risk.update_profile(one, reply(politics="Eleven ministers resigned in 9 days."), PROFILE_ROWS, NOW, "m")
    assert "politics" not in one                                      # a field that fails is cleared, not left stale


def test_refresh_reviews_profiles_weekly(tmp_path, monkeypatch):
    regional_reply = fixture(tmp_path, monkeypatch)
    doc = json.loads((tmp_path / 'desk.json').read_text())
    doc["cols"]["profiles"] = [[k, profile(id=k)] for k in ("AE", "SA")]
    doc["cols"]["snapshot"][0][1]["levelsAssessedAt"] = risk.iso(NOW)        # regional not due
    doc["cols"]["scorecards"][0][1]["asOf"] = risk.iso(NOW)                  # countries not due
    doc["reviewMethods"] = dict.fromkeys(("regional", "countries"), risk.ANALYSIS_METHOD)
    (tmp_path / 'desk.json').write_text(json.dumps(doc))
    monkeypatch.setattr(risk, 'country_reports', lambda *args, assessed_at=None: dict(AE=PROFILE_ROWS, SA=PROFILE_ROWS))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(dict(profiles=dict(AE=reply(), SA=reply()))), "gemini"
    risk.refresh(tmp_path, model, NOW, set())
    rows = dict(json.loads((tmp_path / 'desk.json').read_text())['cols']['profiles'])
    assert rows["AE"]["review"]["by"] == "gemini" and rows["SA"]["summary"].startswith("Tanker")
    assert model.complete.call_count == 1
    (tmp_path / 'feed.json').write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(NOW + timedelta(days=2)))))
    with pytest.raises(risk.DraftError, match="regional"):             # the stub answers with profiles, not levels
        risk.refresh(tmp_path, model, NOW + timedelta(days=2), set())
    assert model.complete.call_count == 2                             # regional came due; profiles wait a week


def test_countries_follow_the_strait_between_reviews_without_a_model(tmp_path):
    doc = {"cols": {"snapshot": [["latest", {"theatres": {"gulf": {"level": 2}}, "chokepoints": {"hormuz": {"ladder": "Restricted"}},
                                            "states": {"AE": {"level": 1, "line": "x", "reasons": [], "assessedAt": risk.iso(NOW)}, "YE": {"level": 5, "line": "y"}}}]]}}
    snap = risk.levels.snapshot_of(doc)
    risk.settle_strait(doc, tmp_path, NOW)
    ae = snap["states"]["AE"]
    assert (ae["level"], ae["own"], ae.get("prev")) == (3, 1, None) and "is restricted" in ae["line"]   # a new rule is not a rise
    assert snap["theatres"]["gulf"]["level"] == 3 and snap["theatres"]["gulf"]["drivers"] == ["AE"]
    for ladder, level, words in (("Closed", 4, "is closed"), ("Conditional", 2, "open with conditions"), ("Open", 1, "No material incident")):
        snap["chokepoints"]["hormuz"]["ladder"] = ladder
        before = ae["level"]
        risk.settle_strait(doc, tmp_path, NOW)
        assert (ae["level"], ae["prev"]) == (level, before) and words in ae["line"]
        gulf = snap["theatres"]["gulf"]
        assert gulf["level"] == max(level, 2)   # its own last review said 2
        assert ladder == "Closed" or "closed" not in gulf["line"]
    assert "Hormuz" not in ae["line"] and snap["states"]["YE"]["level"] == 5
    (tmp_path / "desk.json").unlink()
    risk.settle_strait(doc, tmp_path, NOW)
    assert not (tmp_path / "desk.json").exists()   # nothing new, nothing written


def test_a_closure_that_spans_a_review_still_lets_the_gulf_states_come_down(tmp_path):
    states = {k: {"level": 4, "own": 2 if k in ("SA", "KW") else 1, "line": "is closed", "refs": [], "lastMet": {}, "assessedAt": risk.iso(NOW),
                  "reasons": ["chokepoint floor 4"]} for k in risk.levels.MEMBERS["gulf"]}
    theatres = {"gulf": {"level": 2, "line": "own", "reasons": [], "lastMet": {}}}
    risk.levels.roll_up(theatres, states, {}, NOW)
    assert (theatres["gulf"]["level"], theatres["gulf"]["own"]) == (4, 2)
    doc = {"cols": {"snapshot": [["latest", {"theatres": theatres, "states": states, "chokepoints": {"hormuz": {"ladder": "Open"}}}]]}}
    risk.settle_strait(doc, tmp_path, NOW)
    assert theatres["gulf"]["level"] == 2 and "closed" not in theatres["gulf"]["line"]


def test_profiles_reviewed_before_the_replies_stop_are_kept(monkeypatch):
    monkeypatch.setattr(risk, "PROFILE_BATCH", 1)
    rows = [[k, profile(id=k)] for k in ("AE", "SA", "QA")]
    reports = dict.fromkeys(("AE", "SA", "QA"), PROFILE_ROWS)
    model = Mock(limited="")
    model.complete.side_effect = [(json.dumps(dict(profiles=dict(AE=reply()))), "gemini"), ("not json", "gemini"), risk.NoReply("slow")]
    out = dict(risk.profiles(rows, reports, model, NOW))
    assert out["AE"]["assessedAt"] == risk.iso(NOW)
    assert "assessedAt" not in out["SA"] and "assessedAt" not in out["QA"]
    # The unusable reply waits a few hours; the profile nobody answered for is asked again on the next run.
    assert [k for k, p in out.items() if risk.profile_due(p, NOW + timedelta(minutes=15))] == ["QA"]
    assert [k for k, p in out.items() if risk.profile_due(p, NOW + timedelta(hours=7))] == ["SA", "QA"]
    model.complete.side_effect = risk.NoReply("slow")
    with pytest.raises(risk.NoReply) as stopped:
        risk.profiles(rows, reports, model, NOW)
    # The batch nobody answered for waits, so the next run starts with the other countries.
    assert [k for k, p in stopped.value.kept if risk.profile_due(p, NOW + timedelta(hours=1))] == ["SA", "QA"]
    # A profile with no reports is not asked about, and does not keep the review due on every run.
    model.complete.reset_mock()
    assert not risk.profile_due(dict(risk.profiles(rows, {}, model, NOW))["AE"], NOW + timedelta(minutes=15))
    assert model.complete.call_count == 0


def test_a_review_without_a_reply_waits_an_hour(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    model = Mock(limited="", no_account=lambda: False)
    model.complete.side_effect = risk.NoReply("TimeoutError: slow")

    def run(minutes):
        moment = NOW + timedelta(minutes=minutes)
        (tmp_path / "feed.json").write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(moment))))
        risk.refresh(tmp_path, model, moment, set())

    with pytest.raises(risk.DraftError, match="regional, countries"):
        run(0)
    assert model.complete.call_count == 2
    run(15)                                    # both wait, so the headline run is not held up again
    assert model.complete.call_count == 2
    with pytest.raises(risk.DraftError, match="regional, countries"):
        run(61)
    assert model.complete.call_count == 4


def test_an_outage_holds_up_one_headline_run_an_hour(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    model = Mock(answered=0, limited="", no_account=lambda: False)
    model.complete.side_effect = risk.NoReply("TimeoutError: slow")
    with pytest.raises(risk.DraftError, match="regional$"):
        risk.refresh(tmp_path, model, NOW, set())
    assert model.complete.call_count == 1
    risk.refresh(tmp_path, model, NOW + timedelta(minutes=15), set())
    assert model.complete.call_count == 1


def test_the_daily_limit_is_a_pause_and_not_a_failed_run(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    model = Mock(answered=0, limited="daily AI limit reached")
    model.complete.side_effect = risk.NoReply("daily AI limit reached")
    risk.refresh(tmp_path, model, NOW, set())
    assert model.complete.call_count == 1


def test_only_a_refused_account_is_quiet_and_a_crash_beside_it_is_not(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    model = Mock(answered=0, limited="", no_account=lambda: True)
    model.complete.side_effect = risk.NoReply("Gemini: HTTP 402")
    risk.refresh(tmp_path, model, NOW, set())
    for crash in (KeyError("x"), risk.DraftError("bad reply")):
        fixture(tmp_path, monkeypatch)
        model.complete.side_effect = crash
        with pytest.raises(risk.DraftError, match="Review failed"):
            risk.refresh(tmp_path, model, NOW, set())


def test_country_scores_go_on_from_the_batches_already_reviewed(tmp_path, monkeypatch):
    good = json.dumps(fixture(tmp_path, monkeypatch)), "test"
    model, slow = Mock(limited=""), risk.NoReply("TimeoutError: slow")

    def run(minutes, *answers, holds=()):
        moment = NOW + timedelta(minutes=minutes)
        (tmp_path / "feed.json").write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(moment))))
        model.reset_mock()
        model.complete.side_effect = answers
        try:
            risk.refresh(tmp_path, model, moment, set(holds))
        except risk.DraftError:
            pass
        return json.loads((tmp_path / "desk.json").read_text())

    doc = run(0, good, good, good, good, good, good, good, slow)     # two level calls, the second reading of the rises, that of their lines and one for bare headlines, two country batches
    assert len(doc["reviewDrafts"]["countries"]["cards"]) == 10
    assert doc["cols"]["scorecards"][0][1]["asOf"] == OLD      # nothing is published until all 20 are reviewed
    assert "reviewDrafts" in merge_desk(doc, dict(cols={}))
    doc = run(61, good, good)
    assert model.complete.call_count == 2
    score = doc["cols"]["scorecards"][0][1]
    assert score["asOf"] == risk.iso(NOW + timedelta(minutes=61)) and len(score["countries"]) == 20
    assert len(score["history"][-1]["o"]) == 20 and "reviewDrafts" not in doc


def test_holds_reach_profiles_and_scenario_sources():
    held = "https://held.example/a"
    prof = profile(sources=[dict(t="Held", url=held), dict(t="Kept", url="https://ok.example")])
    scen = scenario_set(changes=[dict(d="2026-12-20", text="x", src=[held, "https://ok.example"])],
                        stateRefs=[dict(url=held)])
    doc = dict(cols=dict(profiles=[["AE", prof]], scenarios=[["iran", scen]]))
    assert apply_holds(doc, {held}) == 3
    assert held not in json.dumps(doc) and prof["review"]["status"].startswith("Evidence withdrawn")


def theatre(**extra):
    return {**dict(asOf="27 Nov 2026", deskView="Old view.", actors=[dict(name="Baghdad", aims="Old", redlines="Old", leverage="Old")],
                   disagree=[dict(who="Old", view="Old", url="https://old.example")]), **extra}


CTX_ROWS = [dict(ROW, id=1, title="Tanker hit off Basra", note="Two tankers were hit off Basra.", publisher="Reuters"),
            dict(ROW, id=2, url="https://example.com/2", title="Iraq vows to stop attacks", note="Baghdad pledged action.",
                 publisher="Al-Monitor")]


def ctx_reply(**extra):
    return {**dict(view="Iraq's exports face direct threat after two tankers were hit (moderate confidence).",
                   actors={"0": dict(aims="Keep exports moving.", redlines="Strikes on Basra terminals.", leverage="Oil revenue.")},
                   views=[dict(ref=1, view="Attacks are spreading south.", stance="hawkish", supports="esc", confidence="moderate"),
                          dict(ref=2, view="Baghdad can contain militias.", stance="dovish", supports="base", confidence="low"),
                          dict(ref=9, view="Unknown report.", stance="neutral", supports="base", confidence="low")],
                   refs=[1, 2]), **extra}


def test_context_update_rules():
    th = theatre()
    assert risk.update_context(th, ctx_reply(), CTX_ROWS, NOW)
    assert th["deskView"].startswith("Iraq's exports") and th["actors"][0]["aims"] == "Keep exports moving."
    assert [v["who"] for v in th["disagree"]] == ["Reuters", "Al-Monitor"] and th["asOf"] == "20 Dec 2026"
    assert "question" not in th                                       # reports on different events share no question
    asked = theatre(question="Old question?")
    assert risk.update_context(asked, ctx_reply(question="Can Baghdad stop attacks on tankers?"), CTX_ROWS, NOW)
    assert asked["question"] == "Can Baghdad stop attacks on tankers?"
    assert risk.update_context(asked, ctx_reply(question="No shared question"), CTX_ROWS, NOW) and "question" not in asked
    one = theatre()
    assert risk.update_context(one, ctx_reply(views=[dict(ref=1, view="Attacks spread.", stance="hawkish", supports="esc",
                                                          confidence="moderate")]), CTX_ROWS, NOW)
    assert one["disagree"][0]["who"] == "Old"                          # one reading is not a disagreement
    made_up = theatre()
    assert not risk.update_context(made_up, ctx_reply(view="At least 5 tankers were hit."), CTX_ROWS, NOW)
    assert made_up["deskView"] == "Old view."


def test_each_theatre_has_its_own_context_clock():
    day = lambda n: risk.iso(NOW - timedelta(days=n))
    fresh, stale = theatre(assessedAt=day(0)), theatre(assessedAt=day(2))
    assert risk.context_due(dict(a=fresh, b=dict(fresh)), NOW) == []
    assert risk.context_due(dict(a=fresh, b=stale), NOW) == ["b"]                       # the last round left it out
    assert risk.context_due(dict(a=fresh, b=dict(stale, triedAt=risk.iso(NOW - timedelta(hours=2)))), NOW) == []
    assert risk.context_due(dict(a=theatre(assessedAt=day(8)), b=theatre(assessedAt=day(8))), NOW) == ["a", "b"]
    assert risk.context_due(dict(a=theatre()), NOW) == ["a"] and risk.context_due({}, NOW) == []


def test_a_context_round_for_one_theatre_leaves_the_others_and_notes_a_failed_try():
    doc = dict(asOf="2026-12-18", theatres=dict(iraq=theatre(triedAt="2026-12-01T00:00:00Z"), gulf=theatre(), libya=theatre(), nile=theatre()))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(dict(theatres=dict(iraq=ctx_reply()))), "gemini"
    out = risk.context(doc, dict(iraq=CTX_ROWS, gulf=CTX_ROWS), model, NOW, due=["iraq", "nile"])
    assert "gulf" not in model.complete.call_args.args[0].split("Theatres and evidence:")[1]
    assert out["theatres"]["iraq"]["assessedAt"] == risk.iso(NOW) and "triedAt" not in out["theatres"]["iraq"]
    assert out["theatres"]["nile"]["triedAt"] == risk.iso(NOW) and out["theatres"]["gulf"] == theatre()
    model.complete.return_value = "{}", "gemini"
    none = risk.context(doc, dict(iraq=CTX_ROWS), model, NOW, due=["iraq"])
    assert none["asOf"] == "2026-12-18" and none["theatres"]["iraq"]["triedAt"] == risk.iso(NOW)


def test_a_bare_headline_is_written_again_and_kept_only_if_that_fails():
    rows = [dict(CTX_ROWS[0], origin="Reuters", grade="B2"), dict(CTX_ROWS[1], origin="Al-Monitor", grade="B2")]
    def lines(*replies):
        result, model = dict(iraq=dict(level=4, line=risk.newest(rows))), Mock(limited="")
        model.complete.side_effect = [(r, "gemini") for r in replies]
        risk.rewrite_headlines(result, dict(iraq=rows), model, {})
        return result["iraq"]["line"], model.complete.call_count
    good, ok = "Attacks on shipping off Basra go on while Baghdad looks for a way to stop them.", '{"faults":[]}'
    assert lines(json.dumps(dict(lines=dict(iraq=good))), ok) == (good, 2)
    assert lines(json.dumps(dict(lines=dict(iraq="At least 77 ships were hit.")))) == (risk.newest(rows), 1)
    bad = json.dumps(dict(faults=[dict(key="iraq", problem="wrong", fix="")]))
    assert lines(json.dumps(dict(lines=dict(iraq=good))), bad) == (risk.newest(rows), 2)
    assert lines("no json") == (risk.newest(rows), 1)


def test_refresh_reviews_context_after_other_reviews(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    doc = json.loads((tmp_path / 'desk.json').read_text())
    doc["cols"]["context"] = [["theatres", dict(asOf="2026-11-27", theatres=dict(iraq=theatre(), gulf=theatre()))]]
    doc["cols"]["snapshot"][0][1]["levelsAssessedAt"] = risk.iso(NOW)
    doc["cols"]["scorecards"][0][1]["asOf"] = risk.iso(NOW)
    doc["reviewMethods"] = dict.fromkeys(("regional", "countries"), risk.ANALYSIS_METHOD)
    (tmp_path / 'desk.json').write_text(json.dumps(doc))
    monkeypatch.setattr(risk.levels, 'gather_evidence', lambda *args: dict(iraq=CTX_ROWS, gulf=CTX_ROWS))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(dict(theatres=dict(iraq=ctx_reply(), gulf=ctx_reply()))), "gemini"
    risk.refresh(tmp_path, model, NOW, set())
    ctx = json.loads((tmp_path / 'desk.json').read_text())['cols']['context'][0][1]
    assert ctx["review"]["by"] == "gemini" and ctx["theatres"]["gulf"]["deskView"].startswith("Iraq's")
    assert apply_holds(dict(cols=dict(context=[["theatres", ctx]])), {CTX_ROWS[0]["url"]}) == 2


def choke(**extra):
    return {**dict(ladder="Conditional", status="disrupted", figure="Old figure.", since="2026-11-27",
                   criteria=[dict(t="Old fact", url="https://old.example")], history=[],
                   insurance=dict(t="Old cover", url="https://old.example", stale=False)), **extra}


CHOKE_ROWS = [dict(ROW, id=1, title="Tanker sunk off Djibouti", note="A tanker was sunk 33 nm off Djibouti.", grade="A2"),
              dict(ROW, id=2, url="https://example.com/2", title="War-risk cover rises", note="Premiums rose to 1% of hull value.")]


def choke_reply(**extra):
    return {**dict(ladder="Restricted", status="restricted", figure="A tanker was sunk 33 nm off Djibouti.",
                   criteria=[dict(t="Tanker sunk 33 nm off Djibouti.", ref=1), dict(t="Premiums rose to 1% of hull value.", ref=2),
                             dict(t="Traffic fell 50%.", ref=1)],
                   insurance=dict(t="War-risk premiums rose to 1% of hull value.", ref=2), refs=[1, 2]), **extra}


def test_chokepoint_rules():
    point = choke()
    assert risk.update_choke(point, choke_reply(), CHOKE_ROWS, NOW)
    assert point["ladder"] == "Restricted" and point["history"][-1]["level"] == "Restricted" and point["since"] == "2026-12-20"
    assert [c["url"] for c in point["criteria"]] == [ROW["url"], "https://example.com/2"]   # ungrounded fact dropped
    assert point["insurance"]["t"].startswith("War-risk") and point["status"] == "restricted"
    jump = choke(ladder="Open")
    assert risk.update_choke(jump, choke_reply(ladder="Restricted"), CHOKE_ROWS, NOW)
    assert jump["ladder"] == "Open"                                    # never two steps at once
    thin = choke()
    assert not risk.update_choke(thin, choke_reply(criteria=[dict(t="Tanker sunk.", ref=1)]), CHOKE_ROWS, NOW)
    assert thin["figure"] == "Old figure."


def test_a_tracker_figure_can_be_quoted_but_never_moves_a_chokepoint():
    count = lambda n, title: dict(ROW, id=n, url="https://hormuz.data-tracking.net/", title=title, note="", grade="", label="estimate")
    oil, cargo = count(1, "Oil out through Hormuz: 1.1 million barrels a day"), count(2, "Dry cargo through Hormuz: 82 ships")
    rows = risk.choke_evidence(dict(hormuz=[oil, cargo, ROW]), "hormuz")
    assert [r["title"] for r in rows] == [oil["title"], cargo["title"], ROW["title"]] and [r["id"] for r in rows] == [1, 2, 3]
    assert risk.choke_evidence(dict(hormuz=[oil, cargo]), "hormuz") == []   # nothing happened that a report shows: no review
    facts = [dict(t="An estimated 1.1 million barrels a day left.", ref=1), dict(t="82 dry cargo ships crossed.", ref=2)]
    point = choke()
    assert not risk.update_choke(point, choke_reply(figure="82 dry cargo ships crossed.", criteria=facts, refs=[1, 2]), rows, NOW)
    assert point["figure"] == "Old figure." and point["ladder"] == "Conditional"
    reply = choke_reply(figure="82 dry cargo ships crossed.", criteria=facts, refs=[1, 2, 3], status="open", ladder="Open")
    assert not risk.update_choke(point, reply, [*rows[:2], dict(rows[2], grade="C3")], NOW)   # nor beside one weak report
    assert (point["figure"], point["status"], point["ladder"]) == ("Old figure.", "disrupted", "Conditional")
    assert risk.update_choke(point, dict(reply, status="restricted", ladder="Restricted"), [*rows[:2], dict(rows[2], grade="A2")], NOW)
    assert (point["figure"], point["status"]) == ("82 dry cargo ships crossed.", "restricted")
    assert point["history"][-1]["url"] == ROW["url"]
    assert risk.newest([dict(oil, publishedAt="2026-12-20T00:00:00Z"), dict(ROW, publishedAt="2026-12-18T00:00:00Z")]).endswith(ROW["title"])
    south, both = (dict(ROW, publishedAt="2026-12-29T00:00:00Z", title=t) for t in ("MSF suspends South Sudan clinics after staff attacks", "South Sudan and Sudan agree a truce"))
    assert risk.newest([south, dict(ROW, publishedAt="2026-12-18T00:00:00Z")]).endswith(ROW["title"]) and risk.newest([south]).endswith(south["title"])
    assert risk.newest([both, dict(ROW, publishedAt="2026-12-18T00:00:00Z")]).endswith(both["title"])


def test_chokepoints_publish_on_snapshot():
    snap = dict(updated=OLD, chokepoints=dict(babelmandeb=choke(), suez=choke(ladder="Open")))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(dict(chokepoints=dict(babelmandeb=choke_reply()))), "gemini"
    out = risk.chokepoints(snap, dict(redsea=CHOKE_ROWS), model, NOW)
    assert out["chokepointsAssessedAt"] == risk.iso(NOW) and out["chokepoints"]["babelmandeb"]["ladder"] == "Restricted"
    assert out["chokepoints"]["suez"]["figure"] == "Old figure." and snap["chokepoints"]["babelmandeb"]["ladder"] == "Conditional"
    assert apply_holds(dict(cols=dict(snapshot=[["latest", out]])), {ROW["url"]}) >= 1


def test_chokepoint_fact_may_give_its_report_date():
    point = choke()
    reply = choke_reply(criteria=[dict(t="On 20 Dec a tanker was sunk 33 nm off Djibouti.", ref=1),
                                  dict(t="Premiums rose to 1% of hull value (20 Dec).", ref=2)])
    assert risk.update_choke(point, reply, CHOKE_ROWS, NOW)
    assert len(point["criteria"]) == 2


def scen_text_reply(**extra):
    post = lambda ref: dict(text="Tanker hit off Basra.", status="seen", ref=ref)
    return {**dict(cases={c: dict(narrative="Two tankers were hit off Basra.", markets="Brent firm.",
                                  impact={"Banks": "Liquidity holds."}, signposts=[post(1), post(2)])
                          for c in ("base", "esc", "settle")},
                   assumptions={"a1": dict(status="strained", note="Baghdad pledged action.", ref=2)},
                   indicators={"0": dict(current="Two tankers hit.", status="seen", ref=1)},
                   decisions=dict(investors=["Check Basra exposure."], policy=["Watch Baghdad."]),
                   keyDates=[dict(date="2026-12-28", label="Baghdad talks", ref=2), dict(date="2026-12-01", label="Old", ref=2)],
                   confidence="Two reports agree.", refs=[1, 2]), **extra}


def test_scenario_text_rewrite():
    scen = scenario_set(keyAssumptions=[dict(id="a1", text="No regime war", note="Old note", status="holding"),
                                        dict(id="a2", text="Other", note="Old")],
                        indicators=[dict(name="Tankers hit", threshold="5 a week", current="Old"), dict(name="X", current="Old")],
                        keyDates=[dict(date="2026-12-01", label="Old")], confidenceWhy="Old",
                        ranges=dict(note="Desk judgment", rows=[]))
    for c in scen["cases"]:
        c.update(narrative="Old", markets="Old", impact={"Banks": "Old"})
    assert risk.update_scenario_text(scen, scen_text_reply(), CTX_ROWS, NOW, "gemini")
    base = scen["cases"][0]
    assert base["narrative"].startswith("Two tankers") and len(base["signposts"]) == 2 and base["impact"]["Banks"] == "Liquidity holds."
    assert scen["keyAssumptions"][0]["status"] == "strained" and "note" not in scen["keyAssumptions"][1]
    assert scen["indicators"][0]["current"] == "Two tankers hit." and scen["indicators"][1]["current"].startswith("Not updated")
    assert scen["indicators"][0]["status"] == "red" and scen["indicators"][1]["status"] == "amber"
    assert [d["label"] for d in scen["keyDates"]] == ["Baghdad talks"] and "Old" not in scen["confidenceWhy"]
    assert "Desk" not in scen["ranges"]["note"] and scen["textModel"] == "gemini"
    thin = scenario_set()
    reply = scen_text_reply()
    reply["cases"]["esc"]["signposts"] = []
    assert not risk.update_scenario_text(thin, reply, CTX_ROWS, NOW, "gemini")
    assert thin["cases"][0].get("narrative") is None                # nothing applied when one case fails


def test_scenario_text_accepts_lists_and_string_refs():
    scen = scenario_set(keyAssumptions=[dict(id="a1", text="No regime war")],
                        indicators=[dict(name="Tankers hit", threshold="5 a week")])
    reply = scen_text_reply()
    cases = []
    for cid, case in reply["cases"].items():
        case["signposts"] = [dict(p, ref=str(p["ref"])) for p in case["signposts"]]
        cases.append(dict(case, id=cid))
    reply.update(cases=cases, assumptions=[dict(reply["assumptions"]["a1"], id="a1")],
                 indicators=[dict(reply["indicators"]["0"], ref="1")])
    assert risk.update_scenario_text(scen, reply, CTX_ROWS, NOW, "gemini")
    assert scen["cases"][0]["narrative"].startswith("Two tankers") and scen["keyAssumptions"][0]["status"] == "strained"
    assert scen["indicators"][0]["current"] == "Two tankers hit."


def test_scenario_text_backs_off_a_failing_set(monkeypatch):
    monkeypatch.setattr(risk, "evidence_for", lambda key, buckets: CTX_ROWS)
    rows = [["iran", scenario_set()], ["redsea", scenario_set()]]
    bad = scen_text_reply()
    bad["cases"]["esc"]["signposts"] = []
    model = Mock(limited="")
    model.complete.side_effect = [(json.dumps(scen_text_reply()), "gemini"), (json.dumps(bad), "gemini")]
    out = risk.scenario_text(rows, {}, model, NOW)
    assert out[0][1]["textAssessedAt"] == risk.iso(NOW) and out[1][1]["textTriedAt"] == risk.iso(NOW)
    model.complete.reset_mock()
    again = risk.scenario_text(out, {}, model, NOW + timedelta(minutes=40))
    assert model.complete.call_count == 0 and again[1][1].get("textAssessedAt") is None
    no_refs = scen_text_reply(refs=[])
    assert risk.update_scenario_text(scenario_set(), no_refs, CTX_ROWS, NOW, "gemini")   # sources taken from signposts


def test_levels_ask_the_strongest_model_and_retry_a_light_one_sooner():
    models = risk.Models(env={"GEMINI_API_KEY": "k"})
    before = list(models.gemini_models), models.timeout
    with risk.strongest(models):
        assert models.gemini_models == list(risk.LEVEL_MODELS)
        assert models.gemini_models[0] == "gemini-helium"
    assert (models.gemini_models, models.timeout) == before
    assert risk.level_interval({"levelsModel": "google/gemini-3.5-flash-lite"}) == timedelta(hours=1)
    assert risk.level_interval({"levelsModel": "google/gemini-pro-latest"}) == timedelta(hours=4)


def test_a_held_report_withdraws_the_scenario_review_before_it_is_published(tmp_path, monkeypatch):
    from fetch_feeds import Holds, moderation_url
    reply = fixture(tmp_path, monkeypatch)
    doc = json.loads((tmp_path / 'desk.json').read_text())
    doc["cols"]["scenarios"] = [["iran", scenario_set()]]
    (tmp_path / 'desk.json').write_text(json.dumps(doc))
    review = scenario_review() | dict(evidence=[dict(url="https://example.org/held")])
    (tmp_path / 'scenario-shadow.json').write_text(json.dumps(review))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(reply), "test"
    before = scenario_set()["cases"][0]["prob"]
    risk.refresh(tmp_path, model, NOW, Holds({moderation_url("https://example.org/held")}))
    assert json.loads((tmp_path / 'desk.json').read_text())['cols']['scenarios'][0][1]["cases"][0]["prob"] == before


def test_every_review_is_done_again_once_when_the_method_changes(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    asked = []
    monkeypatch.setattr(risk, "regional", lambda snap, *a: asked.append("regional") or {"levelsAssessedAt": risk.iso(NOW), "levelsMethod": risk.levels.METHOD})
    monkeypatch.setattr(risk, "countries", lambda *a: asked.append("countries") or {"asOf": risk.iso(NOW)})
    monkeypatch.setattr(risk, "stamp_level_changes", lambda *a: None)
    monkeypatch.setattr(risk, "record_level_history", lambda *a, **k: None)
    path = tmp_path / 'desk.json'
    doc = json.loads(path.read_text())
    doc["cols"]["snapshot"][0][1].update(levelsAssessedAt=risk.iso(NOW), levelsMethod=risk.levels.METHOD)
    doc["cols"]["scorecards"][0][1]["asOf"] = risk.iso(NOW)
    doc["cols"]["scenarios"] = [["iran", {**scenario_set(), "assessedAt": risk.iso(NOW), "stateRefs": [], "textAssessedAt": risk.iso(NOW),
                                          "textMethod": risk.ANALYSIS_METHOD}]]
    path.write_text(json.dumps(doc))
    shadow = lambda made: (tmp_path / 'scenario-shadow.json').write_text(json.dumps(review_from_fixture(made=made)))
    odds = lambda: dict(json.loads(path.read_text())["cols"]["scenarios"])["iran"]["cases"][0]["prob"]
    before = odds()
    shadow(NOW - timedelta(hours=1))                                   # made before the odds on show
    risk.refresh(tmp_path, Mock(limited=""), NOW, set())
    assert asked == ["regional", "countries"] and odds() == before
    later = NOW + timedelta(minutes=30)
    (tmp_path / 'feed.json').write_text(json.dumps(dict(lastSuccessfulCheck=risk.iso(later))))
    shadow(NOW + timedelta(minutes=15))
    risk.refresh(tmp_path, Mock(limited=""), later, set())
    assert asked == ["regional", "countries"] and odds() == 43 != before
    assert json.loads(path.read_text())["reviewMethods"] == dict.fromkeys(("regional", "countries", "scenarios"), risk.ANALYSIS_METHOD)


@pytest.mark.parametrize("ids", [None, [], [True], ["1"], [999], [1, 1], [1, 999], [1, False], {}])
def test_exposure_links_are_explicit_and_local(ids):
    prof = profile(exposure={"hormuz": "medium — old"})
    assert risk.update_profile(prof, reply(exposureRefs={"hormuz": ids}), PROFILE_ROWS, NOW, "m")
    assert prof["exposure"] == {"hormuz": "medium — old"}
    evidence = prof["exposureEvidence"]
    assert evidence["hormuz"] == dict(status="carried", reviewedOn="2026-12-20", basisAt="2026-11-27T00:00:00Z", refs=[])
    assert evidence["oilPrice"]["status"] == "unavailable"


@pytest.mark.parametrize("edits", [
    {"title": "Iraq tanker hit off Basra", "note": ""},
    {"title": "UAE hosts diplomatic talks", "note": "Diplomats met in Abu Dhabi"},
    {"grade": "C4"}, {"label": "state"}, {"url": "http://example.com/unsafe"},
    {"publishedAt": risk.iso(NOW + timedelta(seconds=1))},
    {"publishedAt": risk.iso(NOW - timedelta(days=8))},
])
def test_exposure_source_must_be_current_credible_local_and_topical(edits):
    prof = profile()
    risk.profile_exposures(prof, reply(), [PROFILE_ROWS[0] | edits], NOW)
    assert prof["exposureEvidence"]["hormuz"]["status"] == "carried"


def test_exposure_cannot_borrow_numbers_or_citations():
    other = dict(ROW, id=2, title="UAE president meets 99 diplomats", url="https://example.com/two")
    for links in [[1], [2], [1, 2]]:
        prof = profile()
        opinion = reply(refs=[1, 2], exposure={"hormuz": "high: 99 tankers hit"}, exposureRefs={"hormuz": links})
        assert risk.update_profile(prof, opinion, PROFILE_ROWS + [other], NOW, "m")
        assert prof["exposureEvidence"]["hormuz"]["status"] == "carried"
    prof = profile()
    assert risk.update_profile(prof, reply(refs=[2]), PROFILE_ROWS + [other], NOW, "m")
    assert prof["exposureEvidence"]["hormuz"]["status"] == "carried"


def test_profile_channel_hold_reaches_carried_citation_without_erasing_other_evidence():
    prof = profile()
    assert risk.update_profile(prof, reply(), PROFILE_ROWS, NOW, "m")
    first = prof["exposureEvidence"]["hormuz"]
    assert first["status"] == "cited" and first["supportedOn"] == "2026-12-20"
    assert first["refs"] == [risk.source(PROFILE_ROWS[0]) | {"origin": "Reuters"}]
    later = NOW + timedelta(days=8)
    fresh = [dict(ROW, title="UAE oil export revenues fall", url="https://example.com/oil", publishedAt=risk.iso(later)),
             dict(ROW, id=2, title="UAE ships divert from Red Sea", url="https://example.com/ships", publishedAt=risk.iso(later))]
    opinion = reply(summary="UAE ships reroute.", refs=[1, 2],
                    exposure={"oilPrice": "mixed: export revenues fall", "redsea": "high: ships diverted"},
                    exposureRefs={"oilPrice": [1], "redsea": [2]})
    assert risk.update_profile(prof, opinion, fresh, later, "m")
    evidence = prof["exposureEvidence"]
    assert evidence["hormuz"] == dict(first, status="carried", reviewedOn="2026-12-28")
    assert evidence["oilPrice"]["status"] == evidence["redsea"]["status"] == "cited"
    doc = {"cols": {"profiles": [["AE", prof]]}}
    assert apply_holds(doc, {ROW["url"]})
    assert not apply_holds(doc, {ROW["url"]})
    assert ROW["url"] not in json.dumps(doc)
    assert evidence["hormuz"]["status"] == "withdrawn" and evidence["hormuz"]["refs"] == []
    assert set(prof["exposure"]) == {"oilPrice", "redsea"}
    assert risk.profile_due(prof, later)
    assert risk.update_profile(prof, opinion, fresh, later, "m")
    assert prof["exposureEvidence"]["hormuz"]["status"] == "withdrawn"


def test_legacy_profile_withdrawal_and_retry_clock():
    prof = profile()
    assert apply_holds({"cols": {"profiles": [["AE", prof]]}}, {"https://old.example"})
    assert not prof["exposure"]
    assert risk.update_profile(prof, reply(exposureRefs=None), PROFILE_ROWS, NOW, "m")
    assert not prof["exposure"] and prof["summary"].startswith("Tanker attacks")
    future = risk.iso(NOW + timedelta(days=1))
    assert risk.profile_due(profile(method=risk.PROFILE_METHOD, assessedAt=future, triedAt=future), NOW)


def test_profile_reports_exclude_blocked_events_and_syndicated_duplicates():
    row = dict(PROFILE_ROWS[0], source="Reuters", eventKey="good")
    bad = [dict(digestEligible=False), dict(eventKey="blocked"), dict(grade="C1"), dict(label="analysis"),
           dict(url="https://example.com/held"), dict(firstSeenAt=risk.iso(NOW + timedelta(hours=1))),
           dict(url="javascript:void(0)"), dict(url=ROW["url"] + "?utm_source=duplicate"),
           dict(eventKey="good"), dict(publishedAt=risk.iso(NOW - timedelta(days=8)))]
    archive = [dict(row, url=f"https://example.com/{i}", eventKey=f"event-{i}") | edits for i, edits in enumerate(bad)]
    feed = dict(items=[row], events=[dict(key="blocked", digestEligible=False)])
    rows = risk.country_reports(feed, {"items": archive}, NOW, {"https://example.com/held"})["AE"]
    assert [r["url"] for r in rows] == [ROW["url"]]


def test_withdrawn_route_waits_for_its_own_successful_review():
    held = "https://old.example"
    point = choke(history=[{"url": held}, {"url": ROW["url"]}])
    other = choke(criteria=[], insurance={})
    snap = dict(chokepoints=dict(babelmandeb=point, suez=other))
    doc = {"cols": {"snapshot": [["latest", snap]]}}
    assert apply_holds(doc, {held})
    assert held not in json.dumps(doc)
    assert point["evidenceWithdrawn"] and "evidenceWithdrawn" not in other
    assert point["history"] == [{"url": ROW["url"]}]
    assert not risk.update_choke(point, choke_reply(criteria=[]), CHOKE_ROWS, NOW)
    assert point["evidenceWithdrawn"]
    model = Mock()
    model.complete.return_value = json.dumps(dict(chokepoints=dict(suez=choke_reply()))), "gemini"
    out = risk.chokepoints(snap, dict(redsea=CHOKE_ROWS), model, NOW)
    assert out["chokepoints"]["babelmandeb"]["evidenceWithdrawn"]
    assert risk.update_choke(point, choke_reply(), CHOKE_ROWS, NOW)
    assert "evidenceWithdrawn" not in point


@pytest.mark.parametrize("title,reason", [
    ("Egypt condemns attack on tanker near Strait of Hormuz", "high: tanker under attack"),
    ("Egypt claims oil tankers hit near Hormuz", "high: tanker under attack"),
    ("Egyptian delegation in London, tanker under attack near Hormuz", "high: tanker under attack"),
    ("Egypt tanker hit in Hormuz", "high: Egypt has stopped all crude exports"),
    ("Egypt may suspend all oil exports through Hormuz", "high: Egypt has stopped all crude exports"),
    ("Egypt suspends fuel shipments through Hormuz", "high: Egypt has stopped all crude exports"),
    ("Egypt tanker hit in Hormuz", "low: Egypt reopened the strait"),
])
def test_reaction_and_disruption_do_not_prove_export_halt(title, reason):
    prof = profile(id="EG")
    risk.profile_exposures(prof, reply(exposure={"hormuz": reason}), [dict(ROW, title=title, grade="B2")], NOW)
    assert prof["exposureEvidence"]["hormuz"]["status"] == "carried"


def test_direct_export_halt_and_legacy_basis_date_survive_new_review_dates():
    original = risk.iso(NOW - timedelta(days=20))
    prof = profile(id="EG", assessedAt=original)
    rows = [dict(ROW, title="Egypt halts all oil exports through Hormuz")]
    for offset in [0, 7]:
        assert risk.update_profile(prof, reply(exposureRefs={}), rows, NOW + timedelta(days=offset), "m")
        assert prof["exposureEvidence"]["hormuz"]["basisAt"] == original
    fresh = NOW + timedelta(days=8)
    opinion = reply(exposure={"hormuz": "high: Egypt has stopped all crude exports"})
    assert risk.update_profile(prof, opinion, [dict(rows[0], publishedAt=risk.iso(fresh))], fresh, "m")
    assert prof["exposureEvidence"]["hormuz"]["basisAt"] == risk.iso(fresh)


def test_profile_budget_protects_all_channels_after_eligibility():
    def article(n, title, **edits):
        return dict(ROW, title=title, source="Reuters", url=f"https://example.com/{n}", eventKey=f"event-{n}") | edits

    feed = {"items": [article(i, f"UAE opens diplomatic talks in district {i}") for i in range(12)]}
    archive = {"items": [article(12, "UAE oil export revenues surge", digestEligible=False),
                         article(13, "UAE condemns attack on tanker in Hormuz"),
                         article(14, "UAE ships divert from Red Sea"),
                         article(15, "UAE oil export revenues fall"),
                         article(16, "Tanker hit off Fujairah")]}
    rows = risk.country_reports(feed, archive, NOW, set())["AE"]
    assert [r["id"] for r in rows] == list(range(1, 13))
    assert [r["url"] for r in rows] == [f"https://example.com/{n}" for n in [*range(9), 14, 15, 16]]


def test_signpost_direction_update_keeps_original_source_and_dated_review():
    scenario = scenario_set()
    sign = scenario["cases"][0]["signposts"][0]
    sign.update(url="https://example.org/original", status="seen", direction="weakens")
    review = scenario_review()
    post = review["sets"]["iran"]["signposts"][0]
    post.update(published="seen", priorDirection="weakens")
    out = risk.scenarios([["iran", scenario]], review, NOW)
    changed = out[0][1]["cases"][0]["signposts"][0]
    assert changed["direction"] == "supports" and changed["url"] == sign["url"]
    assert changed["statusEvidence"] == {"reviewedAt": review["generatedAt"], "refs": post["refs"]}
    apply_holds({"cols": {"scenarios": out}}, {post["refs"][0]["url"]})
    assert out[0][1]["cases"][0]["signposts"] == []


@pytest.mark.parametrize("bad", [{"case": "other"}, {"n": True}, {"text": "New statement"}, {"published": "seen"},
                                 {"priorDirection": "weakens"}, {"direction": "unsupported"}, {"proposed": "false"},
                                 {"refs": []}, {"refs": [{"url": "javascript:alert(1)"}]}])
def test_invalid_or_reordered_sign_does_not_change_the_original(bad):
    review = scenario_review()
    review["sets"]["iran"]["signposts"][0].update(bad)
    out = risk.scenarios([["iran", scenario_set()]], review, NOW)
    assert out[0][1]["cases"][0]["signposts"][0] == {"text": "Talks", "status": "watch"}


def test_duplicate_or_replayed_sign_updates_are_ignored():
    review = scenario_review()
    posts = review["sets"]["iran"]["signposts"]
    posts.append(dict(posts[0], proposed="absent"))
    for ordered in (posts[:], posts[::-1]):
        review["sets"]["iran"]["signposts"] = ordered
        out = risk.scenarios([["iran", scenario_set()]], review, NOW)
        assert out[0][1]["cases"][0]["signposts"][0]["status"] == "watch"
    existing = scenario_set()
    sign = existing["cases"][0]["signposts"][0]
    sign["statusEvidence"] = {"reviewedAt": risk.iso(NOW), "refs": []}
    review["sets"]["iran"]["signposts"] = posts[:1]
    out = risk.scenarios([["iran", existing]], review, NOW)
    assert out[0][1]["cases"][0]["signposts"][0] == sign


@pytest.mark.parametrize("prob", [(30, 54, 16), (47, 52, True), (48, 36.0, 16),
                                  (48, "36", 16), (48, 36, 15), (61, 40, -1)])
def test_adoption_rechecks_probability_limits(prob):
    review = scenario_review(proposed=dict(zip(("base", "esc", "settle"), prob)))
    with pytest.raises(risk.DraftError):
        risk.scenarios([["iran", scenario_set()]], review, NOW)


def test_publication_rechecks_the_actual_pool_and_case_support():
    scenario = scenario_set(method="", resolution={"date": "2027-02-28"})
    review = scenario_review()
    result = review["sets"]["iran"]
    result["rules"] = scenario["resolution"]
    result["cases"]["base"] = dict(result["cases"]["esc"])
    ref = result["cases"]["base"]["refs"][0]
    report = dict(ref, id=1, label="", origin="Reuters", note="Strikes spread to Basra.")
    rows = [["iran", scenario]]
    assert risk.scenarios(rows, review, NOW, {"iran": [report]})[0][1]["cases"][0]["prob"] == 43
    for forged in ({"title": "Other"}, {"grade": "A1"}, {"url": "https://example.com/new"}, {"publisher": "AP"}):
        with pytest.raises(risk.DraftError):
            risk.scenarios(rows, review, NOW, {"iran": [{**report, **forged}]})
    result["cases"]["base"]["note"] = "Strikes killed 984 people."
    with pytest.raises(risk.DraftError):
        risk.scenarios(rows, review, NOW, {"iran": [report]})


@pytest.mark.parametrize("bad", [{"label": "state"}, {"grade": "C3"}, {"label": "estimate"},
                                 {"publisher": "IMF PortWatch"}, {"url": "http://example.com"},
                                 {"publishedAt": risk.iso(NOW)}])
def test_publication_rejects_unverified_material_moves(bad):
    review = scenario_review(proposed={"base": 40, "esc": 44, "settle": 16})
    cases = review["sets"]["iran"]["cases"]
    cases["base"] = dict(cases["esc"])
    cases["base"]["refs"][0].update(bad)
    with pytest.raises(risk.DraftError):
        risk.scenarios([["iran", scenario_set()]], review, NOW)

def test_undated_scenarios_cannot_bypass_report_pool_or_replay_a_review():
    review = scenario_review()
    with pytest.raises(risk.DraftError):
        risk.scenarios([["iran", scenario_set()]], review, NOW, {})
    with pytest.raises(risk.DraftError):
        risk.scenarios([["iran", scenario_set(assessedAt=review["generatedAt"])]], review, NOW)
    with pytest.raises(risk.DraftError):
        risk.scenarios([["iran", scenario_set()]], dict(review, method=True), NOW)


def test_review_missing_prior_direction_cannot_replace_a_known_direction():
    scenario = scenario_set()
    sign = scenario["cases"][0]["signposts"][0]
    sign["direction"] = "weakens"
    result = risk.scenarios([["iran", scenario]], scenario_review(), NOW)
    assert result[0][1]["cases"][0]["signposts"][0] == sign

def test_no_uncited_small_move_on_undated_set():
    review = scenario_review(proposed={"base": 45, "esc": 39, "settle": 16})
    review["sets"]["iran"].update(cases={}, signposts=[], state={})
    with pytest.raises(risk.DraftError):
        risk.scenarios([["iran", scenario_set()]], review, NOW, {})


def test_general_profile_hold_quarantines_shared_analysis_and_recovers():
    held = "https://held.example/article"
    safe = dict(title="Tankers off Fujairah", url="https://example.com/distinct")
    prof = profile(sources=[dict(url=held), safe], triedAt=risk.iso(NOW), assessedAt=risk.iso(NOW),
                   exposureEvidence={"hormuz": dict(status="cited", refs=[safe]),
                                     "redsea": dict(status="carried", refs=[]),
                                     "oilPrice": dict(status="cited", refs=[safe, dict(url=held)])})
    doc = {"cols": {"profiles": [["AE", prof]]}}
    assert apply_holds(doc, {held}) == 1
    assert prof["review"]["withdrawalScope"] == "general"
    assert prof["sources"] == [safe] and held not in json.dumps(doc)
    assert not {"summary", "politics", "watch"}.intersection(prof)
    assert prof["keyActors"] == [dict(name="MBZ", role="President")]
    assert prof["whatMoves"] == [dict(driver="Fujairah", channel="oil", sensitivity="high")]
    assert prof["economy"] == {"gdp2026": "n/a"}
    assert prof["exposure"] == {"hormuz": "medium — old"}
    assert prof["exposureEvidence"]["redsea"]["status"] == "withdrawn"
    assert prof["exposureEvidence"]["oilPrice"]["status"] == "withdrawn"
    assert risk.profile_due(prof, NOW)
    assert not risk.update_profile(prof, reply(refs=[]), PROFILE_ROWS, NOW, "model")
    assert not apply_holds(doc, {held}) and not apply_holds(doc, set())
    assert "summary" not in prof
    assert risk.update_profile(prof, reply(), PROFILE_ROWS, NOW, "model")
    assert "withdrawalScope" not in prof["review"] and not risk.profile_due(prof, NOW)
    assert prof["summary"].startswith("Tanker attacks")
    assert "redsea" not in prof["exposure"] and "oilPrice" not in prof["exposure"]


def test_profile_scope_survives_multiple_holds_and_legacy_profiles_fail_closed():
    held = "https://held.example/article"
    prof = profile(exposureEvidence={"redsea": dict(status="carried", refs=[dict(url=held)])})
    doc = {"cols": {"profiles": [["AE", prof]]}}
    assert apply_holds(doc, {held})
    assert prof["review"]["withdrawalScope"] == "channels"
    assert prof["summary"] == "Old desk text." and "redsea" not in prof["exposure"]
    assert not apply_holds(doc, set())
    assert apply_holds(doc, {"https://old.example"})
    assert prof["review"]["withdrawalScope"] == "general" and "summary" not in prof
    legacy = profile(review={"status": "Evidence withdrawn pending review"}, sources=[])
    doc["cols"]["profiles"] = [["AE", legacy]]
    assert apply_holds(doc, set())
    assert legacy["review"]["withdrawalScope"] == "general"
    assert "summary" not in legacy and not legacy["exposure"]
    assert not apply_holds(doc, set())


def test_refresh_never_passes_withdrawn_profile_analysis_to_model(tmp_path, monkeypatch):
    fixture(tmp_path, monkeypatch)
    path = tmp_path / "desk.json"
    doc = json.loads(path.read_text())
    doc["cols"]["profiles"] = [["AE", profile()]]
    doc["cols"]["snapshot"][0][1]["levelsAssessedAt"] = risk.iso(NOW)
    doc["cols"]["scorecards"][0][1]["asOf"] = risk.iso(NOW)
    doc["reviewMethods"] = dict.fromkeys(("regional", "countries"), risk.ANALYSIS_METHOD)
    path.write_text(json.dumps(doc))
    monkeypatch.setattr(risk, "country_reports", lambda *args, assessed_at=None: dict(AE=PROFILE_ROWS))
    model = Mock(limited="")
    model.complete.return_value = json.dumps(dict(profiles=dict(AE=reply()))), "gemini"
    risk.refresh(tmp_path, model, NOW, {"https://old.example"})
    prompt = model.complete.call_args.args[0]
    assert not any(value in prompt for value in ("Old desk text", "Old politics", "Old why", "Old stance", "Old note"))
    refreshed = dict(json.loads(path.read_text())["cols"]["profiles"])["AE"]
    assert refreshed["summary"].startswith("Tanker attacks") and "withdrawalScope" not in refreshed["review"]


def test_channel_hold_does_not_withdraw_unrelated_legacy_channel_on_recovery():
    held = "https://held.example/channel"
    prof = profile(assessedAt=risk.iso(NOW), exposureEvidence={"redsea": dict(status="carried", refs=[dict(url=held)])})
    assert apply_holds({"cols": {"profiles": [["AE", prof]]}}, {held})
    assert risk.update_profile(prof, reply(exposure={}), PROFILE_ROWS, NOW, "model")
    assert prof["exposureEvidence"]["redsea"]["status"] == "withdrawn"
    assert prof["exposureEvidence"]["hormuz"]["status"] == "carried"
    assert prof["exposure"]["hormuz"] == "medium — old"


def live_page(**change):
    """A review that cites a live blog, and the reports now: the blog with a new headline and time."""
    read = dict(title="Live: first strikes", url="https://example.com/live", publisher="Reuters", origin="Reuters",
                publishedAt=risk.iso(NOW - timedelta(hours=2)), grade="B2", label="")
    now = read | dict(title="Live: 9 more strikes", publishedAt=risk.iso(NOW), note="Nine dead") | change
    return read, {now["url"]: now}


def test_an_updated_live_page_is_cited_as_it_was_reviewed():
    read, current = live_page()
    made = NOW - timedelta(hours=1)
    assert risk.scenario_refs([read], made, []) is None
    assert risk.scenario_refs([read], made, [], current) == [read | dict(note="")]


def test_a_changed_or_missing_page_is_still_rejected():
    from fetch_feeds import Holds, moderation_url
    read, current = live_page()
    made = NOW - timedelta(hours=1)
    assert risk.scenario_refs([read], made, [], {}) is None
    for change in (dict(publisher="AP"), dict(publishedAt=risk.iso(NOW - timedelta(hours=3))),
                   dict(grade="C3"), dict(label="state"), dict(origin="AP")):
        assert risk.scenario_refs([read], made, [], live_page(**change)[1]) is None, change
    feed = dict(items=[dict(current[read["url"]], source="Reuters", t=risk.iso(NOW))])
    assert read["url"] in risk.levels.current_reports(feed, {}, {}, set(), NOW)
    held = Holds({moderation_url(read["url"])})
    assert risk.scenario_refs([read], made, [], risk.levels.current_reports(feed, {}, {}, held, NOW)) is None


def test_an_unchanged_report_cut_by_a_cap_is_still_cited():
    read, current = live_page()
    same = current[read["url"]] | dict(title=read["title"], publishedAt=read["publishedAt"])
    assert risk.scenario_refs([read], NOW, [], {read["url"]: same})[0]["note"] == "Nine dead"


def test_the_lookup_of_current_reports_has_no_cap():
    items = [dict(title=f"Air strikes hit Iran site {n}", url=f"https://example.com/{n}", source="Reuters", grade="B2",
                  publishedAt=risk.iso(NOW - timedelta(minutes=n))) for n in range(100)]
    assert len(risk.levels.current_reports(dict(items=items), {}, {}, set(), NOW)) == 100


def test_a_live_blog_update_does_not_drop_the_review_of_2_january(capsys):
    read, current = live_page()
    rows = [["iran", scenario_set(cases=[dict(id="base", prob=63), dict(id="esc", prob=34), dict(id="settle", prob=3)])]]
    review = scenario_review()
    result = review["sets"]["iran"]
    result.update(published=dict(base=63, esc=34, settle=3), proposed=dict(base=50, esc=48, settle=2),
                  cases=dict(base=dict(refs=[read]), esc=dict(refs=[read]), settle=dict(refs=[read])), signposts=[], state={})
    with pytest.raises(risk.DraftError):
        risk.scenarios(rows, review, NOW, {})
    assert "::warning::iran: scenario review not published, a cited report is no longer in the feed: Reuters, Live: first strikes" in capsys.readouterr().out
    out = risk.scenarios(rows, review, NOW, {}, current)
    assert [c["prob"] for c in out[0][1]["cases"]] == [50, 48, 2]


def retitled(old, new, url="https://example.com/story/1", **change):
    read, current = live_page(url=url, title=new, **change)
    read.update(url=url, title=old)
    return risk.scenario_refs([read], NOW - timedelta(hours=1), [], current)


def test_a_new_headline_under_the_same_time_is_the_same_page():
    read, current = live_page(publishedAt=risk.iso(NOW - timedelta(hours=2)))
    assert risk.scenario_refs([read], NOW - timedelta(hours=1), [], current)


def test_a_retitled_page_that_still_tells_the_same_news_is_cited():
    assert retitled("Iran fires missiles at Saudi Arabia, Kuwait and Israel as UAE issues alerts",
                    "Iran fires missiles at Saudi Arabia, Kuwait and Israel as Qatar reports attack",
                    url="https://gulfnews.com/world/1.500802968")


@pytest.mark.parametrize("new", ["Correction: nobody was killed", "Correction: 40 killed in strike on Iran was wrong",
                                 "Army denies 40 killed in strike on Iran", "Nobody killed in strike on Iran, officials say"])
@pytest.mark.parametrize("url", ["https://example.com/story/1", "https://example.com/live"])
def test_a_correction_or_denial_is_never_the_same_page(new, url):
    assert retitled("40 killed in strike on Iran", new, url=url) is None


def test_another_story_at_the_same_link_is_rejected_unless_the_page_is_live():
    assert retitled("40 killed in strike on Iran", "Oil climbs as traders weigh supply") is None
    assert retitled("40 killed in strike on Iran", "Oil climbs as traders weigh supply", url="https://example.com/liveblog/1")


@pytest.mark.parametrize("cases", [["a"], "text", 7])
def test_a_malformed_set_is_skipped_and_the_other_still_publishes(cases, capsys):
    rows = [["iran", scenario_set()], ["redsea", scenario_set()]]
    review = scenario_review()
    review["sets"]["redsea"] = json.loads(json.dumps(review["sets"]["iran"]))
    review["sets"]["iran"]["cases"] = cases
    out = risk.scenarios(rows, review, NOW, None)
    assert out[0][1] == rows[0][1] and out[1][1]["assessedAt"] == risk.iso(NOW)
    assert "::warning::iran: scenario review not published" in capsys.readouterr().out


def test_an_unchanged_report_must_belong_to_the_sets_theatres():
    read, current = live_page()
    same = current[read["url"]] | dict(title=read["title"], publishedAt=read["publishedAt"])
    for theatres, ok in ((["iran"], True), (["sudan"], False)):
        mine = risk.in_set({read["url"]: same | dict(theatres=theatres)}, "iran")
        refs = risk.scenario_refs([read], NOW, [], mine)
        assert bool(refs) == ok and (not ok or "theatres" not in refs[0])
    assert "not among this set's reports" in risk.lost_citation(dict(cases=dict(base=dict(refs=[read]))), NOW, [], mine)


def test_a_retitled_page_is_not_called_gone():
    read, current = live_page(grade="C3")
    why = risk.lost_citation(dict(cases=dict(base=dict(refs=[read]))), NOW, [], current)
    assert why.startswith("a cited page was retitled or regraded")
