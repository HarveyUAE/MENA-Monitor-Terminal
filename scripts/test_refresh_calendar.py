import unittest
from datetime import date, datetime, timezone
from urllib.error import URLError

import refresh_calendar as cal

FED_HTML = """
<h4><a id="45694">2027 FOMC Meetings</a></h4>
<div class="row fomc-meeting" ">
  <div class="fomc-meeting__month col-xs-5"><strong>January</strong></div>
  <div class="fomc-meeting__date col-xs-4">26-27*</div>
</div>
<div class="row fomc-meeting">
  <div class="fomc-meeting__month col-xs-5"><strong>October</strong></div>
  <div class="fomc-meeting__date col-xs-4">26-27</div>
  <p>Monetary Policy Strategy Meeting</p>
</div>
"""
EIA_HTML = """
<h3>Release Schedule</h3><p>The standard release is Wednesday.</p><table>
<tr><th>January 15, 2027</th><td>January 21, 2027</td><td>Thursday</td></tr>
<tr><th>October 8, 2027</th><td>October 14, 2027</td><td>Thursday</td></tr>
</table>
"""
OPEC_HTML = """
<h1 class="text-2xl">Press releases</h1><p>Latest</p>
<h1 class="text-2xl">42nd OPEC and non-OPEC Ministerial Meeting</h1>
<p class="meta">29 November 2026 | videoconference</p>
<a href="./pr-detail/628-29-november-2026.html">Read more</a>
<h1 class="text-2xl">41st OPEC and non-OPEC Ministerial Meeting</h1>
<p class="meta">7 June 2026 | videoconference</p>
<a href="./pr-detail/605-7-june-2026.html">Read more</a>
"""


class CalendarTest(unittest.TestCase):
    def test_tcmb_uses_rate_and_inflation_columns_without_the_summary_date(self):
        html = """<h2 dir="ltr">MONETARY POLICY COMMITTEE MEETING AND REPORTS CALENDAR</h2>
        <table><tr><td>January 21, 2027</td><td>January 28, 2027</td><td>February 11, 2027</td><td>&nbsp;</td></tr></table>"""
        rows = cal.tcmb_schedule(html, date(2026, 11, 30))
        self.assertEqual([row["date"] for row in rows], ["2027-01-21", "2027-02-11"])
        self.assertEqual([row["theatre"] for row in rows], ["turkey", "turkey"])


    def test_fed_uses_decision_day_and_identifies_strategy_meeting(self):
        rows = cal.fed_schedule(FED_HTML, date(2026, 11, 30))
        self.assertEqual((rows[0]["date"], rows[0]["status"]), ("2027-01-27", "scheduled"))
        self.assertEqual(rows[1]["title"], "Federal Reserve strategy meeting")

    def test_eia_replaces_the_wednesday_with_the_published_alternate(self):
        rows = cal.eia_schedule(EIA_HTML, date(2027, 1, 20))
        self.assertEqual(rows[0]["date"], "2027-01-21")
        self.assertEqual(rows[0]["id"], "eia-2027-01-20")
        self.assertEqual(rows[1]["date"], "2027-01-27")

    def test_opec_uses_latest_statement_and_does_not_guess_date(self):
        def load(url):
            self.assertTrue(url.endswith("628-29-november-2026.html"))
            return "<p>Hold the 43rd OPEC and non-OPEC Ministerial Meeting on 6 June 2027.</p>"
        row, = cal.opec_schedule(OPEC_HTML, date(2026, 11, 30), load)
        self.assertEqual((row["id"], row["date"]), ("opec-ministerial-43", "2027-06-06"))
        with self.assertRaises(ValueError):
            cal.opec_schedule(OPEC_HTML, date(2026, 11, 30), lambda _: "The next meeting is TBC.")

    def test_upstream_failure_retains_future_rows_and_the_original_check(self):
        def fail(url):
            raise URLError("unavailable")
        previous = {
            "sources": {"fed": {"checkedAt": "2026-11-29T10:00:00Z"}},
            "items": [{"id": "fed-2027-01", "date": "2027-01-27", "title": "Federal Reserve rate decision"},
                      {"id": "fed-2026-11", "date": "2026-11-29", "title": "Expired"}],
        }
        result = cal.collect(datetime(2026, 11, 29, 22, tzinfo=timezone.utc), previous, [], fail)
        self.assertEqual([row["id"] for row in result["items"] if not row["id"].startswith("aramco-")],
                         ["fed-2027-01", "gccbanks-2027-01-27"])
        self.assertEqual(result["sources"]["fed"]["status"], "retained")
        self.assertEqual(result["sources"]["fed"]["checkedAt"], "2026-11-29T10:00:00Z")
        self.assertEqual(result["sources"]["opec"]["status"], "unavailable")

    def test_each_fed_decision_adds_a_tentative_gulf_decision_and_strategy_meetings_do_not(self):
        rows = [{"date": "2027-01-27", "title": "Federal Reserve rate decision"}, {"date": "2027-10-27", "title": "Federal Reserve strategy meeting"}]
        gulf, = cal.gulf_banks_after_fed(rows)
        self.assertEqual((gulf["id"], gulf["date"], gulf["status"], gulf["theatre"]), ("gccbanks-2027-01-27", "2027-01-27", "tentative", "gulf"))

    def test_aramco_prices_are_tentative_rows_on_the_fifth_for_the_next_month(self):
        rows = cal.aramco_osp(date(2026, 12, 11))
        self.assertEqual([(r["id"], r["date"]) for r in rows], [("aramco-osp-2027-02", "2027-01-05"), ("aramco-osp-2027-03", "2027-02-05")])
        self.assertTrue(all(r["status"] == "tentative" for r in rows))
        self.assertEqual(cal.aramco_osp(date(2026, 12, 5))[0]["title"], "Saudi Aramco crude prices for January")


class RegionalFileTest(unittest.TestCase):
    THEATRES = {"hormuz", "iran", "redsea", "levant", "lebanon", "sudan", "syria", "opec", "iraq", "turkey", "horn",
                "gulf", "libya", "eastmed", "nile", "maghreb"}

    def test_every_hand_entered_row_is_dated_sourced_and_placed(self):
        import json
        rows = json.loads(cal.REGIONAL.read_text())
        self.assertEqual(len({r["id"] for r in rows}), len(rows))
        for row in rows:
            with self.subTest(id=row["id"]):
                date.fromisoformat(row["date"])
                self.assertIn(row["status"], {"confirmed", "scheduled", "tentative"})
                self.assertIn(row["theatre"], self.THEATRES)
                self.assertTrue(row["url"].startswith("https://") and row["source"] and row["title"] and row["context"])

    def test_sanctions_licence_expiries_are_listed(self):
        import json
        ids = {r["id"] for r in json.loads(cal.REGIONAL.read_text())}
        self.assertIn("regional-ofac-gl131l-negotiations-2026-12-19", ids)
        self.assertIn("regional-ofac-gl131l-wind-down-2027-02-20", ids)


def test_calendar_theatres_rules():
    from refresh_calendar import calendar_theatres as t
    assert t({"id": "eia-2026-12-16", "theatre": "gulf", "title": "U.S. weekly petroleum inventories",
              "context": "Gulf supply news, Red Sea, Hormuz"}) == ["opec"]
    assert "iran" in t({"id": "u", "theatre": "levant", "title": "UN Security Council: Resolution 2231 snapback briefing", "context": ""})
    assert t({"id": "r", "theatre": "gulf", "title": "Houthi Red Sea briefing", "context": ""})[:2] == ["gulf", "redsea"]
    assert "hormuz" in t({"id": "h", "theatre": "gulf", "title": "Strait of Hormuz transit review", "context": ""})
    assert t({"id": "o", "theatre": "opec", "title": "OPEC+ ministerial meeting", "context": ""}) == ["opec"]
