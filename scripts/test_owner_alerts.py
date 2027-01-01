import json
from copy import deepcopy
from datetime import datetime, timezone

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
            "kpis": [{"id": "strikes", "value": "33", "asOf": "2027-01-02", "source": "UKMTO"}]}
    return {"cols": {"snapshot": [["latest", snap]], "alerts": [["config", {"rules": deepcopy(RULES)}]], "profiles": [],
                     "scenarios": [["iran", {"cases": [{"id": "esc", "prob": 34}]}]],
                     "scorecards": [["latest", {"countries": [{"id": "EG", "fx": 8}]}]]}}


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
    assert sent(desk(sudan=4)) == ["**Sudan: risk level 4, up from 3.** sudan line [See it on the site](" + alerts.SITE + "#theatres/sudan)"]
    high, _ = alerts.compare(SEEN, desk(sudan=5), prices(), NOW)
    assert sent(desk(sudan=4), seen=high) == [] and sent(desk(libya=2)) == []


def test_a_country_speaks_for_the_theatre_that_follows_it():
    lines = sent(desk(SA=4, gulf=4, drivers=["SA"]))
    assert len(lines) == 1 and "Saudi Arabia" in lines[0] and "#overview/saudi-arabia" in lines[0]
    assert "The Gulf states" in sent(desk(gulf=4))[0]


def test_a_country_that_drops_out_is_compared_with_its_last_level():
    seen, _ = alerts.compare(SEEN, desk(QA=0), prices(), NOW)
    assert seen["levels"]["QA"] == 3 and "Qatar: risk level 4" in sent(desk(QA=4), seen=seen)[0]


def test_a_new_scale_starts_afresh():
    doc = desk(sudan=5)
    snap(doc)["levelsMethod"] = 7
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines == [] and seen["levels"]["sudan"] == 5 and seen["method"] == 7


def test_a_strait_is_sent_in_either_direction():
    doc = desk()
    snap(doc)["chokepoints"]["hormuz"]["ladder"] = "Closed"
    snap(doc)["chokepoints"].pop("suez")
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines[0].startswith("**The Strait of Hormuz: now closed, was restricted.** 17 ships") and seen["straits"]["suez"] == "Open"
    assert "now restricted, was closed" in sent(desk(), seen=seen)[0]


def test_each_shared_rule_is_sent_once_when_it_is_crossed():
    doc = desk(sudan=5, iran=5, hormuz=5, redsea=5)
    doc["cols"]["scenarios"][0][1]["cases"][0]["prob"] = 35
    doc["cols"]["scorecards"][0][1]["countries"][0]["fx"] = 9
    snap(doc)["kpis"][0]["value"] = "41"
    seen, lines = alerts.compare(SEEN, doc, prices(106.25), NOW)
    text = "\n".join(lines)
    for words in ("Brent above $105: closed at $106.25 on 2027-01-01.** Oil is dear.", "35%: now 35%", "9 or more: now 9 of 10", "above 40: now 41, UKMTO",
                  "level 5: now the Strait of Hormuz, Iran, Yemen and the Red Sea, Sudan"):
        assert words in text
    assert alerts.compare(seen, doc, prices(106.25), NOW)[1] == []


def test_an_old_reading_neither_crosses_nor_clears_a_rule():
    seen, lines = alerts.compare(SEEN, desk(), prices(110, "2026-12-20"), NOW)
    assert lines == [] and seen["rules"]["brent105"] == [105, False]


def test_a_rule_with_a_new_value_only_takes_note():
    doc = desk()
    doc["cols"]["alerts"][0][1]["rules"][4]["value"] = 20
    seen, lines = alerts.compare(SEEN, doc, prices(), NOW)
    assert lines == [] and seen["rules"]["strikes20"] == [20, True]
    doc["cols"]["alerts"][0][1]["rules"].pop()
    assert "strikes20" not in alerts.compare(seen, doc, prices(), NOW)[0]["rules"]


@pytest.mark.parametrize("raw,clean", [("@someone see <b>this</b> [x](https://evil.example) #12", "at someone see bthis/b x(https evil.example) no. 12"),
                                       ("Brent is at $105 \n\n today", "Brent is at $105 today"), (None, "")])
def test_text_from_the_data_cannot_mention_or_link(raw, clean):
    assert alerts.plain(raw) == clean


def test_the_state_survives_the_issue_and_a_broken_one_starts_again(tmp_path):
    for name, doc in (("desk", desk(sudan=4)), ("commodities", prices())):
        (tmp_path / f"{name}.json").write_text(json.dumps(doc))
    files = [tmp_path / n for n in ("previous", "body", "comment")]
    files[0].write_text(f"{alerts.BODY}\n<!-- seen {json.dumps(SEEN)} -->\n")
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[2].read_text().startswith("**Sudan: risk level 4") and "—" not in files[1].read_text()
    files[0].write_text(files[1].read_text())
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[2].read_text() == ""
    files[0].write_text("<!-- seen {broken} -->")
    alerts.main(*files, data=tmp_path, now=NOW)
    assert files[2].read_text() == "" and '"sudan": 4' in files[1].read_text()
