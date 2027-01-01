import json
from datetime import datetime, timedelta, timezone

import pytest

import story_context as sc

NOW = datetime(2026, 12, 31, 12, tzinfo=timezone.utc)


@pytest.fixture
def data(tmp_path):
    write = lambda name, value: (tmp_path / f"{name}.json").write_text(json.dumps(value))
    write("portwatch", {"through": "2026-12-27", "crossings": {"through": "2026-12-30", "current": 198, "prior": 162, "url": "https://t.test/"},
                        "rows": [{"name": "Strait of Hormuz", "current": 17, "usual": 599, "usualYear": 2025}, {"name": "Bab el-Mandeb Strait", "current": 191, "usual": 518, "usualYear": 2023}],
                        "ports": {"through": "2026-12-25", "year": 2025, "rows": [{"name": "Ras Laffan", "current": 2, "usual": 33}, {"name": "Hamad", "current": 12, "usual": 23}, {"name": "Dammam", "current": 12, "usual": 39}]}})
    write("hormuz-exposure", {"year": 2025, "source": {"publisher": "IEA", "url": "https://iea.test/"}, "countries": [
        {"id": "QA", "name": "Qatar", "total": 1.43, "bypass": "It relies on the strait.", "lng": "About 93% of its LNG exports cross the strait, with no other route."},
        {"id": "SA", "name": "Saudi Arabia", "total": 6.23, "bypass": "The pipeline takes 5 mb/d by design, 7 mb/d reported but untested for long, about 3 to 5 mb/d spare."}]})
    write("desk", {"cols": {"scenarios": [["iran", {"asOf": "31 Dec 2026", "cases": [{"id": "esc", "name": "Renewed full-scale war", "prob": 37,
          "threshold": "Several consecutive days of US strikes, or Iranian strikes on GCC soil."}],
          "indicators": [{"name": "Tankers struck in Hormuz (month to date)", "current": "UKMTO published 32 reports of attacks in the 30 days to 31 Dec.",
                          "source": "https://ukmto.test/", "asOf": "2026-12-31"}]}]]}})
    return tmp_path


def event(title, theatre="hormuz", countries=(), **more):
    return {"key": title, "title": title, "theatre": theatre, "countries": list(countries), **more}


def line(data, *events, now=NOW):
    feed = {"events": list(events), "items": []}
    sc.attach(feed, sc.build(data, now))
    notes = [e.get("note") for e in feed["events"]]
    return notes[0] if len(notes) == 1 else notes


def test_a_story_gets_the_figure_its_own_reports_do_not_give(data):
    note = line(data, event("Petronet renews force majeure as Qatar LNG supplies uncertain", "gulf", ["QA"]))
    assert note == {"kind": "context", "id": "exposed-lng-QA", "text": "About 93% of Qatar's LNG exports went through Hormuz before the war, with no other route.",
                    "source": "IEA", "url": "https://iea.test/"}
    assert line(data, event("Fire on a tanker at Ras Laffan", "gulf", ["QA"]))["text"] == \
        "Ras Laffan port took 2 ship calls in the week to 25 December, against a usual 33 in 2025."
    assert line(data, event("Saudi oil exports slip", "gulf", ["SA"]))["text"].endswith("before the war. The pipeline takes 5 million barrels a day by design.")


def test_a_story_with_no_fitting_line_gets_none(data):
    assert line(data, event("Fed holds rates", "global")) is None
    assert line(data, event("Qatar wins the Gulf Cup", "gulf", ["QA"])) is None
    for title in ("Emir's envoy Hamad Al Thani arrives in Tehran", "Dammam court jails three", "Gas leak in a Doha kitchen injures four"):
        assert line(data, event(title, "gulf", ["QA", "SA"])) is None, title
    assert line(data, event("Ship hijacked in the Somali Basin")) is None
    assert line(data, event("Strike in Hormuz: tanker hit", evidence={"status": "disputed"})) is None


def test_a_count_in_the_headline_is_not_set_beside_another_count_of_the_same_thing(data):
    assert line(data, event("Tanker struck in Hormuz"))["id"] == "hormuz-attacks"
    assert line(data, event("Maritime centre counts 22 ships struck in Hormuz"))["id"] == "transits-hormuz"


def test_stories_share_a_line_only_when_nothing_else_fits(data):
    ids = [n and n["id"] for n in line(data, *(event(f"Tanker struck in Hormuz, day {w}") for w in "abcdefgh"))]
    assert ids == ["hormuz-attacks", "transits-hormuz", "hormuz-attacks", "hormuz-attacks", "transits-hormuz", "transits-hormuz", None, None]


def test_scenario_odds_go_when_the_scenario_page_calls_them_stale(data):
    story = event("US strikes on Iran resume", "iran", ["US", "IR"])
    assert "37% (31 December)" in line(data, story)["text"]
    assert line(data, event("US strikes on Iran resume", "iran", ["US", "IR"]), now=NOW + timedelta(days=3)) is None


def test_an_old_count_is_not_used_and_a_broken_file_stops_nothing(data):
    assert line(data, event("Tanker struck in Hormuz"), now=NOW + timedelta(days=30)) is None
    (data / "portwatch.json").write_text("{")
    (data / "desk.json").write_text('{"cols": {"scenarios": [["iran", {}]]}}')
    assert line(data, event("Qatar LNG supplies uncertain", "gulf", ["QA"]))


def test_what_a_model_wrote_comes_down_and_an_editors_line_stays(data):
    feed = {"events": [event("Fed holds rates", "global", note={"kind": "ai", "why": "Could heighten risk."})],
            "items": [{"why": "Could heighten risk.", "whyBy": "ai", "auto": True}, {"why": "Reviewed", "whyBy": "desk"}]}
    assert sc.attach(feed, sc.build(data, NOW)) == 0
    assert "note" not in feed["events"][0] and [r.get("why") for r in feed["items"]] == [None, "Reviewed"]


def test_a_held_feed_gets_no_lines(data):
    for flags in ({"curatedOnly": True}, {"coverage": {"servedStale": True}}):
        assert sc.attach({"events": [event("Tanker struck in Hormuz")], **flags}, sc.build(data, NOW)) == 0


def test_the_job_writes_the_feed_and_its_index(data):
    path = data / "feed.json"
    path.write_text(json.dumps({"events": [event("Qatar LNG supplies uncertain", "gulf", ["QA"])], "items": []}))
    assert sc.main(["--feed", str(path)]) == 0
    assert json.loads(path.read_text())["events"][0]["note"]["kind"] == "context"
    path.write_text("[]")
    assert sc.main(["--feed", str(path)]) == 0


def test_every_line_from_the_published_data_fits_the_page_and_names_its_source():
    lines = sc.build(sc.Path(sc.__file__).resolve().parents[1] / "data", datetime.now(timezone.utc))
    assert len({row["id"] for row in lines}) == len(lines) >= 10
    for row in lines:
        assert 30 <= len(row["text"]) <= 420 and row["source"] and row["url"].startswith(("https://", "#scenarios/")), row
        assert not any(bit in row["text"] for bit in ("None", "nan", "  ", "..", "<")), row
        assert not row["text"].startswith(("Its ", "It ", "They ", "Aqaba is its")), row   # the line stands alone, so it names its subject
