"""One scale for the map and the theatres: countries are rated on the theatre criteria and theatres follow them."""
import json
from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import pytest

import refresh_risk as risk
import theatre_levels as levels

NOW = datetime(2026, 12, 28, 15, tzinfo=timezone.utc)


def feed(*rows):
    return {"items": [{"title": title, "url": f"https://example.org/{n}", "source": "Reuters", "t": risk.iso(NOW - timedelta(days=age)),
                       "grade": "B2", "label": "global", "theatre": theatre, "severity": 4} for n, (title, theatre, age) in enumerate(rows)]}


def test_each_country_gets_reports_on_its_own_soil():
    rows = levels.gather_evidence(feed(
        ("Two killed by missile debris in Riyadh", "gulf", 1), ("Kuwait air defences intercept drones", "gulf", 2),
        ("Tanker hit by projectile off Oman in Gulf of Oman", "hormuz", 1), ("Air strike kills eleven in Taiz market, Yemen", "redsea", 1),
        ("Qatari LNG carrier hit in Strait of Hormuz", "hormuz", 1),
    ), {}, {}, frozenset(), NOW, None, True)
    titles = {key: [r["title"] for r in rows[key]] for key in levels.STATE_IDS}
    assert "Riyadh" in titles["SA"][0] and "Kuwait" in titles["KW"][0] and "Taiz" in titles["YE"][0]
    assert "Tanker hit" in titles["OM"][0] and rows["OM"][0]["atSea"], "a ship hit off its coast counts for Oman, as one at sea"
    assert not titles["QA"], "a Qatari ship hit elsewhere is not an attack on Qatar"
    assert not any("atSea" in r for key in ("SA", "KW", "YE", "hormuz") for r in rows[key])
    ids = [r["id"] for bucket in rows.values() for r in bucket]
    assert len(ids) == len(set(ids))
    assert set(levels.gather_evidence(feed(), {}, {}, frozenset(), NOW)) == set(levels.THEATRE_IDS), "other reviews are unchanged"


SIX = {"SA": 4, "AE": 2, "QA": 2, "KW": 4, "BH": 1, "OM": 2}


def rated(**changes):
    return {key: {"level": level, "line": f"{key} line", "refs": [{"url": "x"}], "lastMet": {str(level): risk.iso(NOW)}, "assessedAt": risk.iso(NOW)}
            for key, level in {**SIX, **changes}.items() if level}


def test_a_theatre_takes_its_worst_country():
    theatres = {"gulf": {"level": 5, "line": "Own", "reasons": []}, "redsea": {"level": 3}, "iran": {"level": 4}}
    levels.roll_up(theatres, rated(YE=5), {}, NOW)
    gulf = theatres["gulf"]
    assert (gulf["level"], gulf["drivers"], gulf["line"]) == (4, ["SA", "KW"], "SA line")
    assert gulf["reasons"][0] == "highest of its countries: SA, KW" and gulf["lastMet"]["4"] == risk.iso(NOW)
    assert (theatres["redsea"]["level"], theatres["redsea"]["drivers"]) == (5, ["YE"])
    assert theatres["iran"] == {"level": 4}


def test_a_country_without_a_rating_never_pulls_its_theatre_down():
    for title, level in (("Missiles kill forty in Kuwait City", 5), ("Missiles kill two in Dubai", 2), ("Oil price falls", 2)):
        theatres = {"gulf": {"level": 5, "refs": [{"title": title}]}}
        levels.roll_up(theatres, rated(SA=0, KW=0), {}, NOW)
        assert theatres["gulf"]["level"] == level, f"its own level counts only for a country nobody rated: {title}"


def test_ratings_kept_from_an_earlier_review_do_not_hide_a_new_escalation():
    kept = {key: {**row, "assessedAt": risk.iso(NOW - timedelta(hours=4))} for key, row in rated().items()}
    theatres = {"gulf": {"level": 5, "lastMet": {"5": risk.iso(NOW)}, "refs": [{"title": "Missiles kill forty in Kuwait City"}]}}
    levels.roll_up(theatres, kept, {}, NOW)
    assert theatres["gulf"]["level"] == 5
    # and the level it met on its own evidence is held at the next full review
    later, again = NOW + timedelta(hours=4), {"gulf": {"level": 4}}
    fresh = {key: {**row, "assessedAt": risk.iso(later)} for key, row in rated().items()}
    levels.roll_up(again, fresh, theatres, later)
    assert again["gulf"]["level"] == 5


def test_a_rating_too_old_for_the_page_no_longer_counts():
    old = {key: {**row, "assessedAt": risk.iso(NOW - timedelta(days=4))} for key, row in rated(SA=5).items()}
    theatres = {"gulf": {"level": 4}}
    levels.roll_up(theatres, old, {}, NOW)
    assert theatres["gulf"] == {"level": 4}


def test_reviews_do_not_pile_up_reasons_and_a_full_one_dates_the_theatre():
    theatres = {"gulf": {"level": 4, "reasons": ["structural"], "assessedAt": "2026-01-01T00:00:00Z"}}
    for _ in range(3):
        levels.roll_up(theatres, rated(), {}, NOW)
    assert theatres["gulf"]["reasons"] == ["highest of its countries: SA, KW", "structural"]
    assert theatres["gulf"]["assessedAt"] == risk.iso(NOW)


def test_a_published_level_is_held_until_its_five_days_are_over():
    for age, level in ((2, 5), (6, 4)):
        theatres = {"gulf": {"level": 5}}
        levels.roll_up(theatres, rated(), {"gulf": {"lastMet": {"5": risk.iso(NOW - timedelta(days=age))}}}, NOW)
        assert theatres["gulf"]["level"] == level


def test_red_sea_keeps_its_own_level_when_the_strait_is_worse():
    theatres = {"redsea": {"level": 5}}
    levels.roll_up(theatres, rated(YE=4), {}, NOW)
    assert (theatres["redsea"]["level"], theatres["redsea"]["drivers"]) == (5, [])


def test_which_countries_a_headline_puts_on_the_map():
    assert levels.states_named("Five killed in Iraq attack, drones target Kuwait, tankers struck off Oman") == {"KW": False, "OM": True}
    assert levels.states_named("Tankers struck off Iraq, UAE") == {"AE": True}
    assert levels.named_states("Saudis intercept missile over capital") == ["SA"]
    assert levels.named_states("Air strike hits Hodeida port") == ["YE"]
    assert levels.named_states("Beirut airport reopens; Emirates cancels flights") == []


@pytest.mark.parametrize("title,found", [
    ("Tanker reports explosion off Oman as UK issues warning near Strait of Hormuz", {"OM": True}),
    ("Three oil tankers explode west of Strait of Hormuz, north of Khasab", {"OM": True}),
    ("Indian sailor killed in drone strike on ship near UAE", {"AE": True}),
    ("Tanker hit off Oman as drones strike Kuwait", {"OM": True, "KW": False}),
    ("Tanker attacked as Oman hosts talks near Muscat", {}),
    ("Qatari tanker struck off Oman", {"OM": True}), ("Qatar's LNG fleet comes under mounting attack as Hormuz crisis deepens", {}),
    ("UAE condemns attack on tanker in Hormuz", {}), ("Saudi tanker struck in Red Sea", {}),
    ("Tanker hit 60 nautical miles off Oman", {}), ("Tanker hit 20 nautical miles off Oman", {"OM": True}),
    ("Tanker hit at Saudi refinery by projectile", {"SA": False}), ("Two killed as tanker hit in Fujairah port", {"AE": False}),
    ("US aircraft carrier strikes Yemen's Hodeidah", {"YE": False}),
    ("Iranian missiles hit US Fifth Fleet headquarters in Bahrain", {"BH": False}), ("Iranian missiles hit Kuwait and tankers in Gulf", {"KW": False}),
    ("Several tankers hit off Iraq and UAE in latest Gulf escalation", {"AE": True}), ("Tanker hit off Oman and drones strike Kuwait", {"OM": True, "KW": False}),
    ("Several tankers hit off Iraq and UAE as Iran steps up attacks", {"AE": True}), ("US warship struck off Oman", {"OM": True}),
    ("Missiles hit Kuwait and Bahrain as tanker burns", {"KW": False, "BH": False}), ("Tanker struck in Hormuz, UAE officials say", {}),
    ("Tankers hit off Iraq and UAE in Iranian attacks", {"AE": True}), ("Drones hit Kuwait and Bahrain, tanker ablaze", {"KW": False, "BH": False}),
    ("Kuwait and Bahrain intercept drones as ships hit in Hormuz", {"KW": False, "BH": False}), ("Tankers attacked off Fujairah and Khasab", {"AE": True, "OM": True}),
    ("Tanker attacked in Omani waters", {"OM": True}), ("Tanker hit at Jizan as Houthis renew threat", {"SA": False}),
    ("Tanker hit off Oman after strikes on Iranian ports", {"OM": True}), ("Iran seizes tanker off Oman coast", {"OM": True}),
    ("Qatari tanker seized by Iran in Strait of Hormuz", {}), ("Supertanker on fire off Oman", {"OM": True}),
    ("Tanker bound for Sohar struck in Red Sea", {}), ("Tanker hit 1,000 km off Oman", {}),
    ("Drone attack on Fujairah halts tanker loading", {"AE": False}),
    ("Missile attack on Qatar's Ras Laffan halts LNG, ships diverted", {"QA": False}),
    ("Iran attacks UAE ports, damaging ships", {"AE": False}),
    ("Tankers hit off Iraq, UAE as Iran steps up attacks", {"AE": True}),
    ("Iran hits tanker off Qatar, strikes Bahrain", {"QA": True, "BH": False}),
    ("Houthis attack Saudi tanker in Red Sea", {}),
    ("Attack on Kuwait-flagged tanker in Hormuz kills two", {}),
    ("Oman-bound cargo ship struck in Hormuz", {}),
    ("Drone strike on Jeddah port damages two ships", {"SA": False}),
    ("Saudi Arabia intercepts missiles as tanker burns off Oman", {"SA": False, "OM": True}),
    ("Explosion reported on tanker 9 nautical miles north of Sohar, Oman", {"OM": True}),
    ("Two tankers hit by projectiles off Khasab, UKMTO says", {"OM": True}),
    ("Vehicle carrier on fire after strike east of Fujairah", {"AE": True}),
    ("Houthi missile hits oil tanker off Yemen's Hodeidah", {"YE": True}),
    ("US strikes Houthi targets in Hodeidah after attack on warship", {"YE": False}),
    ("Iranian drones hit Kuwait airport, tanker attacked off Bahrain", {"KW": False, "BH": True}),
    ("Saudi-led coalition says it destroyed boat targeting ship off Jizan", {"SA": True}),
    ("Israeli strikes hit Yemen's Hodeidah port and a ship", {"YE": False}),
    ("Tanker struck by drone in Gulf of Oman", {}),
    ("Tanker struck by drone in Gulf of Oman, 30 miles off Fujairah", {}),
    ("Iran's Revolutionary Guards seize tanker near Oman", {"OM": True}),
    ("Iran seizes UAE-owned vessel in Strait of Hormuz", {}),
    ("Qatar condemns attack on LNG tanker in Hormuz", {}),
    ("Kuwait says tanker attacked in its waters", {}),
    ("Tanker attacked in Kuwaiti waters, ministry says", {"KW": True}),
    ("Drones target Saudi refinery and tanker at Jizan", {"SA": False}),
    ("Missiles fired at Riyadh as Houthis claim attack on Saudi ship", {"SA": False}),
    ("Three killed in attack on ship off Yemen", {"YE": True}),
    ("UAE air defences intercept drones; tanker hit near Fujairah", {"AE": False}),
    ("Bahrain says drones hit refinery, ship ablaze in harbour", {"BH": False}),
    ("Fire on tanker at Kuwait's Mina al-Ahmadi after drone attack", {"KW": False}),
    ("Oil jumps after tankers attacked off UAE and Oman", {"AE": True, "OM": True}),
    ("Oil rises as attack on tankers near Oman fans supply fears", {"OM": True}),
    ("India says sailors killed in tanker attack off Oman were its citizens", {"OM": True}),
    ("US Navy ship shoots down drones fired from Yemen", {"YE": False}),
    ("Iranian strike on US base in Qatar, ships told to avoid Hormuz", {"QA": False}),
    ("Al Udeid base hit by missiles, tankers halt", {"QA": False}),
    ("Emirati tanker hit by drone in Red Sea", {}),
    ("Houthis claim attacks on Saudi oil tanker and Israeli port", {}),
    ("UKMTO reports ship hit 15NM southeast of Fujairah", {"AE": True}),
    ("Ship attacked 90 nautical miles off Oman's Duqm", {}),
])
def test_a_ship_counts_where_it_was_hit_not_where_it_is_from(title, found):
    assert levels.states_named(title) == found


@pytest.mark.parametrize("place,found", [
    ("9NM north of Sohar, Oman", {"OM": True}), ("42NM south of Duqm, Oman", {}), ("5NM east of Fujairah, Oman", {"AE": True}),
    ("in the Jizan refinery, Saudi Arabia", {"SA": False}), ("within the Strait of Hormuz", {}), ("42NM south of Al Faw, Iraq", {}),
])
def test_an_official_notice_gives_its_place_in_the_text(place, found):
    assert levels.notice_states("UKMTO #283 · Attack · Gulf of Oman", f"UKMTO has received a report of an incident {place}. A tanker was hit.") == found
    assert levels.notice_states("UKMTO #284 · Advisory · Gulf of Oman", f"UKMTO has received a report of an incident {place}.") == {}


def test_ships_alone_never_put_a_country_at_war():
    days = [dict(row, atSea=True) for row in rows("OM", 1)]
    assert levels.supported(5, days) == 4 and levels.supported(5, [dict(row, atSea=False) for row in days]) == 5


def test_a_rise_needs_a_second_reading_that_agrees(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n) for n, key in enumerate(levels.STATE_IDS)}
    answer = lambda level, keys=levels.STATE_IDS: (json.dumps({"theatres": {
        key: {"level": level, "criterion": "Strikes on most days", "refs": [r["id"] for r in evidence[key]]} for key in keys}}), "test")
    fresh = risk.iso(NOW - timedelta(days=1))
    old = {"SA": {"level": 4, "lastMet": {"4": fresh}}, "KW": {"level": 5, "lastMet": {"5": fresh}}}
    model = Mock(writer="")
    model.complete.side_effect = [answer(5), answer(3, [k for k in levels.STATE_IDS if k != "KW"])]
    out = risk.state_levels(old, evidence, model, NOW, [], {}, {})
    prompt = model.complete.call_args.args[0]
    assert model.complete.call_args.kwargs["task"] == "second" and "## SA" in prompt and "## KW" not in prompt, "a level already met is not read again"
    assert (out["SA"]["level"], out["KW"]["level"], out["OM"]["level"]) == (4, 5, 3), "no rise, no fall, and a new rating takes the lower one"
    assert "second reading: 5 not confirmed" in out["SA"]["reasons"] and "5" not in out["SA"]["lastMet"]
    model.complete.side_effect = [answer(5), answer(5)]
    assert risk.state_levels(old, evidence, model, NOW, [], {}, {})["SA"]["level"] == 5
    model.complete.side_effect = [answer(5), answer(5, ["SA"])]
    with pytest.raises(risk.NoSecondReading):
        risk.state_levels(old, evidence, model, NOW, [], {}, {})
    model.complete.side_effect = [answer(5), answer("4")]
    with pytest.raises(risk.NoSecondReading):   # an answer that cannot be read is no answer
        risk.state_levels(old, evidence, model, NOW, [], {}, {})
    model.complete.side_effect = [answer(2)]
    assert risk.state_levels(old, evidence, model, NOW, [], {}, {})["OM"]["level"] == 2, "a low level is not read twice"


def test_on_a_new_scale_the_stronger_reading_sets_the_level(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n) for n, key in enumerate((*levels.THEATRE_IDS, *levels.STATE_IDS))}
    answer = lambda level: {"theatres": {key: {"level": level, "criterion": "Strikes on most days", "refs": [r["id"] for r in bucket]} for key, bucket in evidence.items()}}
    model = Mock(writer="")
    model.complete.side_effect = lambda prompt, **kw: (json.dumps(answer(5 if kw["task"] == "second" else 4)), "test")
    snap = {"updated": risk.iso(NOW), "levelsMethod": levels.METHOD - 1, "theatres": {k: {"level": 3} for k in levels.THEATRE_IDS}, "states": {}}
    out = risk.regional(snap, evidence, model, NOW, {})
    assert {r["level"] for r in (*out["theatres"].values(), *out["states"].values())} == {5}
    out = risk.regional(dict(snap, levelsMethod=levels.METHOD), evidence, model, NOW, {})
    assert {r["level"] for r in out["states"].values()} == {4}, "afterwards it can only hold a rise back"
    model.complete.side_effect = lambda prompt, **kw: (json.dumps(answer(None if kw["task"] == "second" else 4)), "test")
    assert {r["level"] for r in risk.regional(snap, evidence, model, NOW, {})["theatres"].values()} == {4}, "with no second rating the first is the only one on the new scale"


def test_old_ratings_are_not_reworded_under_new_rules():
    snap = {"levelsMethod": levels.METHOD - 1, "chokepoints": {"hormuz": {"ladder": "Restricted"}}, "theatres": {"gulf": {"level": 3}},
            "states": {"OM": {"level": 1, "line": levels.QUIET, "assessedAt": risk.iso(NOW)}}}
    doc = {"cols": {"snapshot": [["latest", snap]]}}
    before = json.dumps(doc)
    risk.settle_strait(doc, {}, NOW)
    assert json.dumps(doc) == before


def test_a_rise_of_a_country_without_a_second_reading_stops_the_review(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n) for n, key in enumerate((*levels.THEATRE_IDS, *levels.STATE_IDS))}
    reply = {key: {"level": 5, "criterion": "Strikes on most days", "refs": [r["id"] for r in bucket]} for key, bucket in evidence.items()}

    def complete(prompt, **kw):
        if kw["task"] == "second":
            raise risk.NoReply("no time left")
        return json.dumps({"theatres": reply}), "test"
    fresh = {"5": risk.iso(NOW - timedelta(days=1))}
    snap = {"updated": risk.iso(NOW), "levelsMethod": levels.METHOD, "theatres": {k: {"level": 5, "lastMet": fresh} for k in levels.THEATRE_IDS},
            "states": {k: {"level": 2, "lastMet": {}} for k in levels.STATE_IDS}}
    with pytest.raises(risk.NoSecondReading):
        risk.regional(snap, evidence, Mock(complete=complete), NOW, {})



def test_a_new_scale_waits_for_every_country(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n) for n, key in enumerate((*levels.THEATRE_IDS, *levels.STATE_IDS))}
    good = {"theatres": {key: {"level": 4, "criterion": "Strikes", "refs": [r["id"] for r in evidence[key]]} for key in levels.THEATRE_IDS}}
    model = Mock(writer="")
    model.complete.side_effect = lambda prompt, **kw: ("{}" if "## SA" in prompt else json.dumps(good), "test")
    snap = {"updated": risk.iso(NOW), "levelsMethod": levels.METHOD - 1, "theatres": {k: {"level": 3} for k in levels.THEATRE_IDS}, "states": {}}
    with pytest.raises(risk.DraftError):
        risk.regional(snap, evidence, model, NOW, {})


def test_each_day_of_the_week_keeps_its_own_violence():
    week = [("Israeli strikes kill nine in Gaza", n, 3) for n in range(7)]
    loud = [(f"Six more chiefs assassinated, year {n} of the war reviewed", n % 3, 5) for n in range(20)]
    items = [{"title": f"{title} on day {n}", "url": f"https://example.org/{k}", "source": "Reuters", "t": risk.iso(NOW - timedelta(days=age)), "grade": "B2",
              "label": "global", "theatre": "levant", "severity": severity} for k, ((title, age, severity), n) in enumerate(zip(week + loud, range(99)))]
    titles = [r["title"] for r in levels.gather_evidence({"items": items}, {}, {}, frozenset(), NOW)["levant"]]
    assert sum(t.startswith("Israeli strikes") for t in titles) == 7
    assert levels.carried_out_by("SA", "Saudi airstrike kills 12 people in Yemen") and not levels.carried_out_by("SA", "Houthi strike kills two in Saudi capital")


def rows(key, start, severity=4):
    return [{"id": start + n, "title": f"{('Missile strike', 'Drones intercepted', 'Power station burns', 'Port shelled')[n]} in {key}", "url": f"https://example.org/{key}{n}", "publisher": "Reuters", "origin": o, "note": "",
             "publishedAt": risk.iso(NOW - timedelta(days=n)), "grade": "B2", "label": "global", "severity": severity} for n, o in enumerate(("Reuters", "AP", "BBC", "AFP"))]


def review(old=None, skip=(), quiet=(), silent=(), ladder="Open"):
    evidence = {key: rows(key, 1 + 10 * n, 2 if key in quiet else 4) for n, key in enumerate(levels.STATE_IDS)}
    reply = {key: {"level": 5, "criterion": "Strikes on most days", "refs": [r["id"] for r in evidence[key]]}
             for key in levels.STATE_IDS if key not in (*skip, *quiet)}
    reply.update({key: {"level": None} for key in quiet if key not in silent})
    model = Mock()
    model.complete.return_value = json.dumps({"theatres": reply}), "test"
    return risk.state_levels(old or {}, evidence, model, NOW, [], {}, {"chokepoints": {"hormuz": {"ladder": ladder}}})


def test_levels_changes_and_quiet_countries(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    out = review({"SA": {"level": 4, "lastMet": {}}, "KW": {"level": 5, "prev": 3, "changedAt": "2026-12-20T00:00:00Z"}}, skip=("AE",), quiet=("BH",))
    assert (out["SA"]["level"], out["SA"]["prev"], out["SA"]["changedAt"], out["SA"]["trend"]) == (5, 4, risk.iso(NOW), "up")
    assert (out["KW"]["prev"], out["KW"]["changedAt"], out["KW"]["trend"]) == (3, "2026-12-20T00:00:00Z", "flat")
    assert out["BH"]["level"] == 1
    assert "AE" not in out, "serious reports and no rating is not calm"


def test_too_few_ratings_keep_the_prior_review(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    with pytest.raises(risk.DraftError):
        review(skip=("AE", "QA", "OM"))
    with pytest.raises(risk.DraftError):
        review(skip=("AE", "QA", "OM"), ladder="Restricted")   # the strait's minimum does not stand in for an answer


def test_calm_needs_an_answer(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    out = review(quiet=("BH", "OM"), silent=("OM",))
    assert out["BH"]["level"] == 1 and "OM" not in out


def test_a_harmless_serious_story_does_not_block_calm():
    row = lambda title, severity, note="": {"title": title, "severity": severity, "note": note}
    assert not risk.alarming(row("Bahrain parliament approves proposal for three-day weekend", 3))
    assert risk.alarming(row("Air defences intercept drones over Manama", 3)) and risk.alarming(row("Minister resigns", 4))
    assert risk.alarming(row("Embassy statement", 3, "It warned of a threat to shipping.")) and not risk.alarming(row("Drone show marks national day", 2))


def test_a_serious_story_blocks_calm_unless_it_is_plainly_routine():
    for title in ("Kuwait closes airspace", "Sirens sound in Manama", "Two dead in Muscat", "Bahrain arrests 12 over IRGC cell",
                  "Debris falls on Doha suburb", "Projectile lands near Duqm", "Parliament approves emergency tax to fund war",
                  "Boursa Kuwait closes lower after blast", "Bahrain parliament holiday cut short by sirens",
                  "Gunmen take MPs hostage as Kuwait National Assembly debates housing", "Hostages taken at Bahrain parliament ahead of holiday",
                  "Boursa Kuwait closes lower as Hormuz blockade bites", "Boursa Kuwait closes lower after refinery fire",
                  "Bahrain Bourse closes lower as curfew imposed", "Two shot at Bahrain parliament over pension vote",
                  "Kuwait lawmakers kidnapped on school visit", "Something unheard of", "", None):
        assert risk.alarming({"title": title, "severity": 3}), title
    for title in ("Boursa Kuwait closes higher", "Bahrain Business: All Share Index closes lower"):
        assert not risk.alarming({"title": title, "severity": 3}), title
        assert risk.alarming({"title": title, "severity": 4}), title


def test_a_country_the_review_skips_keeps_its_last_rating_and_its_date(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    day, old = risk.iso(NOW - timedelta(days=1)), risk.iso(NOW - timedelta(days=4))
    prior = {"BH": {"level": 3, "own": 1, "lastMet": {}, "assessedAt": day, "line": "x", "reasons": ["chokepoint floor 3"], "refs": []},
             "QA": {"level": 4, "own": 4, "lastMet": {}, "assessedAt": day, "line": "Strikes on Doha.", "reasons": ["criterion 4 met"], "refs": [{"url": "u"}]}}
    out = review(prior, skip=("BH", "QA"), ladder="Restricted")
    assert (out["BH"]["level"], out["BH"]["own"], out["BH"]["assessedAt"]) == (3, 1, day)
    assert out["BH"]["line"].startswith("Kept from the last review") and "is restricted" in out["BH"]["line"] and "No material" not in out["BH"]["line"]
    assert (out["QA"]["level"], out["QA"]["line"], out["QA"]["assessedAt"], out["QA"].get("changedAt")) == (4, "Strikes on Doha.", day, None)
    assert "BH" not in review({"BH": dict(prior["BH"], assessedAt=old)}, skip=("BH",), ladder="Restricted"), "too old to show"
    assert "kept" not in review(out, ladder="Restricted")["BH"], "the next answer replaces it"


def test_a_failed_country_reply_leaves_the_theatres_published(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n) for n, key in enumerate((*levels.THEATRE_IDS, *levels.STATE_IDS))}
    good = {"theatres": {key: {"level": 4, "criterion": "Strikes", "refs": [r["id"] for r in evidence[key]]} for key in levels.THEATRE_IDS}}
    model = Mock()
    model.complete.side_effect = lambda prompt, **kw: ("{}" if "## SA" in prompt else json.dumps(good), "test")
    held = {"SA": {"level": 5, "assessedAt": risk.iso(NOW)}}
    snap = {"updated": risk.iso(NOW), "levelsMethod": levels.METHOD, "theatres": {k: {"level": 3} for k in levels.THEATRE_IDS}, "states": held}
    out = risk.regional(snap, evidence, model, NOW, {})
    assert out["states"] == held and out["theatres"]["iran"]["level"] == 4 and out["theatres"]["gulf"]["level"] == 5


def test_a_new_scale_drops_the_old_country_holds(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n) for n, key in enumerate((*levels.THEATRE_IDS, *levels.STATE_IDS))}
    good = {"theatres": {key: {"level": 4, "criterion": "Strikes", "refs": [r["id"] for r in bucket]} for key, bucket in evidence.items()}}
    model = Mock()
    model.complete.return_value = json.dumps(good), "test"
    held = {"SA": {"level": 5, "lastMet": {"5": risk.iso(NOW)}, "prev": 4, "changedAt": risk.iso(NOW)}}
    snap = {"updated": risk.iso(NOW), "levelsMethod": 1, "theatres": {k: {"level": 5, "lastMet": {"5": risk.iso(NOW)}} for k in levels.THEATRE_IDS}, "states": held}
    out = risk.regional(snap, evidence, model, NOW, {})
    assert out["states"]["SA"]["level"] == 4 and "prev" not in out["states"]["SA"] and out["theatres"]["gulf"]["level"] == 4


def test_a_restricted_hormuz_sets_a_minimum_for_the_gulf_states(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    out = review(quiet=("AE", "YE"), silent=(), ladder="Restricted")
    assert out["AE"]["level"] == 3 and out["AE"]["refs"] == []
    assert out["AE"]["line"].startswith("No material incident") and "is restricted" in out["AE"]["line"]
    assert out["YE"]["level"] == 1 and out["SA"]["level"] == 5   # Yemen is not behind Hormuz; a higher rating stands
    assert "QA" not in review(skip=("QA",), ladder="Restricted")   # unread is not rated at the minimum either


def test_a_held_country_says_so_and_never_repeats_an_old_strait_line(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    old = {"SA": {"level": 5, "own": 5, "lastMet": {"5": risk.iso(NOW - timedelta(days=2))}, "refs": [{"url": "u"}], "line": "old"},
           "AE": {"level": 3, "own": 1, "lastMet": {}, "refs": [], "reasons": ["chokepoint floor 3"], "line": "is restricted, which sets this minimum."}}
    out = review(old, quiet=("SA", "AE"), ladder="Open")
    assert out["SA"]["level"] == 5 and out["SA"]["line"].startswith("Held at 5 on incidents up to") and out["SA"]["refs"] == [{"url": "u"}]
    assert (out["AE"]["level"], out["AE"]["prev"], out["AE"]["line"]) == (1, 3, risk.levels.QUIET)


def test_calm_cannot_rest_on_a_report_of_harm(monkeypatch):
    monkeypatch.setattr(risk, "check_lines", lambda *args: None)
    evidence = {key: rows(key, 1 + 10 * n, 4) for n, key in enumerate(levels.STATE_IDS)}
    reply = {key: {"level": 5, "criterion": "Strikes on most days", "refs": [r["id"] for r in evidence[key]]} for key in levels.STATE_IDS}
    reply["BH"] = {"level": 1, "criterion": "Nothing happened", "refs": [r["id"] for r in evidence["BH"]]}
    model = Mock()
    model.complete.return_value = json.dumps({"theatres": reply}), "test"
    out = risk.state_levels({}, evidence, model, NOW, [], {}, {"chokepoints": {"hormuz": {"ladder": "Open"}}})
    assert (out["BH"]["level"], out["BH"]["line"]) == (2, "Reuters: Missile strike in BH") and out["KW"]["level"] == 5, "a report of harm is an incident, not calm"
    model.complete.return_value = json.dumps({"theatres": reply}), "test"
    prior = {"BH": {"level": 3, "own": 1, "assessedAt": risk.iso(NOW - timedelta(days=1)), "lastMet": {}}}
    for n, row in enumerate(evidence["BH"]):
        row.update(label="state") if n else row.update(title="Bahrain Bourse index closes marginally lower", severity=3)
    out = risk.state_levels(prior, evidence, model, NOW, [], {}, {"chokepoints": {"hormuz": {"ladder": "Open"}}})
    assert "BH" not in out, "nor is an older calm kept in the face of it, when only weak sources tell of it"
    for row in evidence["BH"]:
        row.update(title="Bahrain Bourse index closes marginally lower", severity=3, label="global")
    out = risk.state_levels(prior, evidence, model, NOW, [], {}, {"chokepoints": {"hormuz": {"ladder": "Open"}}})
    assert out["BH"]["level"] == 1, "a routine story does not stand in its way"
    for row in evidence["BH"]:
        row.update(title="Bahrain's cabinet renews condemnation of Iran over tanker attack", severity=4)
    assert risk.state_levels(prior, evidence, model, NOW, [], {}, {"chokepoints": {"hormuz": {"ladder": "Open"}}})["BH"]["level"] == 1, "nor do words on an attack elsewhere"
    evidence["BH"] = [dict(evidence["BH"][0], grade="C3", label="regional")]
    reply["BH"]["refs"] = [evidence["BH"][0]["id"]]
    model.complete.return_value = json.dumps({"theatres": reply}), "test"
    calm = risk.state_levels({}, evidence, model, NOW, [], {}, {"chokepoints": {"hormuz": {"ladder": "Open"}}})["BH"]
    assert (calm["level"], calm["reasons"]) == (1, ["criterion 1 met"]), "and that nothing happened needs no second source"


def test_a_restricted_hormuz_is_a_minimum_for_iran_too():
    snap = {"chokepoints": {"hormuz": {"ladder": "Restricted"}, "babelmandeb": {"ladder": "Conditional"}, "suez": {"ladder": "Open"}}}
    assert {k: levels.chokepoint_floor(k, snap) for k in ("hormuz", "iran", "redsea", "sudan")} == {"hormuz": 4, "iran": 4, "redsea": 3, "sudan": 0}


def test_a_maritime_notice_is_not_credited_to_itself_twice():
    row = {"publisher": "UKMTO", "title": "UKMTO #281 · Attack · Gulf of Oman", "publishedAt": risk.iso(NOW), "grade": "A1", "label": "official"}
    assert risk.newest([row]) == row["title"]
    assert risk.newest([{**row, "publisher": "Reuters", "title": "Tanker hit off Oman"}]) == "Reuters: Tanker hit off Oman"
