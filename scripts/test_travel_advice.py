import json
import unittest
from datetime import datetime, timedelta, timezone

import travel_advice as advice

NOW = "2026-12-24T20:00:00Z"
FEED = """<rss version="2.0"><channel>
<item><title>United Arab Emirates - Level 3: Reconsider Travel</title><link>https://travel.state.gov/are.html</link><pubDate>Mon, 21 Dec 2026</pubDate></item>
<item><title>Iran - Level 4: Do Not Travel</title><link>javascript:alert(1)</link><pubDate>Fri, 23 Oct 2026</pubDate></item>
<item><title>South Sudan - Level 4: Do Not Travel</title><link>https://travel.state.gov/ssd.html</link><pubDate>Sun, 17 May 2026</pubDate></item>
<item><title>Qatar - Worldwide caution</title><link>https://travel.state.gov/q.html</link><pubDate>Fri, 23 Oct 2026</pubDate></item>
</channel></rss>""".encode()


def refresh(previous, fetch, now):
    return advice.refresh(previous, fetch, now, pause=lambda _: None)


def page(slug, status, date="2026-12-15T12:36:19+00:00"):
    return {"base_path": "/foreign-travel-advice/" + slug, "public_updated_at": date, "details": {"alert_status": status}}


def fetcher(us=FEED, status=()):
    def fetch(url, **_):
        if url == advice.US_FEED:
            if us is None:
                raise OSError("down")
            return us
        if status is None:
            raise OSError("down")
        return json.dumps(page(url.rsplit("/", 1)[1], list(status))).encode()
    return fetch


class TravelAdvice(unittest.TestCase):
    def test_reads_levels_for_the_scorecard_countries_only(self):
        rows = advice.us_levels(FEED)
        self.assertEqual(rows["AE"], {"level": 3, "date": "2026-12-21", "url": "https://travel.state.gov/are.html"})
        self.assertEqual(set(rows), {"AE", "IR"})   # South Sudan is not Sudan, and a title without a level is not one
        self.assertEqual(rows["IR"]["url"], advice.US_PAGE)

    def test_an_unknown_uk_warning_is_not_read_as_no_warning(self):
        self.assertIsNone(advice.uk_status(page("iran", ["avoid_everything"]), "iran"))
        self.assertIsNone(advice.uk_status(page("iraq", []), "iran"))
        self.assertIsNone(advice.uk_status({"base_path": "/foreign-travel-advice/iran", "public_updated_at": "2026-12-15", "details": {}}, "iran"))
        self.assertEqual(advice.uk_status(page("oman", []), "oman")["status"], [])

    def test_a_failed_government_keeps_its_last_answers_and_their_check_time(self):
        first = refresh(None, fetcher(status=["avoid_all_travel_to_parts"]), NOW)
        later = refresh(first, fetcher(us=None), "2026-12-25T20:00:00Z")
        self.assertEqual(later["countries"]["AE"]["us"], first["countries"]["AE"]["us"])
        self.assertEqual(later["countries"]["AE"]["uk"]["checkedAt"], "2026-12-25T20:00:00Z")
        self.assertIsNone(refresh(first, fetcher(us=None, status=None), NOW))

    def test_a_changed_level_keeps_the_earlier_one_until_the_next_edition(self):
        first = refresh(None, fetcher(), NOW)
        raised = FEED.replace(b"Emirates - Level 3", b"Emirates - Level 4").replace(b"21 Dec", b"24 Dec").replace(b"Mon,", b"Thu,")
        second = refresh(first, fetcher(us=raised), NOW)
        self.assertEqual((second["countries"]["AE"]["us"]["level"], second["countries"]["AE"]["us"]["was"]), (4, 3))
        third = refresh(second, fetcher(us=raised), NOW)
        self.assertEqual(third["countries"]["AE"]["us"]["was"], 3)
        self.assertNotIn("was", third["countries"]["IR"]["us"])

    def test_the_warnings_own_words_say_how_much_of_the_country_they_cover(self):
        every, most, whole, parts = "avoid_all_travel", "avoid_all_but_essential_travel", "_to_whole_country", "_to_parts"
        def status(slug, codes, body):
            details = {"alert_status": codes, "parts": [{"slug": "entry", "body": "all travel to Sudan"}, {"slug": "warnings-and-insurance", "body": body}]}
            return set(advice.uk_status({**page(slug, codes), "details": details}, slug)["status"])
        both = [every + parts, most + parts]
        self.assertEqual(status("saudi-arabia", both, "<abbr>FCDO</abbr> advises against:<ul><li>all travel to within 10km of the border with Yemen</li>"
                                "<li>all but essential travel to the rest of Saudi&nbsp;Arabia</li></ul>"), {every + parts, most + whole})
        self.assertEqual(status("sudan", [every + parts], "FCDO advises against all travel to Sudan because of the conflict. "
                                "This does not include the Hala’ib Triangle where FCDO advises against all but essential travel."), {every + whole, most + parts})
        self.assertEqual(status("libya", both, "FCDO advises against all travel to Libya except for the cities of: Tripoli."), {every + whole, most + parts})
        self.assertEqual(status("tunisia", [every + parts], "advises against all travel to: Mount Salloum. "
                                "FCDO advises against all but essential travel to within 75km of the Tunisia-Libya border"), set(both))
        self.assertEqual(status("egypt", both, "advises against all travel to within 20km of the Egypt-Libya border"), set(both))
        # Without the words the published status stands, and no warning is never made into one.
        self.assertEqual(status("jordan", [every + parts], ""), {every + parts})
        self.assertEqual(status("oman", [], "advises against all travel to Yemen"), set())
        for words in ("all but essential travel to all other parts of Saudi Arabia", "all but essential travel to the remainder of the country",
                      "All but essential travel to: the Kingdom of Saudi Arabia"):
            self.assertEqual(status("saudi-arabia", both, "FCDO advises against: all travel to the border with Yemen " + words), {every + parts, most + whole}, words)
        self.assertEqual(status("algeria", [every + parts], "FCDO advises against: all travel to within 30km of Mali; all but essential travel to within 30km of Tunisia"), set(both))
        self.assertEqual(status("lebanon", [every + parts], "FCDO advises against all travel to Lebanon border areas"), {every + parts})
        # A warning that is only in the words is an unread answer, so the last one stays.
        for words in ("FCDO advises against all but essential travel to Qatar.", "FCDO advises against: all travel to within 5km of the border"):
            behind = {"alert_status": [], "parts": [{"slug": "warnings-and-insurance", "body": words}]}
            self.assertIsNone(advice.uk_status({**page("qatar", []), "details": behind}, "qatar"), words)

    def test_a_slip_in_the_feed_is_not_a_change_of_advice(self):
        first = refresh(None, fetcher(), NOW)
        slip = refresh(first, fetcher(us=FEED.replace(b"Emirates - Level 3", b"Emirates - Level 2")), NOW)
        self.assertNotIn("was", slip["countries"]["AE"]["us"])
        self.assertNotIn("was", refresh(slip, fetcher(), NOW)["countries"]["AE"]["us"])

    def test_one_malformed_uk_answer_does_not_lose_the_rest(self):
        self.assertEqual(refresh(None, fetcher(status=[{"a": 1}]), NOW)["countries"]["AE"]["us"]["level"], 3)

    def test_canadas_file_time_is_its_check_time(self):
        def feed(made, **changes):
            row = {"country-iso": "SA", "advisory-state": 2, "has-regional-advisory": 1, "date-published": {"asp": "2026-12-01T07:03:00"}, "eng": {"url-slug": "saudi-arabia"}}
            return json.dumps({"metadata": {"generated": {"timestamp": made}}, "data": {"SA": {**row, **changes}}})
        now = datetime(2026, 12, 24, 20, tzinfo=timezone.utc)
        made = int(datetime(2026, 12, 9, 17, tzinfo=timezone.utc).timestamp())
        rows, when = advice.ca_levels(feed(made), now)
        self.assertEqual((rows["SA"], when), ({"state": 2, "regional": True, "date": "2026-12-01", "url": advice.CA_PAGE + "saudi-arabia"}, "2026-12-09T17:00:00Z"))
        for change in ({"advisory-state": 7}, {"advisory-state": None}, {"country-iso": "AE"}, {"eng": {"url-slug": "../x"}}, {"date-published": None}):
            self.assertEqual(advice.ca_levels(feed(made, **change), now)[0], {}, change)
        with self.assertRaises(ValueError):
            advice.ca_levels(feed(made + 90 * 86400), now)

    def test_germanys_warning_is_read_only_when_both_flags_are_there(self):
        def feed(**row):
            return json.dumps({"response": {"lastModified": 1, "contentList": ["9"], "9": {"countryCode": "SA", "lastModified": 1796831349, **row}}})
        self.assertEqual(advice.de_warnings(feed(warning=True, partialWarning=False))["SA"], {"warning": "whole", "date": "2026-12-09", "url": advice.DE_PAGE})
        self.assertEqual(advice.de_warnings(feed(warning=False, partialWarning=True))["SA"]["warning"], "parts")
        self.assertEqual(advice.de_warnings(feed(warning=False, partialWarning=False))["SA"]["warning"], "none")
        self.assertEqual(advice.de_warnings(feed(warning=False)), {})   # a missing flag is not "no warning"

    def test_embassy_alerts_keep_only_recent_alerts_from_that_embassy(self):
        now = datetime(2026, 12, 24, 20, tzinfo=timezone.utc)
        def item(title, date="Tue, 22 Dec 2026 10:00:00 +0000", link="https://ae.usembassy.gov/x/", body="Event: Be careful near the U.S. Embassy. Actions to take: none."):
            return (f"<item><title>{title}</title><link>{link}</link><pubDate>{date}</pubDate>"
                    f"<content:encoded><![CDATA[<p>{body}</p>]]></content:encoded></item>")
        def feed(*items):
            return ('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>' + "".join(items) + "</channel></rss>").encode()
        rows = advice.embassy_alerts(feed(item("Security Alert: Mission"), item("Security Alert: Mission", date="Fri, 11 Dec 2026 10:00:00 +0000"), item("Holiday closures"), item("Security Alert", link="https://evil.example/x"),
                                          item("Security Alert", date="Sun, 01 Nov 2026 10:00:00 +0000"), item("Security Alert", date="Sun, 01 Nov 2027 10:00:00 +0000")), "AE", now)
        self.assertEqual(rows, [{"kind": "Security alert", "date": "2026-12-22", "url": "https://ae.usembassy.gov/x/", "text": "Be careful near the U.S. Embassy."}])
        long = advice.embassy_alerts(feed(item("Demonstration Alert", body="Event: " + "word " * 100 + ".")), "AE", now)[0]
        self.assertTrue(long["kind"] == "Demonstration alert" and len(long["text"]) <= 320 and long["text"].endswith("…"))

    def test_a_refusing_embassy_site_is_left_alone_and_the_rest_wait_their_turn(self):
        now, asked, rests = datetime(2026, 12, 24, 20, tzinfo=timezone.utc), [], []
        countries = {key: {} for key in advice.COUNTRIES}
        countries["AE"]["alerts"] = {"items": [{"kind": "Security alert"}], "checkedAt": "2026-12-24T01:00:00Z", "triedAt": "2026-12-24T01:00:00Z"}
        def refuse(url, **_):
            asked.append(url.split("//")[1][:2].upper())
            raise OSError("403")
        done, refused = advice.read_embassies(countries, refuse, now, rests.append)
        self.assertEqual((done, len(refused), len(asked), len(rests)), (0, advice.EMBASSY_REFUSALS, advice.EMBASSY_REFUSALS, advice.EMBASSY_REFUSALS - 1))
        self.assertNotIn("AE", asked)   # tried most recently
        self.assertNotIn("checkedAt", countries[asked[0]]["alerts"])
        first = list(asked)
        advice.read_embassies(countries, refuse, now + timedelta(hours=1), rests.append)
        self.assertFalse(set(first) & set(asked[len(first):]))
        for key in advice.COUNTRIES:
            countries[key].setdefault("alerts", {"items": []})["triedAt"] = "2026-12-25T00:00:00Z"
        countries["AE"]["alerts"]["triedAt"] = ""
        advice.read_embassies(countries, refuse, now, rests.append)
        self.assertEqual((countries["AE"]["alerts"]["items"], countries["AE"]["alerts"]["checkedAt"]), ([{"kind": "Security alert"}], "2026-12-24T01:00:00Z"))

    def test_health_notices_name_the_country_or_list_it_at_level_two(self):
        def item(title, text=""):
            return f"<item><title>{title}</title><link>https://wwwnc.cdc.gov/travel/notices/x</link><pubDate>Mon, 21 Dec 2026</pubDate><description>{text}</description></item>"
        feed = ("<rss><channel>" + item("Level 1 - Paratyphoid Fever in Yemen") + item("Level 2 - Global Polio", "Country List : Yemen, Republic of South Sudan, Libya")
                + item("Level 1 - Global Measles", "Country List : Yemen, Libya") + item("Level 3 - Cholera in South Sudan") + "</channel></rss>").encode()
        rows = advice.health_notices(feed)
        self.assertEqual([(r["level"], r["title"]) for r in rows["YE"]], [(2, "Global Polio"), (1, "Paratyphoid Fever in Yemen")])
        self.assertEqual([len(rows[k]) for k in ("LY", "SD", "AE")], [1, 0, 0])
        with self.assertRaises(ValueError):
            advice.health_notices(b"<html/>")

    def test_a_broken_feed_is_a_failed_check(self):
        first = refresh(None, fetcher(), NOW)
        self.assertEqual(refresh(first, fetcher(us=b"<html>"), NOW)["countries"]["AE"]["us"], first["countries"]["AE"]["us"])


if __name__ == "__main__":
    unittest.main()
