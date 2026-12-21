import fetch_feeds as F


def test_widening_preserves_the_briefing_and_picks_up_thin_coverage():
    rows = [dict(key=i, theatre="levant", tag="Conflict", evidence={}, size=1) for i in range(250)]
    rows[200]["theatre"] = "maghreb"
    rows[201]["tag"] = "Sanctions"
    rows[202]["evidence"]["official"] = True
    rows[203]["primaryRecords"] = [{"url": "https://example.org"}]
    rows[204]["size"] = 3
    selected = F.select_events(rows, F.MAX_EVENTS)
    assert len(selected) == F.MAX_EVENTS
    assert selected[:60] == rows[:60]
    assert selected[-5:] == rows[200:205]
    assert F.select_events(rows, 5) == rows[:5]
    assert F.select_events(rows, 61) == rows[:60] + [rows[200]]


def test_road_casualties_do_not_trigger_a_gulf_conflict_alert():
    for title in ("12 dead, 31 injured in Sharjah bus-truck collision on Emirates Road",
                  "Twelve killed after lorry hits bus on highway in UAE's Sharjah"):
        assert F.report_tag(title, "") == "Humanitarian"
        assert F.severity_of(title) <= 3
    assert not F.road_incident("Drone attack on Riyadh causes bus crash")
