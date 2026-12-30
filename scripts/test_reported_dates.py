import json
from datetime import date, datetime, timezone

import pytest

import refresh_calendar as cal
import reported_dates as rd
from fetch_feeds import Holds

NOW = datetime(2026, 12, 30, 17, tzinfo=timezone.utc)
VOTE = {"title": "Libya’s Parliament Forms Committee To Review 2027 Budget Ahead Of 11 January Vote", "source": "Libya Review", "label": "regional",
        "url": "https://libyareview.com/a", "publishedAt": "2026-12-30T09:00:00Z", "theatre": "libya", "summary": "", "snippet": ""}
QUOTE = "Review 2027 Budget Ahead Of 11 January Vote"
GOOD = {"report": 1, "date": "2027-01-11", "title": "Libya’s parliament votes on the 2027 budget", "quote": QUOTE, "relevance": "medium", "listed": None}


class Model:
    def __init__(self, *entries, reply=None):
        self.reply, self.calls = reply or json.dumps({"dates": list(entries)}), 0

    def complete(self, prompt, max_tokens, task):
        self.calls, self.prompt = self.calls + 1, prompt
        return self.reply, "test/model"


def go(*entries, rows=(VOTE,), previous=None, others=(), holds=frozenset()):
    return rd.run({"items": list(rows)}, previous or {}, list(others), Model(*entries), NOW, holds)


def test_days_without_a_year_are_the_next_ones_and_datelines_are_not_future():
    seen = date(2026, 12, 30)
    assert rd.dates_in("talks on 14 January and Feb. 3, 2027", seen) == ["2027-01-14", "2027-02-03"]
    assert rd.dates_in("on the 5th of March; on January 20th", seen) == ["2027-01-20", "2027-03-05"]
    assert rd.dates_in("TEHRAN, Dec. 30 (MNA) and on Dec 29", seen) == []
    assert rd.dates_in("since January 4, last January 9, dated 2 Feb", seen) == []
    assert rd.dates_in("by 30 June 2027; in January 2027; 31 February; Jan 10:30", seen) == []
    assert rd.dates_in("he may 12 times", seen) == []


def test_a_sourced_date_becomes_a_tentative_row():
    result = go(GOOD)
    row, = result["items"]
    assert (row["date"], row["status"], row["url"], row["theatre"]) == ("2027-01-11", "tentative", VOTE["url"], "libya")
    assert row["context"] == "Date as reported by Libya Review on 30 December 2026."
    again = rd.run({"items": [VOTE]}, result, [], Model(reply="never asked"), NOW, frozenset())
    assert again["items"] == result["items"]   # a report is read once


@pytest.mark.parametrize("change", [
    {"date": "2027-01-12"}, {"quote": "Parliament will vote on the budget on 11 January"}, {"quote": "Committee To Review 2027 Budget"},
    {"title": "Haftar and parliament vote on the 2027 budget"}, {"title": "Libya’s parliament votes on a $40bn budget"}, {"title": ""},
    {"report": 2}, {"report": "1"}, {"quote": None}, {"date": None}, {"title": "x " * 60}])
def test_what_the_report_does_not_say_is_left_out(change):
    assert go({**GOOD, **change})["items"] == []


def test_weak_sources_held_stories_and_aggregator_links_are_not_read():
    for row in ({**VOTE, "label": "state"}, {**VOTE, "label": "partisan"}, {**VOTE, "url": "https://news.google.com/rss/x"}, {**VOTE, "curated": True}):
        model = Model(GOOD)
        assert rd.run({"items": [row]}, {}, [], model, NOW, frozenset())["items"] == [] and not model.calls
    held = Holds([VOTE["url"]])
    assert go(GOOD, holds=held)["items"] == []
    assert rd.run({"items": []}, go(GOOD), [], None, NOW, held)["items"] == []   # also one that is already listed


def test_a_date_is_listed_once_and_can_move_or_be_called_off():
    listed = go(GOOD)
    assert go(GOOD, {**GOOD, "title": "Libya’s 2027 budget vote"})["items"] == listed["items"]
    same = {"id": "regional-1", "date": "2027-01-11", "title": "Libya budget vote in the parliament"}
    assert go(GOOD, others=[same])["items"] == []
    later = {**VOTE, "url": "https://libyareview.com/b", "title": "Libya’s parliament moves 2027 budget vote to 18 January after talks fail"}
    moved = go({**GOOD, "date": "2027-01-18", "quote": later["title"], "listed": "K1"}, rows=[later], previous=listed)
    assert [r["date"] for r in moved["items"]] == ["2027-01-18"]
    off = {**later, "title": "Libya’s parliament postpones the 11 January budget vote indefinitely"}
    drop = {"report": 1, "listed": "K1", "cancelled": True, "quote": off["title"]}
    assert go(drop, rows=[off], previous=listed)["items"] == []
    assert len(go({**drop, "quote": "Libya’s parliament budget vote is certain"}, rows=[off], previous=listed)["items"]) == 1


def test_the_councils_programme_is_read_and_a_missing_page_is_no_failure():
    page = ('<li>Posted Mon 4 Jan 2027</li><p>The Council is to vote on renewing the <a href="#">Sudan sanctions regime</a>, which expires on 11 February .</p>'
            '<p>Liberia is the president of the Council.</p>')
    asked = []
    rows = rd.council(date(2027, 1, 5), lambda url: asked.append(url) or page)
    assert asked == ["https://www.securitycouncilreport.org/whatsinblue/2027/01/security-council-programme-of-work-for-january-2027.php"]
    found = rd.candidates({"items": rows}, frozenset(), {}, date(2027, 1, 5))
    assert [(c["dates"], c["row"]["theatre"], c["published"].date()) for c in found] == [(["2027-02-11"], "sudan", date(2027, 1, 4))]

    def missing(url):
        raise OSError("404")
    assert rd.council(date(2027, 1, 5), missing) == rd.council(date(2027, 1, 5), lambda url: "<p>no date</p>") == []


def test_past_dates_leave_and_a_bad_reply_raises():
    old = {**go(GOOD)["items"][0], "date": "2026-12-29"}
    assert rd.run({"items": []}, {"items": [old]}, [], None, NOW, frozenset())["items"] == []
    with pytest.raises(rd.drafts.DraftError):
        rd.run({"items": [VOTE]}, {}, [], Model(reply='{"dates": "none"}'), NOW, frozenset())


def test_the_calendar_takes_the_rows_without_working_fields(tmp_path, monkeypatch):
    path = tmp_path / "calendar-reported.json"
    path.write_text(json.dumps(go(GOOD)))
    row, = cal.reported(path)
    assert "reportTitle" not in row and "addedAt" not in row and row["status"] == "tentative"
    monkeypatch.setenv("MENA_HELD_NEWS_URLS", json.dumps([VOTE["url"]]))
    assert cal.reported(path) == []
    path.write_text("{broken")
    assert cal.reported(path) == [] == cal.reported(tmp_path / "missing.json")
