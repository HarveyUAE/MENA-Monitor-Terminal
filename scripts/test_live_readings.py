from datetime import datetime, timedelta, timezone

import live_readings as l
import refresh_risk

NOW = datetime(2026, 12, 30, 20, tzinfo=timezone.utc)


def at(days):
    return (NOW - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")


def archive(*rows, oldest=29.5):
    return {"events": [{"title": "Older report", "publishedAt": at(oldest)}, *({"title": t, "publishedAt": at(d)} for t, d in rows)]}


READ = {"sources": {"ukmto": {"lastSuccessAt": at(0.1)}}}


def prices(name, values):
    return {"series": [{"id": name, "sourceUrl": "https://example.com/", "observations":
            [[(NOW - timedelta(days=len(values) - i)).date().isoformat(), v] for i, v in enumerate(values)]}]}


def scenario(asset="Asian LNG (JKM)", lead=57):
    return {"id": "iran", "cases": [{"id": "base", "prob": lead}, {"id": "esc", "prob": 97 - lead}, {"id": "settle", "prob": 3}],
            "ranges": {"note": "x", "rows": [{"asset": asset, "base": [24, 32], "esc": [38, 55], "settle": [14, 20], "now": 28.4}]}}


def test_attacks_are_counted_once_and_only_near_hormuz():
    rows = archive(("UKMTO #281 · Attack · Gulf of Oman", 0.4), ("UKMTO #281 · Attack · Gulf of Oman", 0.5), ("UKMTO #279 · Attack · Strait of Hormuz", 1),
                   ("UKMTO #280 · Attack · Southern Red Sea", 1), ("UKMTO #263 · Advisory · Gulf of Oman", 8), ("UKMTO #229 · Attack · Strait of Hormuz", 31))
    assert l.attack_count(rows, READ, NOW) == 2


def test_no_count_when_the_notices_were_not_read_or_the_archive_is_short():
    rows = ("UKMTO #281 · Attack · Gulf of Oman", 1)
    assert l.attack_count(archive(rows), {"sources": {"ukmto": {"lastSuccessAt": at(2)}}}, NOW) is None
    assert l.attack_count(archive(rows, oldest=20), READ, NOW) is None


def test_the_tile_and_the_rule_share_one_unit():
    old = {"id": "strikes", "value": "15", "unit": "named ships", "note": "x", "tone": "bad", "spark": [["2026-12-14", 15]]}
    snap = {"kpis": [old]}
    doc = {"cols": {"snapshot": [["latest", snap]], "alerts": [["config", {"rules": [{"id": "strikes20", "label": "old"}, {"id": "mine"}]}]]}}
    l.refresh(doc, archive(("UKMTO #281 · Attack · Gulf of Oman", 1)), READ, {}, NOW)
    assert (old["value"], old["unit"], old["spark"]) == ("1", l.UNIT, [["2026-12-30", 1]])
    assert [r["id"] for r in doc["cols"]["alerts"][0][1]["rules"]] == ["strikes20", "mine"]
    rule = doc["cols"]["alerts"][0][1]["rules"][0]
    assert rule["value"] == 40 and all("40" in rule[key] for key in ("label", "meaning"))
    l.refresh(doc, archive(("UKMTO #281 · Attack · Gulf of Oman", 1), ("UKMTO #282 · Attack · Gulf of Oman", 0)), READ, {}, NOW + timedelta(hours=1))
    assert old["spark"] == [["2026-12-30", 2]]


def test_ranges_follow_a_price_that_stayed_outside_and_then_rest():
    scen = scenario()
    assert l.set_ranges(scen, prices("jkm", [21.0] * 11 + [20.45]), NOW) == ["Asian LNG (JKM)"]
    row = scen["ranges"]["rows"][0]
    assert (row["base"], row["esc"], row["settle"], row["now"]) == ([17, 24], [27, 40], [10, 14], 20.45)
    assert "30 Dec" in scen["ranges"]["note"]
    assert l.set_ranges(scen, prices("jkm", [21.0] * 12), NOW) == []


def test_ranges_come_back_with_the_price():
    scen = scenario()
    l.set_ranges(scen, prices("jkm", [20.45] * 12), NOW)
    assert l.set_ranges(scen, prices("jkm", [23.9] * 12), NOW) == []
    assert l.set_ranges(scen, prices("jkm", [27.0] * 12), NOW) == ["Asian LNG (JKM)"]
    row = scen["ranges"]["rows"][0]
    assert (row["base"], row["esc"], row["settle"]) == ([24, 32], [38, 55], [14, 20]) and "rebasedAt" not in row
    assert l.set_ranges(scen, prices("jkm", [40.0] * 12), NOW) == []
    jump = scenario()
    l.set_ranges(jump, prices("jkm", [20.45] * 12), NOW)
    l.set_ranges(jump, prices("jkm", [45.0] * 12), NOW)
    assert jump["ranges"]["rows"][0]["esc"] == [38, 55], "a jump past the first range brings it back too"


def test_ranges_stay_while_the_price_is_new_or_another_case_leads():
    assert l.set_ranges(scenario(), prices("jkm", [26.0] * 8 + [20.0] * 4), NOW) == []
    assert l.set_ranges(scenario(lead=30), prices("jkm", [60.0] * 12), NOW) == []
    assert l.set_ranges(scenario(), {}, NOW) == []
    assert l.set_ranges(scenario(), prices("jkm", [60.0] * 12), NOW) == [], "at the price of the escalation case"
    assert l.set_ranges(scenario(), prices("jkm", [34.0] * 12), NOW) == [], "on the way there"
    odd = scenario()
    odd["ranges"]["rows"][0]["now"] = "28.4"
    assert l.set_ranges(odd, prices("jkm", [20.0] * 12), NOW) == []


def test_price_indicators_show_the_price():
    item = {"name": "Brent front-month", "threshold": ">$105 markets pricing wider supply loss; <$85 pricing de-escalation", "current": "No Brent quote"}
    for price, status in ((107.0, "red"), (89.37, "amber"), (80.0, "green")):
        l.set_indicators({"indicators": [item]}, prices("brent", [90.0, price]), None, NOW)
        assert item["status"] == status and f"${price:.2f}" in item["current"]
    old = dict(item, current="kept")
    l.set_indicators({"indicators": [old]}, {"series": [{"id": "brent", "observations": [["2026-12-01", 90.0]]}]}, None, NOW)
    assert old["current"] == "kept"


def test_an_indicator_never_reports_on_the_reports():
    assert refresh_risk.NO_READING.search("No Brent quote in 24 December reports; AP noted that prices eased.")
    assert refresh_risk.NO_READING.search("Vortexa transit average is not reported in the 24 December batch.")
    for text in ("No loading halt reported. On 24 Dec, Houthis claimed hits on 3 sites.", "Strikes were noted in Reuters reports on 24 December.", "No convoy has sailed, in several reports."):
        assert not refresh_risk.NO_READING.search(text)
