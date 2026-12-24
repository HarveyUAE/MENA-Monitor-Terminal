import json
import unittest

import travel_advice as advice

NOW = "2026-12-24T20:00:00Z"
FEED = """<rss version="2.0"><channel>
<item><title>United Arab Emirates - Level 3: Reconsider Travel</title><link>https://travel.state.gov/are.html</link><pubDate>Mon, 21 Dec 2026</pubDate></item>
<item><title>Iran - Level 4: Do Not Travel</title><link>javascript:alert(1)</link><pubDate>Fri, 23 Oct 2026</pubDate></item>
<item><title>South Sudan - Level 4: Do Not Travel</title><link>https://travel.state.gov/ssd.html</link><pubDate>Sun, 17 May 2026</pubDate></item>
<item><title>Qatar - Worldwide caution</title><link>https://travel.state.gov/q.html</link><pubDate>Fri, 23 Oct 2026</pubDate></item>
</channel></rss>""".encode()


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
        first = advice.refresh(None, fetcher(status=["avoid_all_travel_to_parts"]), NOW)
        later = advice.refresh(first, fetcher(us=None), "2026-12-25T20:00:00Z")
        self.assertEqual(later["countries"]["AE"]["us"], first["countries"]["AE"]["us"])
        self.assertEqual(later["countries"]["AE"]["uk"]["checkedAt"], "2026-12-25T20:00:00Z")
        self.assertIsNone(advice.refresh(first, fetcher(us=None, status=None), NOW))

    def test_a_changed_level_keeps_the_earlier_one_until_the_next_edition(self):
        first = advice.refresh(None, fetcher(), NOW)
        raised = FEED.replace(b"Emirates - Level 3", b"Emirates - Level 4").replace(b"21 Dec", b"24 Dec").replace(b"Mon,", b"Thu,")
        second = advice.refresh(first, fetcher(us=raised), NOW)
        self.assertEqual((second["countries"]["AE"]["us"]["level"], second["countries"]["AE"]["us"]["was"]), (4, 3))
        third = advice.refresh(second, fetcher(us=raised), NOW)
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
        first = advice.refresh(None, fetcher(), NOW)
        slip = advice.refresh(first, fetcher(us=FEED.replace(b"Emirates - Level 3", b"Emirates - Level 2")), NOW)
        self.assertNotIn("was", slip["countries"]["AE"]["us"])
        self.assertNotIn("was", advice.refresh(slip, fetcher(), NOW)["countries"]["AE"]["us"])

    def test_one_malformed_uk_answer_does_not_lose_the_rest(self):
        self.assertEqual(advice.refresh(None, fetcher(status=[{"a": 1}]), NOW)["countries"]["AE"]["us"]["level"], 3)

    def test_a_broken_feed_is_a_failed_check(self):
        first = advice.refresh(None, fetcher(), NOW)
        self.assertEqual(advice.refresh(first, fetcher(us=b"<html>"), NOW)["countries"]["AE"]["us"], first["countries"]["AE"]["us"])


if __name__ == "__main__":
    unittest.main()
