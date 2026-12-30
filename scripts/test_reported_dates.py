import json
from datetime import date, datetime, timezone

import pytest

import refresh_calendar as cal
import reported_dates as rd
from fetch_feeds import Holds

NOW = datetime(2026, 12, 30, 17, tzinfo=timezone.utc)
VOTE = {"title": "Libya’s Parliament Forms Committee To Review 2027 Budget Ahead Of 11 January Vote", "source": "Libya Review", "label": "regional",
        "url": "https://libyareview.com/a", "publishedAt": "2026-12-30T09:00:00Z", "theatre": "libya", "summary": "", "snippet": ""}
QUOTE = VOTE["title"]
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
    assert rd.dates_in("talks are due on 14 January and Feb. 3, 2027", seen) == ["2027-01-14", "2027-02-03"]
    assert rd.dates_in("will meet on the 5th of March and on January 20th", seen) == ["2027-01-20", "2027-03-05"]
    assert rd.dates_in("TEHRAN, Dec. 30 (MNA) and on Dec 29", seen) == []
    assert rd.dates_in("since January 4, last January 9, dated 2 Feb", seen) == []
    assert rd.dates_in("by 30 June 2027; in January 2027; 31 February; Jan 10:30", seen) == []
    assert rd.dates_in("he may 12 times", seen) == []


def test_a_sourced_date_becomes_a_tentative_row():
    result = go(GOOD)
    row, = result["items"]
    assert (row["date"], row["status"], row["url"], row["theatre"]) == ("2027-01-11", "tentative", VOTE["url"], "libya")
    assert row["context"] == "Date as reported by Libya Review on 30 December 2026."
    again = rd.run({"items": [VOTE]}, result, [], None, NOW, frozenset())
    assert again["items"] == result["items"]   # a report is read once


@pytest.mark.parametrize("change", [
    {"date": "2027-01-12"}, {"quote": "Parliament will vote on the budget on 11 January"}, {"quote": "Committee To Review 2027 Budget"},
    {"title": "Haftar and parliament vote on the 2027 budget"}, {"title": "Libya’s parliament votes on a $40bn budget"}, {"title": ""},
    {"report": 2}, {"report": "1"}, {"quote": None}, {"date": None}, {"title": "x " * 60},
    {"title": "Libya’s parliament attacks the 2027 budget"}])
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
    later = {**VOTE, "url": "https://libyareview.com/b", "title": "Libya’s parliament says the 2027 budget vote is due on 18 January after talks fail"}
    moved = go({**GOOD, "date": "2027-01-18", "quote": later["title"], "listed": "K1"}, rows=[later], previous=listed)
    assert [r["date"] for r in moved["items"]] == ["2027-01-18"]
    off = {**later, "title": "Libya’s parliament postpones the 11 January budget vote indefinitely"}
    drop = {"report": 1, "listed": "K1", "cancelled": True, "quote": off["title"]}
    assert go(drop, rows=[off], previous=listed)["items"] == []
    assert len(go({**drop, "quote": "Libya’s parliament budget vote is certain"}, rows=[off], previous=listed)["items"]) == 1


def report(title, at="2026-12-30T10:00:00Z", url="https://example.com/x"):
    return {**VOTE, "title": title, "publishedAt": at, "url": url}


@pytest.mark.parametrize("text", [
    "Coalition began bombing Iraq on 17 January 1991", "the January 7 attacks that began the war", "our stories of 2 March",
    "the deal will echo the January 12 agreement", "troops left on January 12 last year", "Protesters were killed on 8 January"])
def test_past_events_are_not_read_as_coming_ones(text):
    assert rd.dates_in(text, date(2026, 12, 30)) == []


def test_a_title_belongs_to_the_one_date_in_its_quote():
    two = report("Meeting in Doha is due on 12 January and the summit in Riyadh is due on 20 January")
    entry = {"report": 1, "date": "2027-01-12", "title": "Riyadh summit", "quote": two["title"]}
    assert go(entry, rows=[two])["items"] == []
    assert go({**entry, "quote": "Meeting in Doha is due on 12 January"}, rows=[two])["items"] == []
    ok = go({**entry, "title": "Meeting in Doha", "quote": "Meeting in Doha is due on 12 January"}, rows=[two])
    assert [r["title"] for r in ok["items"]] == ["Meeting in Doha"]
    denied = report("Iran says it will not hold talks with Israel in Geneva on 12 January")
    assert go({"report": 1, "date": "2027-01-12", "title": "Iran and Israel hold talks in Geneva", "quote": denied["title"]}, rows=[denied])["items"] == []


def test_only_a_report_about_the_event_can_move_it_or_take_it_off():
    listed = go(GOOD)
    for title in ("Strikes force ships to suspend calls at the port of Fujairah", "Libya’s parliament says the budget vote is not cancelled"):
        row = report(title)
        assert go({"report": 1, "listed": "K1", "cancelled": True, "quote": title}, rows=[row], previous=listed)["items"] == listed["items"]
    other = report("Saudi summit will be held in Riyadh on 18 January")
    assert go({"report": 1, "date": "2027-01-18", "title": "Saudi summit in Riyadh", "quote": other["title"], "listed": "K1"},
              rows=[other], previous=listed)["items"] == listed["items"]


def test_a_cancellation_without_a_date_is_read_and_the_old_date_does_not_return():
    listed = go(GOOD)
    off = report("Libya’s parliament has cancelled the vote on the 2027 budget", at="2026-12-30T12:00:00Z")
    after = go({"report": 1, "listed": "K1", "cancelled": True, "quote": off["title"]}, rows=[off], previous=listed)
    assert after["items"] == [] and after["dropped"][0]["date"] == "2027-01-11"
    assert go(GOOD, previous={**after, "seen": {}})["items"] == []          # the older report, read again
    newer = {**VOTE, "publishedAt": "2026-12-30T15:00:00Z"}
    assert len(go(GOOD, rows=[newer], previous={**after, "seen": {}})["items"]) == 1   # back on, by a later report


def test_an_older_report_does_not_move_a_row_back():
    listed = go({**GOOD, "date": "2027-01-18", "quote": "Libya’s parliament will vote on the 2027 budget on 18 January"},
                rows=[report("Libya’s parliament will vote on the 2027 budget on 18 January", at="2026-12-30T12:00:00Z")])
    assert [r["date"] for r in listed["items"]] == ["2027-01-18"]
    assert go({**GOOD, "listed": "K1"}, previous=listed)["items"] == listed["items"]


def test_a_change_to_a_hand_kept_date_is_a_warning_and_not_a_second_row(capsys):
    kept = {"id": "regional-1", "date": "2027-01-11", "title": "Libya budget vote"}
    moved = report("Libya’s parliament moves the 2027 budget vote to 18 January")
    out = go({**GOOD, "date": "2027-01-18", "quote": moved["title"], "listed": "K1"}, rows=[moved], others=[kept])
    assert out["items"] == [] and "A listed date may have changed" in capsys.readouterr().out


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
    assert "reportTitle" not in row and "reportedAt" not in row and row["status"] == "tentative"
    monkeypatch.setenv("MENA_HELD_NEWS_URLS", json.dumps([VOTE["url"]]))
    assert cal.reported(path) == []
    monkeypatch.setenv("MENA_HELD_NEWS_URLS", "{broken")
    assert cal.reported(path) == []   # nothing held back is shown, and the official schedules go on
    monkeypatch.delenv("MENA_HELD_NEWS_URLS")
    path.write_text("{broken")
    assert cal.reported(path) == [] == cal.reported(tmp_path / "missing.json")
