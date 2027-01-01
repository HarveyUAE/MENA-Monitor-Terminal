import json
from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

import owner_alerts as alerts

NOW = datetime(2027, 1, 2, 9, tzinfo=timezone.utc)
RULES = [{"id": "brent105", "label": "Brent above $105", "metric": "kpi:brent", "op": ">", "value": 105, "meaning": "Oil is dear."},
         {"id": "esc35", "label": "Escalation probability at or above 35%", "metric": "scen:esc", "op": ">=", "value": 35},
         {"id": "egfx8", "label": "Egypt FX score at 9 or more", "metric": "score:EG:fx", "op": ">=", "value": 9},
         {"id": "lvl5", "label": "More than three theatres at level 5", "metric": "theatre:count5", "op": ">", "value": 3},
         {"id": "strikes20", "label": "Attack reports above 40", "metric": "kpi:strikes", "op": ">", "value": 40}]


def desk(**level):
    theatres = {key: {"level": level.get(key, 3), "line": f"{key} line", "drivers": level.get("drivers", []) if key == "gulf" else []} for key in alerts.THEATRES}
    states = {key: {"level": level.get(key, 3), "line": f"{key} line"} for key in alerts.STATES if level.get(key, 3)}
    snap = {"levelsMethod": 6, "theatres": theatres, "states": states,
            "chokepoints": {"hormuz": {"ladder": "Restricted", "figure": "17 ships"}, "suez": {"ladder": "Open"}},
            "kpis": [{"id": "strikes", "value": "33", "asOf": "2027-01-02", "source": "UKMTO", "unit": "attack reports/30 days"}]}
    return {"cols": {"snapshot": [["latest", snap]], "alerts": [["config", {"rules": deepcopy(RULES)}]], "profiles": [],
                     "scenarios": [["iran", {"asOf": "1 Jan 2027", "cases": [{"id": "esc", "name": "Renewed full-scale war", "prob": 34}, {"id": "base", "prob": 66}]}]],
                     "scorecards": [["latest", {"asOf": "2026-12-29T12:31:14Z", "countries": [{"id": "EG", "fx": 8}]}]]}}


def snap(doc):
    return doc["cols"]["snapshot"][0][1]


def prices(value=95.2, day="2027-01-01"):
    return {"series": [{"id": "brent", "observations": [["2026-12-31", 90], [day, value]]}]}


SEEN, FIRST = alerts.compare({}, desk(), prices(), NOW)


def sent(doc, price=None, seen=SEEN):
    return alerts.compare(seen, doc, price or prices(), NOW)[1]


def test_the_first_run_and_an_unchanged_one_send_nothing():
    assert FIRST == [] and sent(desk()) == []
    assert SEEN["levels"]["sudan"] == 3 and SEEN["rules"]["brent105"] == [105, False] and SEEN["straits"]["hormuz"] == "Restricted"


def test_only_a_rise_to_4_or_5_is_sent():
    assert sent(desk(sudan=4)) == ["**Sudan: risk level 4 of 5 (high), up from 3.** sudan line [See it on the site](" + alerts.SITE + "#theatres/sudan)"]
    high, _ = alerts.compare(SEEN, desk(sudan=5), prices(), NOW)
    assert sent(desk(sudan=4), seen=high) == [] and sent(desk(libya=2)) == []


def test_a_country_speaks_for_the_theatre_that_follows_it():
    lines = sent(desk(SA=4, gulf=4, drivers=["SA"]))
    assert len(lines) == 1 and "Saudi Arabia" in lines[0] and "#overview/saudi-arabia" in lines[0]
    assert "The Gulf states" in sent(desk(gulf=4))[0]


def test_a_country_that_drops_out_is_compared_with_its_last_level():
    seen, _ = alerts.compare(SEEN, desk(QA=0), prices(), NOW)
    assert seen["levels"]["QA"] == 3 and "Qatar: risk level 4 of 5 (high), up from 3" in sent(desk(QA=4), seen=seen)[0]


def test_a_country_first_rated_high_is_sent():
    seen, _ = alerts.compare({}, desk(QA=0), prices(), NOW)
    assert "**Qatar: risk level 5 of 5 (active conflict), not rated before.**" in sent(desk(QA=5), seen=seen)[0]
    assert sent(desk(QA=3), seen=seen) == []


def test_a_new_scale_starts_afresh():
    doc = desk(sudan=5)
    snap(doc)["levelsMethod"] = 7
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines == [] and seen["levels"]["sudan"] == 5 and seen["method"] == 7


def test_a_new_scale_settles_for_a_day_and_crosses_no_count():
    doc, later = desk(sudan=5, iran=5, hormuz=5, redsea=5), desk(sudan=5, iran=5, hormuz=5, redsea=5, libya=5)
    for d in (doc, later):
        snap(d).update(levelsMethod=7, levelsMethodAt="2027-01-02T03:00:00Z")
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines == [] and seen["rules"]["lvl5"] == [3, True]
    assert alerts.compare(seen, later, prices(), NOW)[1] == []
    assert "Libya" in alerts.compare(seen, later, prices(), NOW + timedelta(hours=19))[1][0]
    three = desk(sudan=5, iran=5, hormuz=5)
    snap(three).update(levelsMethod=7, levelsMethodAt="2027-01-02T03:00:00Z")
    kept, _ = alerts.compare(SEEN, three, prices(), NOW)
    assert alerts.compare(kept, doc, prices(), NOW)[1] == [], "nor does the count within that day"


def test_a_theatre_without_a_level_pauses_the_count():
    high, _ = alerts.compare(SEEN, desk(sudan=5, iran=5, hormuz=5, redsea=5), prices(), NOW)
    gap = desk(sudan=5, iran=5, hormuz=5, redsea=0)
    seen, _ = alerts.compare(high, gap, prices(), NOW)
    assert seen["rules"]["lvl5"] == [3, True] and seen["levels"]["redsea"] == 5


def test_a_strait_is_sent_in_either_direction():
    doc = desk()
    snap(doc)["chokepoints"]["hormuz"]["ladder"] = "Closed"
    snap(doc)["chokepoints"].pop("suez")
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines[0].startswith("**The Strait of Hormuz: now closed, was restricted.** 17 ships") and seen["straits"]["suez"] == "Open"
    assert "now restricted, was closed" in sent(desk(), seen=seen)[0]


def test_each_shared_rule_is_sent_once_when_it_is_crossed():
    doc = desk(sudan=5, iran=5, hormuz=5, redsea=5)
    doc["cols"]["scenarios"][0][1]["cases"] = [{"id": "esc", "name": "Renewed full-scale war", "prob": 35}, {"id": "base", "prob": 65}]
    doc["cols"]["scorecards"][0][1]["countries"][0]["fx"] = 9
    snap(doc)["kpis"][0]["value"] = "41"
    seen, lines = alerts.compare(SEEN, doc, prices(106.25), NOW)
    text = "\n".join(lines)
    for words in ("Brent above $105: closed at $106.25 on 1 Jan.** Oil is dear.", "Renewed full-scale war at or above 35%: now 35%", "9 or more: now 9 of 10", "above 40: now 41, UKMTO",
                  "level 5: now the Strait of Hormuz, Iran, Yemen and the Red Sea, Sudan"):
        assert words in text
    assert alerts.compare(seen, doc, prices(106.25), NOW)[1] == []


def test_an_old_reading_neither_crosses_nor_clears_a_rule():
    doc = desk()
    snap(doc)["kpis"][0].update(value="45", unit="named ships")
    doc["cols"]["scenarios"][0][1]["cases"] = [{"id": "esc", "prob": 40}, {"id": "base", "prob": 50}]   # adds up to 90
    doc["cols"]["scorecards"][0][1].update(asOf="2026-12-01T00:00:00Z", countries=[{"id": "EG", "fx": 10}])
    seen, lines = alerts.compare(SEEN, doc, prices(110, "2026-12-20"), NOW)
    assert lines == [] and seen["rules"] == SEEN["rules"]
    doc["cols"]["scorecards"][0][1].update(asOf="2027-01-01T00:00:00Z", countries=[{"id": "EG", "fx": 10, "dimensionEvidence": {"fx": {"status": "withdrawn"}}}])
    snap(doc)["kpis"][0].update(value="45+", unit="attack reports/30 days")
    assert alerts.compare(SEEN, doc, prices(), NOW)[1] == []
    doc["cols"]["scorecards"][0][1]["countries"] = [{"id": "EG", "fx": 10, "why": {"fx": "Source withdrawn pending review."}}]
    assert alerts.compare(SEEN, doc, prices(), NOW)[1] == []


def test_a_rule_with_a_new_value_only_takes_note():
    doc = desk()
    doc["cols"]["alerts"][0][1]["rules"][4]["value"] = 20
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines == [] and seen["rules"]["strikes20"] == [20, True]
    doc["cols"]["alerts"][0][1]["rules"].pop()
    assert "strikes20" not in alerts.compare(seen, doc, prices(), NOW)[0]["rules"]


@pytest.mark.parametrize("raw,clean", [("@someone see <b>this</b> [x](https://evil.example) #12", "at someone see bthis/b x(https evil.example) no. 12"),
                                       ("HTTPS://evil.example WWW.evil.example &commat;name S&P", "HTTPS evil.example evil.example &amp;commat;name S&amp;P"),
                                       ("Brent is at $105 \n\n today", "Brent is at $105 today"), (None, "")])
def test_text_from_the_data_cannot_mention_or_link(raw, clean):
    assert alerts.plain(raw) == clean


def test_the_state_survives_the_issue_and_a_broken_one_starts_again(tmp_path):
    for name, doc in (("desk", desk(sudan=4)), ("commodities", prices())):
        (tmp_path / f"{name}.json").write_text(json.dumps(doc))
    files = [tmp_path / n for n in ("previous", "body", "comment")]
    files[0].write_text(f"{alerts.BODY}\n<!-- seen {json.dumps(SEEN)} -->\n")
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[2].read_text().startswith("**Sudan: risk level 4 of 5") and "—" not in files[1].read_text()
    files[0].write_text(files[1].read_text())
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[2].read_text() == ""
    files[0].write_text("<!-- seen {broken} -->")
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[2].read_text() == "" and '"sudan": 4' in files[1].read_text()
    known = files[1].read_text()
    files[0].write_text(known)
    (tmp_path / "desk.json").write_text(json.dumps({"cols": {"snapshot": []}}))
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[1].read_text() == known and files[2].read_text() == "", "data that cannot be read whole changes nothing"


def test_the_result_of_the_filter_trial_is_sent_once(tmp_path):
    for name, doc in (("desk", desk()), ("commodities", prices())):
        (tmp_path / f"{name}.json").write_text(json.dumps(doc))
    files = [tmp_path / n for n in ("previous", "body", "comment")]
    review = {"at": "2027-01-06T20:52:00+00:00", "on": True, "broughtBack": 90, "agreed": 86, "aDay": 12.5}

    def run(seen=None):
        if seen is not None:
            files[0].write_text(f"{alerts.BODY}\n<!-- seen {json.dumps(seen)} -->\n")
        alerts.main(*files, data=tmp_path, now=NOW)
        files[0].write_text(files[1].read_text())
        return files[2].read_text()
    assert run(SEEN) == ""                                      # there is no review yet
    (tmp_path / "filter-review.json").write_text(json.dumps(review))
    line = run()
    assert "two AI readers now bring back" in line and "wanted 90 dropped reports back, and a third agreed on 86. About 12.5 a day" in line and run() == ""
    (tmp_path / "filter-review.json").write_text("{")
    assert run() == ""                                          # a damaged file is not news, and neither is its return
    (tmp_path / "filter-review.json").write_text(json.dumps(review))
    assert run() == ""
    (tmp_path / "filter-review.json").write_text(json.dumps({**review, "at": "2027-02-01T00:00:00+00:00", "on": False}))
    assert "the rules stay as they are" in run() and run({}) == ""
