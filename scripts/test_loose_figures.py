"""The one rule for figures in AI text: each has to be stated by the reports the line cites."""
import time

import pytest

from ai_drafts import grounded_point, loose_figures, valid_assessment, valid_implications

REPORT = {"title": "Tanker fire on 23 December kills 4 crew", "note": "", "publisher": "Reuters", "publishedAt": "2026-12-23T10:00:00Z"}
EVIDENCE = REPORT["title"]


@pytest.mark.parametrize("line", [
    "The fire on 23 December killed 4 crew.",
    "The fire killed four crew on 22 December.",          # the day before publication is supported
    "The two sides blamed each other.",                    # not a count of anything reported
])
def test_supported(line):
    assert loose_figures(line, EVIDENCE, [REPORT]) == []


@pytest.mark.parametrize("line, found", [
    ("The fire killed 23 crew.", ["23"]),                  # the date must not lend its digits
    ("The fire killed 23, 23 December.", ["23"]),
    ("Seven crew died.", ["Seven crew"]),
    ("Three oil tankers burned.", ["Three oil tankers"]),
    ("Twenty-three sailors died.", ["Twenty-three sailors"]),
    ("Traffic fell 4%.", ["4%"]),                          # four crew are not four percent
    ("Traffic fell four percent.", ["4%"]),
    ("Riyadh approved SAR500 million.", ["500"]),
    ("The fire on 9 December killed 4 crew.", ["9"]),
])
def test_unsupported(line, found):
    assert loose_figures(line, EVIDENCE, [REPORT]) == found


@pytest.mark.parametrize("line, evidence", [
    ("Three crew are missing.", "3 crew missing"),
    ("3 crew are missing.", "Three crew missing"),
    ("Exports fell 3 percent.", "Exports fall 3%"),
    ("Odds are 47% to 49%.", "Odds put at 47-49%"),
    ("Attacks ran from 14 to 20 December 2026.", "Attacks between December 14 and December 20, 2026"),
    ("Strikes on 20, 22 and 23 December.", "Strikes on 20 December, 22 December and 23 December"),
    ("The toll was 2,050.", "toll of 2050"),
    ("Riyadh approved 224 million riyals.", "Cabinet approves SAR224 million"),
    ("Exports fell 25%.", "Exports fell twenty-five percent"),
    ("Growth is put at between 3 and 4%.", "Growth of 3-4 pct"),
    ("Rates rose 3%.", "Rates up 3.0%"),
    ("A fire off Oman killed 4 crew.", "Fire off Oman on December 23, 4 crew killed"),
    ("The strike came on 23 December.", "Strike on Dec. 23"),
    ("The strike came on 23 December 2026.", "Strike dated 2026-12-23"),
    ("Two tankers burned.", "A pair of tankers burned"),
    ("Inflation rose from 3% in 2025 to 5% this year.", "Inflation was 3% in 2025 and is now 5%"),
    ("Output fell by 500,000 to 3% below target.", "Output down 500,000, now 3% under target"),
    ("Odds are 47% to 49%.", "Odds of 47-49%"),
    ("4 people were killed.", "The port closed in March. 4 people were killed"),
    ("The aid is worth 19.7bn riyals.", "Qatar pledges QR19.7bn"),
    ("Exports fell 25%.", "Exports fell twenty five percent"),
    ("The two sides exchanged prisoners.", "Prisoner swap completed"),
    ("The two countries said troops would leave.", "Troops to leave, say Riyadh and Sanaa"),
])
def test_same_figure_written_another_way(line, evidence):
    assert loose_figures(line, evidence) == []


@pytest.mark.parametrize("line, evidence", [
    ("The strike killed 23 crew.", "Strike on Dec. 23 hits tanker"),
    ("The strike killed 23 crew.", "STRIKE ON DEC 23 HITS TANKER"),
    ("The strike killed 23 crew.", "Strike on the 23rd of December hits tanker"),
    ("The strike came on 5 December.", "Brent rose 3.5"),
    ("The strike came on 15 December.", "Strike on 15 November"),
    ("The port shut in December. 23 crew died.", "Port shuts after fire on 23 December"),
    ("The blast killed 2 people.", "Both sides blame each other after blast kills people"),
    ("Exports fell 20%.", "Exports fell twenty-five percent"),
])
def test_a_figure_cannot_borrow_from_another(line, evidence):
    assert loose_figures(line, evidence)


def test_a_year_mentioned_elsewhere_does_not_date_an_event():
    assert loose_figures("The strike came on 23 December 2025.", "Traffic at 4% of 2025 average", [REPORT]) == ["23 December 2025"]
    assert not loose_figures("The strike came on 23 December 2026.", "Tanker hit", [REPORT])


def test_a_publisher_name_is_not_a_figure():
    report = {**REPORT, "publisher": "France 24"}
    assert not loose_figures("France 24 reported that troops were sent.", "Pakistan sends troops", [report])
    assert not loose_figures("Kurdistan24 reported a strike.", "Strike in Erbil", [{**REPORT, "source": "Kurdistan24 (via Google News)"}])
    assert loose_figures("France 24 reported 24 killed.", "Pakistan sends troops", [report]) == ["24"]
    assert loose_figures("The blast killed 24.", "Blast in Erbil", [report]) == ["24"]


def test_two_number_words_side_by_side_are_two_figures():
    assert not loose_figures("Two three-man crews died.", "Two crews of three died in the crash")


def test_weapons_may_be_a_tally():
    assert not loose_figures("It shot down two US drones.", "It shot down an MQ-1 drone. It shot down an MQM-170 drone", [REPORT] * 2)


def test_casualties_are_never_a_tally():
    assert loose_figures("Five sailors were killed.", EVIDENCE, [REPORT] * 5) == ["Five sailors"]


def test_a_long_run_of_numbers_is_quick():
    start = time.monotonic()
    loose_figures("1," * 20000, "1," * 20000)
    assert time.monotonic() - start < 2


def test_report_ids_in_an_implication_are_not_figures():
    event = {"reports": [{**REPORT, "id": "7a350e9a4bc2aeebeb93"}]}
    context = {"scenario": "iran", "indicators": [], "dates": [], "countries": [], "asOf": ""}
    note = lambda text: {"note": {"text": text, "refs": ["7a350e9a4bc2aeebeb93"]}}
    kept = valid_implications(note("The fire killed 4 crew [7a350e9a4bc2aeebeb93]."), event, context)
    assert kept["note"]["text"] == "The fire killed 4 crew."
    assert not valid_implications(note("The fire killed 9 crew [7a350e9a4bc2aeebeb93]."), event, context)
    assert not valid_implications(note("Traffic fell twenty percent."), event, context)


def test_a_worded_count_may_tally_the_cited_reports():
    rows = [REPORT, {**REPORT, "title": "Second tanker burns"}]
    text = " ".join(r["title"] for r in rows)
    assert loose_figures("Two tankers burned.", text, rows) == []
    assert loose_figures("Three tankers burned.", text, rows) == ["Three tankers"]


def test_brief_and_assessment_lines_use_the_rule():
    assert grounded_point("Tanker fire kills 4 crew.", [1], [REPORT])
    assert not grounded_point("Tanker fire kills 23 crew.", [1], [REPORT])
    event = {"reports": [{**REPORT, "id": "a", "excerpt": ""}, {"id": "b", "title": "Port closes for 9 days", "publishedAt": REPORT["publishedAt"]}]}
    lines = {"why": {"text": "It could slow traffic.", "refs": ["a"]}, "watch": {"text": "Port notices.", "refs": []}}
    assert valid_assessment({"what": {"text": "Reuters says 4 crew died.", "refs": ["a"]}, **lines}, event)
    # The figure is in the event, but not in the report this line cites.
    assert not valid_assessment({"what": {"text": "Reuters says 9 crew died.", "refs": ["a"]}, **lines}, event)
