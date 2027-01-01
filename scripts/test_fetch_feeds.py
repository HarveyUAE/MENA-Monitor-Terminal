"""Tests for the headline collector's story grouping, feed cooldown and outlet filter (no network)."""
import json
import os
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_feeds as F  # noqa: E402

NOW = datetime(2026, 11, 29, 8, 0, tzinfo=timezone.utc)
FIXTURES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tests", "fixtures", "news-relevance.json")


def item(title, source, url, grade="B3", minutes=10, **extra):
    t = F.iso(NOW - timedelta(minutes=minutes))
    return {"t": t, "publishedAt": t, "title": title, "source": source, "url": url, "grade": grade,
            "label": "regional", "summary": "", "alsoReportedBy": [], **extra}


class Moderation(unittest.TestCase):
    def test_held_article_matches_tracking_variants_and_not_other_articles(self):
        holds = {F.moderation_url("https://wire.example/article?utm_source=rss&id=2")}
        self.assertFalse(F.news_url_allowed({"url": "https://wire.example/article?id=2#section"}, holds))
        self.assertTrue(F.news_url_allowed({"url": "https://wire.example/article?id=3"}, holds))

    def test_hold_can_target_one_notice_on_a_shared_page(self):
        holds = {F.moderation_url("https://notices.example/reports#notice-1")}
        self.assertFalse(F.news_url_allowed({"url": "https://notices.example/reports#notice-1"}, holds))
        self.assertTrue(F.news_url_allowed({"url": "https://notices.example/reports#notice-2"}, holds))


class GroupStories(unittest.TestCase):
    def test_merge_omits_blog_description_but_keeps_the_headline(self):
        headline = "Hezbollah calls for day of protest in Lebanon to coincide with cabinet meeting"
        unrelated = "US Central Command officer says main routes through Strait of Hormuz mine-free"
        rolling = item(headline, "Khaleej Times", "https://www.khaleejtimes.com/world/mena/war-live-updates-december-10-2026",
                       summary=unrelated)
        standalone = item("Lebanese cabinet meets in Beirut", "The National", "https://example.test/cabinet",
                          summary="Ministers meet to review a proposed measure.")
        rows = {row["title"]: row for row in F.merge([], [rolling, standalone], NOW)}
        self.assertEqual(rows[headline]["summary"], "")
        self.assertEqual(rows[headline]["theatre"], "lebanon")
        self.assertEqual(rows[standalone["title"]]["summary"], standalone["summary"])

    def test_story_arrival_survives_new_lead_and_folded_mirror(self):
        title = "Houthis claim missile attack on tanker in Red Sea"
        rows = F.group_stories([
            dict(item(title, outlet, "https://a.example/" + str(i), "B3"),
                 firstSeenAt=f"2026-12-17T0{i}:00:00Z")
            for i, outlet in enumerate(["Reuters (via Google News)", "Reuters", "Gulf News"])
        ])
        self.assertEqual(len(rows), 2)
        self.assertEqual({r["storyFirstSeenAt"] for r in rows}, {"2026-12-17T00:00:00Z"})

    def test_google_news_mirror_folds_into_direct_report(self):
        rows = F.group_stories([
            item("Iran used Starlink in attacks on US forces, report says", "Middle East Eye", "https://a.example/1", "C3"),
            item("Iran used Starlink in attacks on US forces, report says", "Middle East Eye (via Google News)",
                 "https://news.google.com/x", "C3"),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["source"], "Middle East Eye")

    def test_other_outlets_stay_and_are_listed_on_the_strongest_report(self):
        rows = F.group_stories([
            item("Houthis claim missile attack on tanker in Red Sea", "Gulf News", "https://a.example/2", "C3"),
            item("Houthis claim missile attack on tanker in the Red Sea", "Reuters (via Google News)",
                 "https://news.google.com/y", "B3"),
        ])
        self.assertEqual(len(rows), 2)
        lead = next(r for r in rows if r["source"] == "Reuters (via Google News)")
        self.assertEqual(lead["alsoReportedBy"], ["Gulf News"])
        self.assertEqual(rows[0]["story"], rows[1]["story"])

    def test_same_outlet_repeats_fold(self):
        rows = F.group_stories([
            item("Netanyahu Offers Unity Deal: Iran Used Starlink Against US", "Bloomberg", "https://b.example/1", minutes=5),
            item("Netanyahu Offers Unity Deal, Iran Used Starlink Against US", "Bloomberg", "https://b.example/2", minutes=50),
        ])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["url"], "https://b.example/1")

    def test_related_reports_share_a_story_but_both_stay(self):
        rows = F.group_stories([
            item("Israeli strike kills two Doctors Without Borders staff in Gaza", "France 24", "https://a.example/3"),
            item("UN chief condemns Israeli killing of two Doctors Without Borders staff", "Al-Monitor", "https://a.example/4"),
        ])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["story"], rows[1]["story"])
        self.assertTrue(all(r["storySize"] >= 2 for r in rows))

    def test_unrelated_reports_are_separate(self):
        rows = F.group_stories([
            item("DFSA fines Dubai broker over AML failings", "The National", "https://a.example/5"),
            item("OPEC+ agrees to extend output cuts into 2027", "Bloomberg", "https://a.example/6"),
        ])
        self.assertNotEqual(rows[0]["story"], rows[1]["story"])


class Relevance(unittest.TestCase):
    """The relevance gate against 90 labelled headlines (37 drop, 53 keep). worker/test.mjs runs the same file."""

    @classmethod
    def setUpClass(cls):
        with open(FIXTURES, encoding="utf8") as f:
            cls.records = json.load(f)

    def test_fixture_file_is_the_expected_set(self):
        self.assertEqual(len(self.records), 90)
        self.assertEqual(sum(r["expect"] == "keep" for r in self.records), 53)
        self.assertEqual(sum(r["expect"] == "drop" for r in self.records), 37)

    def test_every_fixture_is_kept_or_dropped_as_labelled(self):
        for r in self.records:
            with self.subTest(title=r["title"]):
                self.assertEqual(F.relevance_keep(r["title"], r["source"], r["url"], r["summary"], "regional"),
                                 r["expect"] == "keep", F.relevance_decision(r["title"], r["source"], r["url"], r["summary"]))

    def test_merge_applies_the_same_gate(self):
        for r in self.records:
            with self.subTest(title=r["title"]):
                row = item(r["title"], r["source"], r["url"], summary=r["summary"])
                kept = F.merge([row], [], NOW)
                self.assertEqual(len(kept) == 1, r["expect"] == "keep")

    def test_collector_applies_the_same_gate(self):
        feed = ("Gulf News", "https://gulfnews.com/stories.rss?section=uae", "regional", "B3")
        rows = [{"title": r["title"], "link": r["url"], "desc": r["summary"], "date": F.iso(NOW)}
                for r in self.records if not r["source"].endswith("(via Google News)") and r["source"] == "Gulf News"]
        with patch.object(F, "FEEDS", [feed]), patch.object(F, "get", return_value=(feed, rows, "")):
            kept, _, _ = F.collect(NOW, {})
        expected = {r["url"] for r in self.records if r["source"] == "Gulf News" and r["expect"] == "keep"}
        self.assertEqual({x["url"] for x in kept}, expected)

    def test_a_gulf_city_alone_is_not_relevance(self):
        self.assertFalse(F.relevance_keep("Dubai unveils first look at $5m horror-thriller", "Gulf News",
                                          "https://gulfnews.com/uae/dubai/x"))
        self.assertFalse(F.relevance_keep("Sharjah crowd swells for weekend market", "Gulf News",
                                          "https://gulfnews.com/uae/x", "Dubai: Interest rates and investors drive crowds."))

    def test_a_city_named_in_an_energy_story_does_not_count_against_it(self):
        self.assertTrue(F.relevance_keep("Basrah crudes climb despite global oil decline", "Shafaq News", "https://shafaq.com/x"))

    def test_summary_dateline_does_not_rescue_a_title_without_an_anchor(self):
        self.assertFalse(F.relevance_keep("Residents queue for new bakery opening", "Gulf News", "https://gulfnews.com/uae/x",
                                          "Dubai: The UAE central bank and investors were not mentioned."))

    def test_exception_terms_beat_hard_exclusions_and_military_music_does_not(self):
        self.assertTrue(F.relevance_keep("Fireworks and burning tires: Hezbollah supporters protest in Beirut", "Al Jazeera English", ""))
        self.assertFalse(F.relevance_keep("Doha Tattoo returns with military music, fireworks and drones", "Gulf Times", ""))

    def test_accidents_are_dropped_even_with_a_violent_word(self):
        self.assertFalse(F.relevance_keep("Saudi road crash kills five", "Arab News", ""))

    def test_path_deny_drops_sections_unless_the_title_has_an_exception_term(self):
        self.assertFalse(F.relevance_keep("UAE firms back new partnership programme", "Gulf News",
                                          "https://gulfnews.com/gn-focus/uae-firms-back-new-programme-1.1"))
        self.assertEqual(F.relevance_decision("UAE mortgage lenders extend loan tenors", "Gulf News",
                                              "https://gulfnews.com/business/property/uae-mortgage-lenders-1.1"),
                         (False, "path_deny"))
        self.assertTrue(F.relevance_keep("UAE central bank raises base rate after US Fed hike", "Gulf News",
                                         "https://gulfnews.com/business/property/uae-central-bank-raises-base-rate-1.2"))
        self.assertTrue(F.relevance_keep("UAE central bank raises base rate after US Fed hike", "Gulf News",
                                         "https://gulfnews.com/business/uae-central-bank-raises-base-rate-1.2"))

    def test_strictest_outlets_need_a_higher_score(self):
        title = "Qatar Chamber meets counterpart to discuss trade"
        self.assertEqual(F.relevance_decision("Qatar investment inflows rise", "Gulf Times")[0], False)
        self.assertEqual(F.relevance_decision("Qatar investment inflows rise", "Gulf News")[0], True)
        self.assertFalse(F.relevance_keep(title, "Gulf News"))

    def test_hard_exclusion_words_do_not_catch_ordinary_news(self):
        for title in ("Arab League condemns attack on Gaza hospital", "Egypt treasury bill auction draws strong demand",
                      "Iran says state actors behind Hormuz attack", "Saudi central bank keeps discount rate unchanged",
                      "Marathon talks on Gaza ceasefire end in Cairo"):
            with self.subTest(title=title):
                self.assertTrue(F.relevance_keep(title, "Gulf News"), F.relevance_decision(title, "Gulf News"))
        # these are scored on topic, never caught by the hard-exclusion list
        for title in ("ADNOC awards $2bn contract to Saudi firm", "Saudi firm completes sale of Italian bank stake"):
            with self.subTest(title=title):
                self.assertNotEqual(F.relevance_decision(title, "Gulf News")[1], "hard_exclude")

    def test_theatre_is_scored_on_the_title_first(self):
        rally = "Europe's Faltering Defense Stocks Rally Needs a New Year Spark"
        summary = "A rally in defense stocks has stalled as the war in Iran drags on."
        self.assertNotEqual(F.classify_theatre(rally, summary), "iran")  # a passing summary mention cannot move it
        self.assertEqual(F.classify_theatre("Saudi Arabia raises oil output", "Iran war lifts crude."), "gulf")
        self.assertEqual(F.classify_theatre("Dubai residents told to expect delays", ""), "gulf")
        # the summary breaks a tie only when the headline has a region anchor but no theatre of its own
        self.assertEqual(F.classify_theatre("Dubai airport adds flights", "Iran war"), "iran")
        self.assertEqual(F.classify_theatre("ECB May Conclude December Rate Hike Is Warranted", "The ECB cited the Iran war."), "iran")

    def test_dubai_or_gulf_alone_no_longer_selects_the_gulf_theatre(self):
        gulf = dict(F.THEATRES)["gulf"]
        self.assertIsNone(F.re.search(gulf, "Dubai property launch Abu Dhabi Gulf", F.re.I))
        self.assertIsNotNone(F.re.search(gulf, "Saudi Arabia and the UAE", F.re.I))

    def test_theatre_fixture(self):
        """Real headlines with the theatre they belong to and whether they say anything about its risk."""
        with open(os.path.join(os.path.dirname(FIXTURES), "story-theatre.json"), encoding="utf8") as f:
            rows = json.load(f)
        self.assertGreaterEqual(len(rows), 40)
        for r in rows:
            with self.subTest(title=r["title"]):
                self.assertEqual(F.classify_theatre(r["title"], r["summary"]), r["theatre"])
                self.assertEqual(F.off_theatre(r["title"], r["summary"]), r["offTheatre"])

    def test_every_name_that_admits_a_story_also_files_it(self):
        # Eisenkot was added to the gate but not to THEATRES, so stories on Israel's prime minister were filed under Gulf.
        generic = {"Middle East", "Mideast", "MENA", "Arab League", "CENTCOM", "UKMTO", "Gulf shipping"}
        body = F.STATE_ANCHOR.pattern.removeprefix(r"\b(").removesuffix(r")\b")
        body = F.re.sub(r"Gulf \(\?:([^)]*)\)", lambda m: "|".join("Gulf " + x for x in m[1].split("|")), body)
        names = [F.re.sub(r"\\w\*|\[([^\]])[^\]]*\]", r"\1", n) for n in body.split("|")]
        self.assertGreater(len(names), 80)
        for name in names:
            with self.subTest(name=name):
                self.assertTrue(name in generic or F.theatre_matched(name), "admitted by STATE_ANCHOR but in no theatre")

    def test_worker_carries_the_same_rules(self):
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "worker", "src", "index.js")
        with open(path, encoding="utf8") as f:
            source = f.read()
        patterns = dict(F.re.findall(r"const ([A-Z_]+) = new RegExp\(String\.raw`([^`]*)`(?:, \"\w*\")?\)", source))
        for name in ("HARD_EXCLUDE", "ACCIDENT", "SIDE_WORD", "SOFT_FILLER", "EXCEPTION", "STATE_ANCHOR", "CITY_ANCHOR", "GLOBAL_ENERGY",
                     "STRONG", "MEDIUM", "CONFLICT_ACTOR", "LOCAL_MARKET", "TRANSMISSION", "PATH_DENY", "SHIP_HIT_AT_SEA", "SECURITY", "ARMED",
                     "MARITIME_OFFICE", "ATTACK_CONTEXT", "ROAD_INCIDENT", "CIVIL_DISASTER", "GULF_CITY", "MIDEAST_ENERGY", "DIASPORA",
                     "HOST_COUNTRY", "PROTECTED_STATUS", "EXPULSION", "ROAD_TOLL", "OFF_TOPIC", "GRAVE"):
            with self.subTest(rule=name):
                self.assertEqual(patterns[name], getattr(F, name).pattern)
        self.assertEqual(patterns["GENERIC_HEADLINE"], f"^(?:{F.GENERIC_HEADLINE.pattern})$")
        for name in ("THEATRES", "THEATRE_FALLBACK"):
            block = source.split(f"const {name} = [", 1)[1].split("];", 1)[0]
            self.assertEqual(F.re.findall(r'\["(\w+)", new RegExp\(String\.raw`([^`]*)`, "gi"\)\]', block),
                             [tuple(rule) for rule in getattr(F, name)])

    def test_a_count_after_hit_is_a_statistic_only_with_a_unit(self):
        for title, level in (("Death toll hits 400 in Gaza", 5), ("Saudi jets hit 40 Houthi positions near Taiz", 4), ("Boats hit 3 tankers in Hormuz", 4)):
            with self.subTest(title=title):
                self.assertEqual(F.severity_of(title), level)
        for title in ("Exports hit eight-month high", "Libya oil output hits 1.4m bpd", "Tadawul turnover hits $2bn"):
            with self.subTest(title=title):
                self.assertLess(F.severity_of(title), 3)

    def test_event_is_off_theatre_only_when_most_of_its_reports_are(self):
        rows = [item("Three killed as bus overturns on highway near Muscat, Oman police say", "Arab News", "https://a.example/1"),
                item("Drone strike hits Saudi refinery at Ras Tanura", "Reuters", "https://a.example/2")]
        for r in rows:
            r["theatre"] = F.classify_theatre(r["title"], "")
        events = F.enrich(rows, NOW)
        flags = {e["title"]: e.get("offTheatre", False) for e in events}
        self.assertFalse(flags[rows[1]["title"]])
        self.assertEqual([bool(r.get("offTheatre")) for r in rows], [True, False])

    def test_a_record_high_is_not_a_strike(self):
        self.assertLessEqual(F.severity_of("Saudi crude oil exports hit eight-month high in October, data shows"), 2)
        self.assertGreaterEqual(F.severity_of("Drone hits Saudi oil terminal"), 4)
        self.assertGreaterEqual(F.severity_of("Missile hits high-rise in Dubai"), 4)

    def test_drone_shows_are_not_conflict_but_drone_strikes_are(self):
        self.assertNotEqual(F.report_tag("Hatta Winter: light and drone shows", ""), "Conflict")
        self.assertEqual(F.report_tag("Drone strike hits Saudi refinery", ""), "Conflict")

    def test_fireworks_story_gets_no_conflict_weight(self):
        row = item("Hezbollah drone hits border post as fireworks light Beirut", "Al Jazeera English", "https://a.example/w")
        [kept] = F.merge([row], [], NOW)
        self.assertEqual(kept["weight"], 1)
        shows = item("Dubai light and drone shows", "Gulf News", "https://gulfnews.com/uae/dubai/x")
        self.assertEqual(F.merge([shows], [], NOW), [])

    def test_google_news_site_bundle_rejects_stray_outlets(self):
        bundle = F.G + "(site:khaleejtimes.com+OR+site:saudigazette.com.sa)+when:1d"
        self.assertTrue(F.site_bundle_stray(bundle, "Some Syndicator"))
        self.assertFalse(F.site_bundle_stray(bundle, "Saudi Gazette"))
        single = F.G + "site:zawya.com+sukuk+when:1d"
        self.assertFalse(F.site_bundle_stray(single, "Anything"))

    def test_enterprise_digests_are_scored_not_dropped_outright(self):
        self.assertTrue(F.relevance_keep("THIS MORNING: Egypt raises fuel prices as IMF review nears", "EnterpriseAM Egypt", ""))

    def test_ahram_section_suffix_is_stripped(self):
        self.assertTrue(F.relevance_keep("Egypt's inflation slows to 11% in November - Business - Egypt", "Ahram Online (via Google News)", ""))


class CardQuality(unittest.TestCase):
    """Faults seen on the live site on 23 December 2026."""

    def report(self, i, title, hour, summary="", grade="B3", tag="Conflict", source=None):
        t = datetime(2026, 12, 22, tzinfo=timezone.utc) + timedelta(hours=hour)
        return {"title": title, "grade": grade, "summary": summary, "tag": tag, "source": source or f"Outlet {i}", "_ts": t}

    def test_police_round_ups_leave_the_wire(self):
        for title in ("42 wanted suspects and violators arrested in Bneid Al-Gar, Kuwait City campaign",
                      "Kuwait raids Bnied Al-Gar and city shops; wanted persons, visa violators arrested"):
            self.assertFalse(F.editorial_keep(title), title)
        self.assertTrue(F.editorial_keep("Wanted individuals killed in attack on Kuwait border post"))

    def test_year_in_review_is_not_a_serious_event(self):
        for title in ("AI is everywhere, from Iran airstrikes to muddy fields: 2026 in review",
                      "2026 Year in Review: How closure of the Strait of Hormuz disrupted the global economy"):
            self.assertLessEqual(F.severity_of(title), 2, title)
            self.assertFalse(F.digest_eligible({"title": title}))
        self.assertTrue(F.digest_eligible({"title": "US strike in Iraq under review by Congress"}))
        self.assertLessEqual(F.severity_of("Our canal, pipeline, and ports took the traffic in 2026 as Hormuz closed"), 3, "a look back on the year is not a closure today")
        self.assertEqual(F.severity_of("Strait of Hormuz closed after tanker attacks"), 5)

    def test_beirut_port_blast_case_is_politics(self):
        self.assertEqual(F.report_tag("Lebanese ex-president Michel Aoun slams port blast findings", ""), "Politics")
        self.assertEqual(F.report_tag("Port explosion halts tanker loading at Fujairah", ""), "Shipping")

    def test_lead_prefers_its_own_summary_and_a_plain_headline(self):
        rows = [self.report(1, "Middle East latest: Saudi Arabia intercepts Houthi missile", 1, "Text"),
                self.report(2, "GCC Secretary-General Condemns Repeated Iranian Attacks on Kuwait", 2),
                self.report(3, "UAE strongly condemns Iranian missile and drone attack on Kuwait", 3, "The UAE condemned the attack.")]
        self.assertIs(F.lead_report(rows), rows[2])
        rows.append(self.report(4, "Kuwait says air defences responding to missile and drone attack", 4))
        self.assertIs(F.lead_report(rows), rows[3], "the event leads over reactions to it")

    def test_a_news_podcast_gives_way_to_a_report_of_the_event(self):
        rows = [dict(self.report(1, "NYC Rings in 2027, CA Storms, Trump: 'Nothing Imminent' on Iran", 1), url="https://www.bloomberg.com/news/audio/2027-01-01/nyc-rings-in-2027", grade="A2"),
                dict(self.report(2, "Trump says nothing imminent on Iran amid worries of new strikes", 2), grade="B2")]
        self.assertIs(F.lead_report(rows), rows[1])
        self.assertIs(F.lead_report(rows[:1]), rows[0], "with nobody else, the podcast still leads")

    def test_an_independent_headline_leads_over_a_state_agency_and_an_updates_page(self):
        rows = [dict(self.report(1, "Two violating tankers explode in west Hormuz after mines hit", 1, "Text"), label="state"),
                self.report(2, "Middle East war: from Kuwait to Hormuz, the latest updates for residents", 2, "Text"),
                self.report(3, "Third oil tanker hit by mine east of Hormuz", 3)]
        self.assertIs(F.lead_report(rows), rows[2])
        self.assertIs(F.lead_report(rows[:1]), rows[0], "with nobody else, the agency still leads")

    def test_an_arms_sale_is_not_an_attack(self):
        self.assertLessEqual(F.severity_of("US approves $12bn Saudi missile warning system sale"), 3)

    def test_long_story_is_led_from_its_latest_hours(self):
        rows = [self.report(1, "Eisenkot seeks US reset in Trump talks over Iran", 0, "Text")]
        rows += [self.report(i, "Trump says no immediate plan to strike Iran after meeting Eisenkot", 14 + i / 10) for i in range(2, 7)]
        rows.append(self.report(9, "Eisenkot welcomed at Mar-a-Lago", 15))
        self.assertIs(F.lead_report(rows), rows[1])
        self.assertIs(F.lead_report(rows[:4]), rows[0], "a short story keeps its first strong report")

    def test_a_later_toll_in_the_same_words_leads(self):
        rows = [self.report(1, "Saudi airstrike on Mocha kills 10, Houthi media say", 0, "Text"),
                self.report(2, "Yemen's Houthis say Saudi airstrike kills 28 in Mocha", 1, "Text"),
                self.report(3, "Yemen's Houthis say Saudi airstrike kills 37 in Mocha", 9, "Text")]
        self.assertIs(F.lead_report(rows[1:]), rows[2])
        self.assertIs(F.lead_report([rows[1], dict(rows[2], grade="C3")]), rows[1], "a weaker source does not revise the toll")
        self.assertIs(F.lead_report([rows[1], dict(rows[2], label="state")]), rows[1], "a side's own agency does not either")
        self.assertIs(F.lead_report([rows[2], self.report(4, "Yemen's Houthis say Saudi airstrike kills 28 in Mocha", 12)]), rows[2], "a lower count told later does not")
        self.assertIs(F.lead_report(rows[:1] + [rows[2]]), rows[0], "other words are another claim")

    def test_a_new_notice_dates_a_ship_attack_told_in_old_words(self):
        old = self.report(1, "Tanker struck by unknown projectile off Oman's Khasab, UKMTO says", 0)
        again = self.report(2, "Tanker hit by projectile in Strait of Hormuz, UKMTO says", 49)
        talks = self.report(3, "Iran and Oman discuss Strait of Hormuz fees", 49)
        notice = self.report(4, "UKMTO #279 \u00b7 Attack \u00b7 Strait of Hormuz", 48)
        self.assertIs(F.struck_again(old, [old, again], [notice]), again)
        self.assertIs(F.struck_again(old, [old, talks], [notice]), old, "talks on the strait are not the attack")
        self.assertIs(F.struck_again(old, [old, again], [self.report(5, "UKMTO #280 \u00b7 Attack \u00b7 Southern Red Sea", 48)]), old)
        self.assertIs(F.struck_again(old, [old, again], [self.report(6, "UKMTO #278 \u00b7 Attack \u00b7 Strait of Hormuz", 30)]), old, "told too long after the notice")
        self.assertIs(F.struck_again(again, [old, again], [notice]), again)
        gas = self.report(7, "Qatari gas carrier struck by unidentified objects in Strait of Hormuz", 40)
        for title in ("Qatari gas carrier struck in Strait of Hormuz", "India condemns Hormuz ship attack that killed seafarer",
                      "Oil prices jump after tanker hit in Strait of Hormuz", "Iran denies attacking ships in Strait of Hormuz"):
            self.assertIs(F.struck_again(gas, [gas, self.report(8, title, 49)], [notice]), gas, title)

    def test_statement_keeps_only_its_own_speakers_summary(self):
        from maritime_incidents import summary_matches
        head = "GCC Secretary-General Condemns Repeated Iranian Attacks on Kuwait"
        self.assertFalse(summary_matches(head, "The UAE on Tuesday condemned an Iranian attack on Kuwait.", "UAE condemns attack on Kuwait"))
        self.assertTrue(summary_matches(head, "The GCC chief condemned the attack on Kuwait.", "Gulf bloc condemns attack"))
        self.assertTrue(summary_matches(head, "Text from the same report.", head))

    def test_gulf_reports_keep_a_place_on_a_heavy_news_day(self):
        row = lambda i, title, source: {"url": f"https://e.test/{i}", "title": title, "source": source}
        selected = [row(i, f"Israel strikes Gaza {i}", "Busy Outlet") for i in range(20)] + [row(20, "UAE raises rates", "Gulf News")]
        out_of_room = [row(30, "UAE signs oil deal", "Gulf News"), row(31, "Oman budget deficit narrows", "Oman Observer"),
                       row(32, "Bahrain seeks debt refinancing", "GDN"), row(33, "Israel strikes Gaza again", "Busy Outlet")]
        with patch.object(F, "MAX_ITEMS", 21):
            kept = {r["title"] for r in F.gulf_floor(selected, out_of_room, keep=lambda r: r["url"].endswith("/19"))}
        self.assertEqual(len(kept), 21)
        self.assertIn("Bahrain seeks debt refinancing", kept)
        self.assertIn("Oman budget deficit narrows", kept)
        self.assertNotIn("UAE signs oil deal", kept, "the state with least coverage comes first")
        self.assertIn("Israel strikes Gaza 19", kept, "a protected report stays")

    def test_each_gulf_paper_without_a_feed_has_its_own_search(self):
        for host in ("thepeninsulaqatar.com", "kuwaittimes.com", "timesofoman.com", "gdnonline.com"):
            urls = [f[1] for f in F.FEEDS if host in f[1]]
            self.assertEqual(urls, [F.G + f"site:{host}+when:2d"])



class FeedConfig(unittest.TestCase):
    def test_gulf_news_is_kept_through_section_feeds(self):
        urls = {f[1] for f in F.FEEDS if f[0] == "Gulf News"}
        self.assertEqual(urls, {"https://gulfnews.com/stories.rss?section=" + s for s in ("world", "uae", "business")})
        self.assertNotIn("https://gulfnews.com/feed", {f[1] for f in F.FEEDS})

    def test_removed_and_forbidden_routes_are_absent(self):
        names = {f[0] for f in F.FEEDS}
        urls = [f[1] for f in F.FEEDS]
        self.assertNotIn("AGBI", names)
        self.assertFalse(any("alarabiya" in u and not u.startswith(F.G) for u in urls))
        self.assertEqual([u for u in urls if "sudantribune.com" in u and not u.startswith(F.G)],
                         ["https://sudantribune.com/feed/"])
        self.assertFalse(any("timesofisrael.com" in u and not u.startswith(F.G) for u in urls))

    def test_every_direct_outlet_is_trusted_and_google_news_is_last_resort(self):
        excluded_from_open_search = {"IRNA", "Mehr News", "Syria Direct", "The Syrian Observer", "Jordan News",
                       "Palestine News Network", "Yemen Online", "Sana'a Center", "+972 Magazine", "The Public Source",
                       "The Spectator Index", "News of Bahrain", "IraqiNews", "Echorouk", "UN Press",
                       "African Manager", "The North Africa Post", "Radio Tamazuj", "Africanews"}
        self.assertFalse(excluded_from_open_search & F.TRUSTED_OUTLETS)
        for f in F.FEEDS:
            if f[0] != "GN":
                self.assertIn(F.norm_src(f[0]), F.TRUSTED_OUTLETS | excluded_from_open_search | {"Bloomberg", "Radio Dabanga", "The Africa Report", "Semafor", "OFSI",
                                                                       "UN News", "Gulf News", "CSIS", "The Cairo Review", "EnterpriseAM Egypt",
                                                                       "EnterpriseAM UAE", "EnterpriseAM KSA", "OilPrice", "BBC News", "France 24",
                                                                       "Middle East Economic Digest", "Amwaj.media", "Atlantic Council"}, f[0])
        self.assertEqual(set(F.GN_FALLBACK.values()), {"Sudan Tribune", "Arab News", "Morocco World News", "Enab Baladi",
                         "Arabian Business", "+972 Magazine", "News of Bahrain", "Offshore Energy", "The New Arab",
                         "The North Africa Post"})
        for url, outlet in F.GN_FALLBACK.items():
            host = F.FALLBACK_HOSTS[outlet]
            self.assertEqual([f[1] for f in F.FEEDS if f[0] == "GN" and host in f[1]], [url])
            self.assertEqual(url, F.G + "site:" + host + "+when:2d")
        for dropped in ("english.aawsat.com", "middleeasteye.net", "iranwire.com", "hurriyetdailynews.com", "libyaherald.com"):
            self.assertFalse(any(dropped in f[1] for f in F.FEEDS if f[0] == "GN"), dropped)

    def test_new_direct_feeds_have_the_planned_grades(self):
        grades = {f[0]: f[3] for f in F.FEEDS if f[0] != "GN"}
        for name, grade in {"Asharq Al-Awsat": "B3", "Khaleej Times": "B3", "The Jerusalem Post": "B3", "Saudi Gazette": "C3",
                            "Anadolu Agency": "C3", "IranWire": "C3", "Kurdistan24": "C3", "Hurriyet Daily News": "C3",
                            "Libya Herald": "C3"}.items():
            self.assertEqual(grades[name], grade, name)
        self.assertIn("Anadolu Agency", F.STATE)
        self.assertIn("IranWire", F.PARTISAN)

    def test_source_aliases_fold_google_news_names_onto_direct_feed_names(self):
        for alias, name in {"ASHARQ AL-AWSAT English": "Asharq Al-Awsat", "Anadolu Ajansı": "Anadolu Agency",
                            "Hürriyet Daily News": "Hurriyet Daily News", "Jerusalem Post": "The Jerusalem Post"}.items():
            self.assertEqual(F.norm_src(alias), name)
            self.assertIn(name, {f[0] for f in F.FEEDS if f[0] != "GN"})


class DirectFirst(unittest.TestCase):
    def test_google_news_fallback_runs_only_while_the_direct_feed_fails(self):
        [fallback] = [f for f in F.FEEDS if F.GN_FALLBACK.get(f[1]) == "Arab News"]
        [direct] = [f for f in F.FEEDS if f[0] == "Arab News"]
        healthy = {F.feed_key(direct): {"fails": 0, "lastOk": F.iso(NOW)}}
        failing = {F.feed_key(direct): {"fails": 3, "lastOk": F.iso(NOW - timedelta(days=2))}}
        self.assertFalse(F.wanted(fallback, healthy, NOW))
        self.assertTrue(F.wanted(fallback, failing, NOW))
        self.assertTrue(F.wanted(fallback, {}, NOW))
        self.assertTrue(F.wanted(direct, healthy, NOW))
        for url, name in F.GN_FALLBACK.items():
            self.assertIn(url, [f[1] for f in F.FEEDS])
            self.assertIn(name, {f[0] for f in F.FEEDS if f[0] != "GN"})

    def test_fallback_uses_current_failure_and_requires_verifiable_publisher(self):
        direct = next(f for f in F.FEEDS if f[0] == "+972 Magazine")
        mirror = next(f for f in F.FEEDS if F.GN_FALLBACK.get(f[1]) == direct[0])
        title = "Israel approves new military operation in Gaza"
        [entry] = F.parse(f"""<rss><channel><item>
          <title>{title} - +972 Magazine</title><pubDate>{F.iso(NOW)}</pubDate>
          <link>https://news.google.com/rss/articles/id</link>
          <source url="https://www.972mag.com">+972 Magazine</source>
        </item></channel></rss>""")
        entries = [entry, dict(entry, src="Reuters"), dict(entry, src=None),
                   dict(entry, srcUrl="https://972mag.com.example"), dict(entry, srcUrl=None),
                   dict(entry, link="https://example.org/not-google")]
        key = F.feed_key(direct)
        health = {key: {"lastOk": F.iso(NOW - timedelta(minutes=15)), "fails": 0}}
        with patch.object(F, "FEEDS", [mirror, direct]), patch.object(F, "get", side_effect=[
            (direct, None, "HTTP 403"), (mirror, entries, ""),
            (direct, [dict(entry, title=title, link="https://www.972mag.com/gaza")], "")
        ]) as get:
            rows, reachable, attempted = F.collect(NOW, health)
            self.assertEqual((reachable, attempted), (1, 2))
            self.assertEqual(health[key]["status"], "failed")
            self.assertEqual(health[key]["error"], "HTTP 403")
            self.assertEqual(health[key]["fallback"]["candidates"], 1)
            self.assertEqual(health[F.feed_key(mirror)]["excluded"]["publisher"], 5)
            [row] = F.merge(rows, [], NOW)
            self.assertEqual((row["source"], row["label"]), ("+972 Magazine (via Google News)", "analysis"))
            self.assertFalse(F.news_url_allowed(row, F.Holds(titles=[F.title_key(title)])))
            recovered, _, attempted = F.collect(NOW + timedelta(minutes=15), health)
            self.assertEqual((get.call_count, attempted), (3, 1))
            self.assertNotIn("fallback", health[key])
            self.assertTrue(health[F.feed_key(mirror)]["standby"])
            self.assertEqual(F.independent_sources(rows + recovered), [direct[0]])
            self.assertEqual([r["source"] for r in F.merge(recovered, rows, NOW)], [direct[0]])

    def test_failed_fallback_leaves_direct_outage_visible(self):
        direct = next(f for f in F.FEEDS if f[0] == "Arabian Business")
        mirror = next(f for f in F.FEEDS if F.GN_FALLBACK.get(f[1]) == direct[0])
        health = {}
        with patch.object(F, "FEEDS", [direct, mirror]), patch.object(F, "get", side_effect=[
            (direct, None, "HTTP 403"), (mirror, None, "timeout")
        ]):
            self.assertEqual(F.collect(NOW, health), ([], 0, 2))
        stats = health[F.feed_key(direct)]
        self.assertEqual((stats["status"], stats["fallback"]["status"]), ("failed", "failed"))
        self.assertEqual((stats["error"], stats["fallback"]["error"]), ("HTTP 403", "timeout"))

    def test_google_news_copies_of_a_working_direct_outlet_are_dropped(self):
        rows = [
            item("Houthis claim drone attack", "Asharq Al-Awsat", "https://english.aawsat.com/1"),
            item("Houthis claim drone attack", "Asharq Al-Awsat (via Google News)", "https://news.google.com/rss/articles/a"),
            item("Gulf markets mixed", "Reuters (via Google News)", "https://news.google.com/rss/articles/b"),
        ]
        kept = F.prefer_direct(rows, {"Asharq Al-Awsat"})
        self.assertEqual([r["url"] for r in kept], ["https://english.aawsat.com/1", "https://news.google.com/rss/articles/b"])

    def test_a_report_published_page_by_page_is_listed_once(self):
        rows = [
            item("A new security strategy for the Gulf Arab states | Conclusion", "Chatham House (via Google News)", "https://g/1"),
            item("A new security strategy for the Gulf Arab states | Acknowledgments", "Chatham House (via Google News)", "https://g/2"),
            item("A new security strategy for the Gulf Arab states | Summary", "Chatham House (via Google News)", "https://g/3"),
            item("Iran talks resume | Reuters", "Reuters", "https://r/1"),
        ]
        kept = F.collapse_report_sections(rows)
        self.assertEqual([r["title"] for r in kept], ["A new security strategy for the Gulf Arab states", "Iran talks resume | Reuters"])

    def test_paid_placements_and_publisher_promos_are_removed(self):
        self.assertFalse(F.reader_safe_title("No Torah on Christmas Eve. Here's why. - Sponsored Content"))
        self.assertTrue(F.reader_safe_title("Saudi sponsored talks resume in Jeddah"))
        summary = F.clean_summary("The IMF said exports were at zero. For all the latest headlines, follow our Google News "
                                  "channel online or via the app. Inflation is above 80 percent.", "IMF on Iran")
        self.assertNotIn("Google News", summary)
        self.assertIn("Inflation is above 80 percent", summary)


    def test_live_blog_promo_removed_before_clipping_and_on_retained_rows(self):
        body = "Two women were killed after shrapnel fell near Riyadh, Saudi Civil Defence said."
        promo = "[ Editor’s Note: Follow Khaleej Times live blog for the latest regional developments] "
        self.assertEqual(F.clean_summary(promo + body, "Debris in Riyadh", 90), body)
        self.assertEqual(F.usable_summary(promo + body), body)
        correction = "[Editor's Note: The earlier death toll was incorrect.] " + body
        self.assertEqual(F.usable_summary(correction), correction)


class Freshness(unittest.TestCase):
    def test_atom_uses_original_publication_and_article_url(self):
        [row] = F.parse(b'''<feed xmlns="http://www.w3.org/2005/Atom">
          <entry><title>Iran talks continue</title>
          <link rel="related" href="https://example.com/other"/>
          <link rel="alternate" href="https://example.com/article"/>
          <updated>2026-11-29T08:00:00Z</updated>
          <published>2026-11-28T12:00:00Z</published></entry>
        </feed>''')
        self.assertEqual(row["date"], "2026-11-28T12:00:00Z")
        self.assertEqual(row["link"], "https://example.com/article")

    def test_xml_error_response_is_not_a_reachable_feed(self):
        with self.assertRaises(ValueError):
            F.parse(b"<Error><Code>AccessDenied</Code></Error>")

    def test_new_headlines_are_tracked_without_moving_existing_observations(self):
        old = item("Iran and Oman reopen regional trade talks", "Reuters", "https://a.example/1",
                   firstSeenAt="2026-11-29T07:52:00Z")
        sent_again = item("Iran and Oman reopen regional trade talks", "Reuters", old["url"]+"?utm_source=rss")
        new = item("Israel and Jordan discuss regional security", "Reuters", "https://a.example/2")
        future = item("Saudi Arabia sets interest rate", "Reuters", "https://a.example/3", minutes=-6)
        rows = {F.canonical_url(row["url"]): row for row in F.merge([new, sent_again, future], [old], NOW)}
        self.assertEqual(rows[old["url"]]["firstSeenAt"], old["firstSeenAt"])
        self.assertEqual(rows[new["url"]]["firstSeenAt"], F.iso(NOW))
        self.assertNotIn(future["url"], rows)

    def test_lifestyle_dateline_does_not_create_regional_relevance(self):
        noise = item("Deputy minister pledges aid for former cricketer", "Gulf News",
                     "https://gulfnews.com/sport/cricket/1")
        noise["summary"] = "Dubai: The deputy minister paid for treatment of an Indian sports player."
        statecraft = item("Saudi sovereign fund invests in global football", "Gulf News",
                         "https://gulfnews.com/sport/football/1")
        self.assertEqual([row["url"] for row in F.merge([noise, statecraft], [], NOW)], [statecraft["url"]])


class Cooldown(unittest.TestCase):
    def test_backoff_doubles_and_resets(self):
        f = ("Test", "https://feed.example/rss", "regional", "B3")
        health = {}
        F.note_health(f, health, NOW, False, "timeout")
        self.assertTrue(F.due(f, health, NOW))  # one failure: retried next run
        F.note_health(f, health, NOW, False, "timeout")
        self.assertFalse(F.due(f, health, NOW + timedelta(minutes=14)))
        self.assertTrue(F.due(f, health, NOW + timedelta(minutes=15)))
        F.note_health(f, health, NOW, False, "timeout")
        self.assertFalse(F.due(f, health, NOW + timedelta(minutes=29)))
        for _ in range(10):
            F.note_health(f, health, NOW, False, "timeout")
        self.assertTrue(F.due(f, health, NOW + timedelta(hours=6)))  # capped at 6 hours
        F.note_health(f, health, NOW, True)
        self.assertTrue(F.due(f, health, NOW))
        self.assertEqual(health[F.feed_key(f)]["fails"], 0)


class OutletFilter(unittest.TestCase):
    def test_non_english_script_headlines_are_not_retained_or_translated(self):
        rows = [item("طهران تعلن عن محادثات جديدة", "Example", "https://example.test/1")]
        self.assertEqual(F.merge(rows, [], NOW), [])
        self.assertFalse(F.reader_safe_title(rows[0]["title"]))

    def test_untrusted_open_search_items_are_dropped_on_merge(self):
        kept = F.merge([], [
            item("Israeli strike kills two in Gaza, officials say", "ABC7 Chicago (via Google News)", "https://abc7.example/1"),
            item("Israeli strike kills two in Gaza, officials say", "Reuters (via Google News)", "https://reuters.example/1"),
        ], NOW)
        self.assertEqual([x["source"] for x in kept], ["Reuters (via Google News)"])

    def test_routine_supervision_is_removed_from_retained_headlines(self):
        rows = [
            item("DFSA fines a Dubai broker over cross-border payments", "DFSA", "https://a.example/1", regulator=True),
            item("Sharjah Court upholds DIFC Courts jurisdiction clause", "Clyde & Co", "https://a.example/2"),
            item("FATF President commends UAE compliance roundtable", "Gulf News", "https://a.example/3"),
            item("Saudi Capital Market Authority launches licensing consultation", "Arab News", "https://a.example/4"),
            item("Saudi regulator approves licensing rules", "SAMA", "https://a.example/5"),
        ]
        self.assertEqual(F.merge([], rows, NOW), [])

    def test_statecraft_and_structural_economic_changes_remain(self):
        rows = [
            item("UAE eases rules for financial free zones to do business on mainland", "The National", "https://a.example/1"),
            item("Saudi Central Bank holds policy rates steady", "Saudi Central Bank", "https://a.example/2"),
            item("OFAC targets Iranian shadow banking and money laundering network", "OFAC", "https://a.example/3"),
            item("Morocco signs trade agreement with Gulf partners", "Reuters", "https://a.example/4"),
            item("Israeli far-right minister hails first death penalty sought against Palestinian", "France 24", "https://a.example/5"),
        ]
        self.assertEqual({x["url"]: x["tag"] for x in F.merge(rows, [], NOW)}, {
            "https://a.example/1": "Markets",
            "https://a.example/2": "Markets",
            "https://a.example/3": "Sanctions",
            "https://a.example/4": "Markets",
            "https://a.example/5": "Politics",
        })

    def test_generic_recap_is_hidden_but_titled_market_transmission_is_kept(self):
        recap = item("Morning recap", "Middle East Eye", "https://a.example/recap",
                     summary="Iran and Gulf shipping face further disruption as the war continues.")
        rates = item("ECB May Conclude December Rate Hike Is Warranted", "Bloomberg", "https://a.example/rates",
                     summary="The European Central Bank cited elevated prices and the Iran war.")
        [row] = F.merge([rates], [recap], NOW)
        self.assertEqual((row["url"], row["tag"]), (rates["url"], "Markets"))

    def test_infrastructure_procurement_requires_a_material_decision(self):
        tender = item("Morocco tenders Casablanca airport airfield packages", "MEED", "https://a.example/tender")
        other = item("Five tips for Morocco airport passengers", "MEED", "https://a.example/tips")
        [row] = F.merge([tender, other], [], NOW)
        self.assertEqual((row["url"], row["theatre"], row["tag"]), (tender["url"], "libya", "Markets"))

    def test_collector_applies_the_gate_to_publishers(self):
        feed = ("The National", "https://feed.example/rss", "regional", "B3")
        rows = [
            {"title": "CBUAE fines UAE bank for compliance failures", "link": "https://a.example/1", "date": F.iso(NOW)},
            {"title": "Saudi Arabia lifts foreign ownership restrictions", "link": "https://a.example/2", "date": F.iso(NOW)},
        ]
        with patch.object(F, "FEEDS", [feed]), patch.object(F, "get", return_value=(feed, rows, "")):
            kept, reachable, attempted = F.collect(NOW, {})
        self.assertEqual([x["url"] for x in kept], ["https://a.example/2"])
        self.assertEqual((reachable, attempted), (1, 1))


class WireIntelligence(unittest.TestCase):
    def test_houthi_strike_on_jazan_is_tagged(self):
        countries, entities = F.tag_geo("Houthis strike Jazan refinery")
        self.assertIn("SA", countries)
        self.assertIn("YE", countries)
        self.assertIn("Houthis", entities)
        self.assertGreaterEqual(F.severity_of("Houthis strike Jazan refinery"), 4)

    def test_title_mentions_come_before_summary_mentions(self):
        countries, _ = F.tag_geo("Kuwait fines bank", "The lender also operates in Egypt and Qatar.")
        self.assertEqual(countries[0], "KW")
        self.assertEqual(set(countries), {"KW", "EG", "QA"})

    def test_short_uppercase_terms_are_case_sensitive(self):
        self.assertEqual(F.tag_geo("UAE central bank cuts rates")[0], ["AE"])
        self.assertEqual(F.tag_geo("Let us discuss the issue")[0], [])

    def test_severity_scale(self):
        self.assertEqual(F.severity_of("Iranian missile attack kills 60 in Tehran"), 5)
        self.assertEqual(F.severity_of("Two oil tankers hit sea mines in Strait of Hormuz"), 4)
        self.assertEqual(F.severity_of("OFAC designates Iran oil network"), 3)
        self.assertEqual(F.severity_of("Saudi Arabia and Qatar sign defence agreement"), 2)
        self.assertEqual(F.severity_of("Emirates NBD posts record profit"), 1)
        self.assertLessEqual(F.severity_of("Why Iranian missile attack matters", label="analysis"), 2)

    def test_age_in_a_headline_is_not_a_casualty_count(self):
        self.assertLess(F.severity_of("Warren Buffett died on Tuesday at 96", "Buffett died at 96."), 3)

    def test_source_types(self):
        self.assertEqual(F.source_type({"source": "Reuters (via Google News)", "label": "aggregator"}), "wire")
        self.assertEqual(F.source_type({"source": "UN News", "label": "official"}), "official")
        self.assertEqual(F.source_type({"source": "Middle East Eye", "label": "partisan"}), "partisan")
        self.assertEqual(F.source_type({"source": "Crisis Group", "label": "analysis"}), "analysis")
        self.assertEqual(F.source_type({"source": "Gulf News (via Google News)", "label": "aggregator"}), "aggregator")
        self.assertEqual(F.source_type({"source": "Gulf News", "label": "regional"}), "regional")

    def test_missing_gazetteer_degrades_to_untagged_items(self):
        F._GAZ_CACHE.clear()
        try:
            self.assertIsNone(F.load_gazetteer("/nonexistent/gazetteer.json"))
            with patch.object(F, "GAZETTEER_PATH", "/nonexistent/gazetteer.json"):
                self.assertEqual(F.tag_geo("Houthis strike Jazan", gaz=None), ([], []))
        finally:
            F._GAZ_CACHE.clear()

    def test_enrich_clusters_reworded_reports_and_ranks_events(self):
        rows = F.group_stories([
            item("Iran says tanker catches fire after hitting sea mine in Strait of Hormuz", "Reuters", "https://a.example/1",
                 "B2", minutes=40, theatre="hormuz", tag="Shipping", label="global"),
            item("Tanker catches fire after hitting a mine in Hormuz, Iranian state media says", "Al Jazeera English",
                 "https://a.example/2", "B3", minutes=20, theatre="hormuz", tag="Shipping"),
            item("Saudi Arabia and Qatar sign defence cooperation agreement", "Gulf News", "https://a.example/3",
                 "B3", minutes=15, theatre="gulf", tag="Diplomacy"),
        ])
        events = F.enrich(rows, NOW)
        keys = {r["url"]: r["eventKey"] for r in rows}
        self.assertEqual(keys["https://a.example/1"], keys["https://a.example/2"])
        self.assertNotEqual(keys["https://a.example/1"], keys["https://a.example/3"])
        self.assertEqual(len(events), 2)
        top = events[0]
        self.assertEqual(top["key"], keys["https://a.example/1"])
        self.assertEqual(top["size"], 2)
        self.assertEqual(top["severity"], 4)
        self.assertEqual(top["grades"], {"B2": 1, "B3": 1})
        self.assertEqual(top["gradeMix"], "1\u00d7B2 \u00b7 1\u00d7B3")
        self.assertEqual(top["title"], "Iran says tanker catches fire after hitting sea mine in Strait of Hormuz")
        self.assertEqual(set(top["sources"]), {"Reuters", "Al Jazeera English"})
        self.assertEqual(top["items"], ["https://a.example/1", "https://a.example/2"])
        self.assertEqual([t["url"] for t in top["timeline"]], top["items"])
        self.assertTrue(all("_toks" not in r and "_ts" not in r for r in rows))
        self.assertEqual({"IR"}, set(top["countries"]))

    def test_events_carry_impact_milestones_and_an_evidence_label(self):
        rows = F.group_stories([
            item("Tanker attacked in Gulf of Aden, Brent rises", "Reuters", "https://a.example/1", "B2", minutes=50,
                 theatre="redsea", tag="Shipping", label="global"),
            item("Tanker attacked in Gulf of Aden, two dead", "Al Jazeera English", "https://a.example/2", "B3", minutes=35,
                 theatre="redsea", tag="Shipping"),
            item("Tanker attacked in Gulf of Aden, four dead", "Gulf News", "https://a.example/3", "B3", minutes=20,
                 theatre="redsea", tag="Shipping"),
        ])
        event = F.enrich(rows, NOW)[0]
        self.assertEqual(event["impact"]["theatre"], "redsea")
        self.assertEqual(event["impact"]["geo"]["layer"], "shipping")
        self.assertEqual(event["impact"]["tv"], "redsea")
        self.assertIn("brent", [m["id"] for m in event["impact"]["markets"]])
        self.assertTrue(event["impact"]["scenarios"])
        kinds = {t["url"]: t["kind"] for t in event["timeline"]}
        self.assertEqual(kinds["https://a.example/1"], "first")
        self.assertIn("confirmation", kinds.values())
        self.assertEqual(event["timeline"][-1]["delta"], "deaths 2 to 4")
        self.assertEqual(event["evidence"]["label"], F.news_index.evidence_label(event["evidence"]))
        self.assertTrue(event["evidence"]["label"])
        self.assertEqual(event["primaryRecords"], [])

    def test_a_headline_reporting_a_toll_names_no_speaker(self):
        self.assertEqual(F.attributed_speaker("Tanker Sinks After Attack Off Djibouti, Multiple Casualties Reported"), "")
        self.assertEqual(F.attributed_speaker("Iran Says 2 Oil Tankers Hit Naval Mines in Strait of Hormuz"), "Iran")

    def test_events_rank_by_gulf_exposure_without_changing_which_items_are_kept(self):
        def event(title, factors=None):
            with patch.dict(F.EXPOSURE_FACTOR, factors or {}):
                row = item(title, "Gulf News", "https://a.example/x", minutes=30,
                           theatre=F.classify_theatre(title, ""), tag=F.report_tag(title, ""))
                events = F.enrich(F.group_stories([row]), NOW)
            self.assertEqual(len(events), 1)
            return events[0]
        kuwait = event("Missile attack hits oil facility in Kuwait")
        flat = event("Missile attack hits oil facility in Kuwait", {"gulf-direct": 1.0})
        self.assertEqual(kuwait["exposure"], "gulf-direct")
        self.assertAlmostEqual(kuwait["score"] / flat["score"], F.EXPOSURE_FACTOR["gulf-direct"], places=2)
        self.assertEqual(event("Missile attack hits oil facility in Iraq")["exposure"], "gulf-transmission")
        self.assertEqual(event("Israeli strike kills five in Gaza")["exposure"], "regional")
        self.assertTrue(F.GCC_STATES.issuperset({"AE", "SA", "QA", "KW", "OM", "BH"}))
        self.assertLess(F.EXPOSURE_FACTOR["gulf-direct"], 1.5)

    def test_severity_follows_the_main_clause_and_the_consequence(self):
        gold = {
            "US ends Temporary Protected Status designation for Lebanese nationals despite war": (1, 2),
            "Police seize smuggled cigarettes worth $2m at Jebel Ali": (1, 2),
            "Coalition denies Houthi claim of attack on Saudi oil facility": (1, 2),
            "Qatar Blames Iran for LNG Tanker Attack as Gulf Shipping Risks Mount": (4, 5),
            "Saudi Air Defenses Destroy Two Drones Launched at Riyadh": (4, 5),
            "Iran claims it shot down a US drone over the Gulf": (1, 3),
            "AP finds traces of a massacre in Sudan": (1, 3),
            "US blockade has deprived Iran of over $35 billion in oil revenue, CENTCOM chief says": (1, 3),
            "Elbit Systems sells UK drone engine plant": (1, 2),
            "Iran must be 'strangled economically' by US blockade, says former adviser": (1, 2),
            "US Treasury designates Houthi procurement network": (3, 5),
        }
        for title, (lo, hi) in gold.items():
            with self.subTest(title=title):
                self.assertTrue(lo <= F.severity_of(title) <= hi, (title, F.severity_of(title)))

    def test_severity_gold_set(self):
        """About 100 headlines, mostly real ones from the feed, each with the range a reader would expect."""
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures", "severity_gold.json")
        with open(path, encoding="utf8") as f:
            rows = json.load(f)["headlines"]
        self.assertGreaterEqual(len(rows), 100)
        misses = [(r["title"], F.severity_of(r["title"]), r["min"], r["max"]) for r in rows
                  if not r["min"] <= F.severity_of(r["title"]) <= r["max"]]
        self.assertEqual(misses, [])

    def test_topic_typology_leaves_little_in_other(self):
        cases = {
            "Eisenkot promises new chapter for Israel after ousting PM": "Politics",
            "European leaders congratulate Israel's new premier": "Politics",
            "Lawmakers approve budget transition plan": "Politics",
            "Liberman says will reinstate orders to curb West Bank settler violence": "Conflict",
            "Arms smuggled into Sudan through mercenary networks": "Conflict",
            "France and China call for unconditional reopening of Strait of Hormuz": "Shipping",
            "$150 million fuel grant to support power plants in Yemen": "Energy",
            "Dozens still missing after flooding in Kurdistan": "Humanitarian",
        }
        for title, want in cases.items():
            with self.subTest(title=title):
                self.assertEqual(F.report_tag(title, ""), want)

    def test_explainers_go_to_research_not_the_bin(self):
        for title in ("What is the Strait of Hormuz and why does it matter?", "Will Iran close the Strait of Hormuz?",
                      "Who is Gadi Eisenkot, Israel's new prime minister?", "Hormuz shipping: what we know so far"):
            with self.subTest(title=title):
                self.assertTrue(F.wire_noise(title))
                self.assertTrue(F.wire_background(title))
        for title in ("Former minister dies aged 82", "Hanukkah celebrations held in Abu Dhabi",
                      "FirstFT: Oil prices slip as traders weigh Gulf supply", "Saudi Arabia raises oil output"):
            with self.subTest(title=title):
                self.assertFalse(F.wire_background(title))
        self.assertFalse(F.wire_background("Will Iran close the Strait of Hormuz?", "analysis"))
        now = datetime(2026, 12, 11, 12, tzinfo=timezone.utc)
        row = F.background_row({"title": "What is the Strait of Hormuz?", "source": "Reuters (via Google News)",
                                "url": "https://example.com/a", "publishedAt": "2026-12-11T08:00:00Z", "tag": "Shipping"})
        self.assertEqual((row["org"], row["label"], row["topics"]), ("Reuters", "background", ["Shipping"]))
        old = dict(row, title="What is OPEC+?", publishedAt="2026-12-01T08:00:00Z")
        self.assertEqual([r["title"] for r in F.merge_background([row, dict(row)], [old], now)], [row["title"]])

    def test_noise_gate_drops_explainers_features_and_seasonal_items(self):
        for title in ("What is the Strait of Hormuz and why does it matter?",
                      "FirstFT: Oil prices slip as traders weigh Gulf supply",
                      "Archaeologists uncover medieval mosque in Oman",
                      "Hanukkah celebrations held in Abu Dhabi",
                      "Everything you need to know about the Dubai air taxi",
                      "Will Iran close the Strait of Hormuz?",
                      "Former minister dies aged 82",
                      "Gulf banks boost lending - Sponsored"):
            with self.subTest(title=title):
                self.assertTrue(F.wire_noise(title) or F.SPONSORED.search(title), title)
        for title in ("Houthi drone attack hits Saudi oil facility",
                      "UAE central bank raises base rate by 25 basis points",
                      "Commander killed in Israeli strike on Beirut dies of wounds"):
            with self.subTest(title=title):
                self.assertFalse(F.wire_noise(title), title)
        self.assertFalse(F.wire_noise("Can OPEC+ hold the line on output?", "analysis"))

    def test_summaries_that_repeat_the_headline_or_are_junk_are_left_blank(self):
        title = "Saudi air defences down Houthi drones targeting Riyadh"
        self.assertEqual(F.usable_summary("Saudi air defences down Houthi drones targeting Riyadh.", title), "")
        self.assertEqual(F.usable_summary("Read more.", title), "")
        kept = "The coalition said two drones were intercepted before dawn and no damage was reported in the capital."
        self.assertEqual(F.usable_summary(kept, title), kept)

    def test_evidence_is_said_in_plain_words(self):
        lead = {"title": "Missile hits tanker off Fujairah", "grade": "B2", "label": "regional"}
        partisan = {"title": "Missile hits tanker off Fujairah", "grade": "D4", "label": "partisan"}
        self.assertEqual(F.evidence_of([lead, dict(lead, grade="A1")], lead, 2)["status"], "confirmed")
        self.assertEqual(F.evidence_of([lead], lead, 1)["status"], "reported")
        self.assertEqual(F.evidence_of([partisan], partisan, 1)["status"], "claimed")
        claim = dict(lead, title="Houthis claim missile hit tanker off Fujairah")
        self.assertEqual(F.evidence_of([claim, lead], claim, 2)["status"], "claimed")
        official = dict(lead, label="official", source="UKMTO", url="https://www.ukmto.org/notice")
        self.assertTrue(F.evidence_of([official], official, 1)["official"])

    def test_a_serious_north_african_story_leads_a_quiet_gulf_day(self):
        rows = [
            item("Libya's NOC declares force majeure as armed group shuts Sharara oil field", "Reuters",
                 "https://a.example/l1", "A2", minutes=30, theatre="libya", tag="Energy"),
            item("Libya's Sharara oil field shut, force majeure declared", "Bloomberg",
                 "https://b.example/l2", "A2", minutes=40, theatre="libya", tag="Energy"),
            item("Dubai hosts fintech conference", "Gulf News", "https://d.example/g", "C3", minutes=20,
                 theatre="gulf", tag="Markets"),
            item("Saudi Arabia approves new tourism visa rules", "Arab News", "https://e.example/s", "C3",
                 minutes=25, theatre="gulf", tag="Politics"),
        ]
        events = F.enrich(F.group_stories(rows), NOW)
        self.assertEqual(events[0]["theatre"], "libya")
        self.assertEqual(events[0]["origin"], "libya")

    def test_an_event_keeps_where_it_happened_apart_from_who_it_affects(self):
        rows = [item("Knesset votes in Eisenkot as prime minister; UAE and Saudi Arabia react", "Reuters",
                     "https://a.example/k", "A2", minutes=20, theatre="levant", tag="Politics"),
                item("Eisenkot sworn in as Israel's prime minister after Knesset vote", "Bloomberg",
                     "https://b.example/k", "A2", minutes=25, theatre="levant", tag="Politics")]
        [event] = F.enrich(F.group_stories(rows), NOW)
        self.assertEqual(event["origin"], "levant")
        self.assertEqual(event["exposure"], "gulf-direct")

    def test_a_statement_carried_widely_confirms_the_statement_not_the_incident(self):
        said = {"title": "Iran Says 2 Oil Tankers Hit Naval Mines in Strait of Hormuz", "grade": "B2",
                "label": "regional", "source": "Reuters"}
        other = dict(said, title="Iran says two oil tankers hit naval mines", source="Bloomberg", grade="A1")
        evidence = F.evidence_of([said, other], said, 5)
        self.assertEqual((evidence["status"], evidence["speaker"]), ("attributed", "Iran"))
        # Not a mine: only one side says what hit a ship, so newsrooms cannot confirm that (test_claims.py).
        plain = dict(said, title="Two oil tankers sink in Strait of Hormuz")
        evidence = F.evidence_of([plain, other], plain, 2)
        self.assertEqual(evidence["status"], "confirmed")
        self.assertEqual(evidence["confirmers"], ["Bloomberg", "Reuters"])
        self.assertEqual(evidence["outlets"], 2)
        self.assertNotIn("speaker", evidence)

    def test_only_a_named_speaker_counts_as_attribution(self):
        cases = {
            "Iran Says 2 Oil Tankers Hit Naval Mines in Strait of Hormuz": "Iran",
            "Gulf attacks wipe out October's oil supply recovery, IEA says": "IEA",
            "UN to delay poll on next leader, sources say": "Unnamed sources",
            "Trump congratulates Israel's new PM Eisenkot, Axios reports": "Axios",
            "Gaza floods claim child's life as UN raises alarm": "",
            "Coalition rejects claims of strikes": "",
            "DDoS attacks surge 173% in Q3, says new report": "",
            "China congratulates new Israeli leader, says 'willing to work together'": "",
            "UK-Led Delegation Report Urges Action": "",
            "Knesset votes in Eisenkot as prime minister": "",
        }
        for title, speaker in cases.items():
            with self.subTest(title=title):
                self.assertEqual(F.attributed_speaker(title), speaker)

    def test_the_material_label_follows_the_lead_headline(self):
        rows = [item("Saudi Crown Prince cancels G20 plans amid strife with Houthis", "Reuters",
                     "https://a.example/g20", "B2", minutes=20, theatre="redsea", tag="Politics")]
        events = F.enrich(F.group_stories(rows), NOW)
        self.assertEqual(len(events), 1)
        self.assertNotEqual((events[0].get("material") or {}).get("kind"), "gcc-security")

    def test_regional_rate_decisions_are_recognised_however_they_are_named(self):
        def profile(title):
            countries, _ = F.tag_geo(title, "")
            return F.recognise(title, countries, "regional")
        uae = profile("UAE central bank hikes base rate by 25 basis points")
        self.assertEqual((uae["type"], uae["subject"], uae["stage"]), ("rate-decision", "AE", "reported-result"))
        saudi = profile("Saudi Arabia raises repo and reverse repo rates by 25 basis points")
        self.assertEqual((saudi["type"], saudi["subject"]), ("rate-decision", "SA"))
        fed = profile("Egypt: Federal Reserve raises interest rates in final meeting of 2026")
        self.assertEqual((fed["type"], fed["subject"]), ("rate-decision", "US"))
        self.assertIsNone(profile("Thousands fed in Gaza as rates of hunger climb"))
        self.assertGreaterEqual(F.severity_of("UAE central bank hikes base rate by 25 basis points"), 3)
        self.assertGreaterEqual(F.severity_of("CBUAE moves in step with the Fed with a 25 bps hike"), 3)

    def test_statements_about_events_elsewhere_are_not_the_event(self):
        self.assertLessEqual(F.severity_of("UAE strongly condemns assassination attempt on Colombian President"), 2)
        self.assertLessEqual(F.severity_of("Qatar welcomes ceasefire agreement in Sudan"), 2)
        self.assertGreaterEqual(F.severity_of("Saudi Arabia condemns attack that killed 12 in Riyadh"), 3)

    def test_material_events_for_gulf_readers_rank_higher_and_are_marked(self):
        rows = [
            item("Houthi drone attack hits gas station in Saudi Arabia's Khamis Mushait", "Reuters",
                 "https://a.example/1", "B2", minutes=30, theatre="redsea", tag="Conflict"),
            item("Lebanon postpones cabinet meeting after protests", "Reuters", "https://a.example/2", "B2",
                 minutes=30, theatre="lebanon", tag="Diplomacy"),
            item("Saudi Arabia raises repo and reverse repo rates by 25 basis points", "Saudi Gazette",
                 "https://a.example/3", "C3", minutes=30, theatre="gulf", tag="Markets"),
            item("Clashes reported near Kuwait border post", "Unknown Blog", "https://a.example/4", "C3",
                 minutes=30, theatre="gulf", tag="Conflict"),
            item("EU to sanction Iran over cyber attacks", "Arab News", "https://a.example/5", "B3",
                 minutes=30, theatre="iran", tag="Sanctions"),
            item("US Treasury sanctions Iran oil shipping network", "Reuters", "https://a.example/6", "B2",
                 minutes=30, theatre="iran", tag="Sanctions"),
        ]
        events = {e["title"]: e for e in F.enrich(rows, NOW)}
        attack = events[rows[0]["title"]]
        self.assertEqual(attack["material"], {"kind": "gcc-security", "label": "GCC security", "gulf": True})
        self.assertNotIn("material", events[rows[1]["title"]])
        self.assertEqual(events[rows[2]["title"]]["material"]["kind"], "rate-decision")
        self.assertTrue(events[rows[2]["title"]]["material"]["gulf"])
        # A single weakly graded report is not enough to call an event material.
        self.assertNotIn("material", events[rows[3]["title"]])
        self.assertNotIn("material", events[rows[4]["title"]])
        designation = events[rows[5]["title"]]["material"]
        self.assertEqual((designation["kind"], designation["gulf"]), ("sanctions", False))
        with patch.object(F, "MATERIAL_RANK_FACTOR", 1.0):
            plain = {e["title"]: e for e in F.enrich([dict(r) for r in rows[:1]], NOW)}
        self.assertAlmostEqual(attack["score"] / plain[rows[0]["title"]]["score"], F.MATERIAL_RANK_FACTOR, places=2)

    def test_developments_follow_vote_lifecycle_without_crossing_countries_or_repeating_wires(self):
        rows = [
            item("Iraq parliament to vote on installing a new government", "Reuters", "https://a.example/1",
                 "B2", minutes=90, theatre="iraq"),
            item("Iraq lawmakers debate confidence vote on new government", "Reuters (via Google News)",
                 "https://a.example/2", "B2", minutes=60, theatre="iraq"),
            item("Iraq parliament approves the new cabinet", "Al Jazeera English", "https://a.example/3",
                 "B3", minutes=10, theatre="iraq"),
            item("Lebanon parliament convenes for confidence vote", "BBC News", "https://a.example/4",
                 "B2", minutes=30, theatre="lebanon"),
            item("Iraq cabinet resigns after political crisis", "BBC News", "https://a.example/5",
                 "B2", minutes=40, theatre="iraq"),
        ]
        events = F.enrich(rows, NOW)
        self.assertEqual(len(events), 3)
        result = events[0]
        self.assertEqual(result["title"], rows[2]["title"])
        self.assertEqual(result["development"]["stage"], "reported-result")
        self.assertEqual(result["items"], [row["url"] for row in rows[:3]])
        self.assertEqual({e["development"]["type"] for e in events}, {"government-formation", "government-fall"})

    def test_ceasefire_and_rate_decision_paths_require_related_evidence(self):
        rows = [
            item("Egypt central bank to vote on interest rates", "Reuters", "https://a.example/1", minutes=90,
                 theatre="nile"),
            item("Egypt central bank cuts interest rates", "BBC News", "https://a.example/2", minutes=15,
                 theatre="nile"),
            item("Sudan ceasefire negotiations begin", "BBC News", "https://a.example/3", minutes=40,
                 theatre="sudan"),
            item("Sudan ceasefire agreement signed", "Reuters", "https://a.example/4", minutes=35, theatre="sudan",
                 summary="The agreement calls for opening humanitarian crossings."),
            item("Sudan ceasefire violations reported", "BBC News", "https://a.example/5", minutes=10,
                 theatre="sudan"),
            item("Iran threatens further strikes after warning", "Bloomberg", "https://a.example/6", minutes=5,
                 theatre="iran"),
        ]
        events = F.enrich(rows, NOW)
        profiles = {ev["development"]["type"]: ev["development"] for ev in events if ev.get("development")}
        egypt = profiles["rate-decision"]
        self.assertEqual(egypt["stage"], "reported-result")
        self.assertIn("Rates and financing", [path["title"] for path in egypt["paths"]])
        sudan = profiles["ceasefire"]
        self.assertEqual(sudan["stage"], "reported-result")
        self.assertEqual([(path["title"], path["source"]["url"]) for path in sudan["paths"]],
                         [("Humanitarian access", rows[3]["url"])])
        self.assertEqual(rows[3]["eventKey"], rows[2]["eventKey"])
        self.assertNotEqual(rows[3]["eventKey"], rows[4]["eventKey"])

    def test_cluster_links_aliases_when_incident_terms_match(self):
        rows = [
            item("Lebanon postpones cabinet meeting after Hizbollah blocks roads", "Financial Times",
                 "https://a.example/1", "B2", theatre="lebanon"),
            item("Hezbollah supporters block roads in bid to disrupt Lebanese cabinet meeting", "The National",
                 "https://a.example/2", "B3", theatre="lebanon"),
            item("Hezbollah criticises Lebanon's new central bank governor", "BBC News",
                 "https://a.example/3", "B2", theatre="lebanon"),
        ]
        F.enrich(rows, NOW)
        self.assertEqual(rows[0]["eventKey"], rows[1]["eventKey"])
        self.assertNotEqual(rows[0]["eventKey"], rows[2]["eventKey"])

    def test_a_tracked_vote_and_plain_reports_of_its_outcome_are_one_event(self):
        # 11 Dec 2026: the Knesset vote was tracked as a development while "Eisenkot replaces Netanyahu"
        # reports formed their own event, so one story showed twice on Today.
        rows = [
            item("Israel's parliament set to vote to approve Eisenkot's new government", "Middle East Eye",
                 "https://a.example/1", "B3", minutes=600, theatre="levant", tag="Politics"),
            item("Israel's Eisenkot ousts Netanyahu, takes power with fragile new government", "Reuters",
                 "https://a.example/2", "B2", minutes=500, theatre="levant", tag="Politics", label="global"),
            item("Eisenkot ousts Netanyahu as prime minister, promising new chapter for Israel", "AFP",
                 "https://a.example/3", "B2", minutes=300, theatre="levant", tag="Politics", label="global"),
            item("Israel's Eisenkot unseats Netanyahu as prime minister after narrow vote", "Bloomberg",
                 "https://a.example/4", "B2", minutes=200, theatre="levant", tag="Politics", label="global"),
            item("Eisenkot ousts Netanyahu as Israel's prime minister", "Al Jazeera English",
                 "https://a.example/5", "B3", minutes=100, theatre="levant", tag="Politics"),
            item("Coalition destroys two Houthi drones targeting Riyadh", "Arab News", "https://a.example/6",
                 "B3", minutes=50, theatre="redsea", tag="Conflict"),
        ]
        # The live feed holds hundreds of reports, which is what makes the names of this story's actors rare words.
        topics = ["Oman port volumes", "Kuwait budget talks", "Bahrain bond sale", "Egypt wheat tender", "Iraq power grid",
                  "Qatar LNG contract", "Jordan water deal", "Morocco rail link", "Turkey lira slide", "Syria aid convoy",
                  "Lebanon bank audit", "Sudan refugee camp", "Libya oil field", "Tunisia IMF loan", "Algeria gas pipeline",
                  "Dubai airport traffic", "Abu Dhabi fund stake", "Riyadh metro opening", "Doha stock index",
                  "Muscat tourism push"]
        filler = [item(f"{topic} update number {i}", "Gulf News", f"https://b.example/{i}", minutes=30 + i,
                       theatre="gulf", tag="Markets") for i, topic in enumerate(topics)]
        events = F.enrich(rows + filler, NOW)
        keys = {r["eventKey"] for r in rows[:5]}
        self.assertEqual(len(keys), 1, [(r["title"], r["eventKey"]) for r in rows])
        self.assertNotEqual(rows[5]["eventKey"], rows[0]["eventKey"])
        israel = next(e for e in events if e["key"] in keys)
        self.assertEqual(israel["size"], 5)
        # The outcome leads, not a headline from before the vote.
        self.assertNotIn("set to vote", israel["title"])

    def test_a_report_joins_its_own_event_whatever_it_was_first_filed_with(self):
        # The third report was filed with the second, which is about something else. It belongs with the first.
        rows = [
            item("Iran closes schools in more than half of provinces to save energy", "Reuters",
                 "https://a.example/1", "B2", minutes=300, theatre="iran", tag="Energy", story="s1"),
            item("Rubio defends US pressure on Tehran as winter shortages bite", "Al Arabiya English",
                 "https://a.example/2", "B2", minutes=100, theatre="iran", tag="Energy", story="s2"),
            item("Tehran closes schools in more than half of provinces to save energy", "Al Arabiya English",
                 "https://a.example/3", "B3", minutes=90, theatre="iran", tag="Energy", story="s2"),
        ]
        F.enrich(rows, NOW)
        self.assertEqual(rows[0]["eventKey"], rows[2]["eventKey"])
        self.assertNotEqual(rows[0]["eventKey"], rows[1]["eventKey"])

    def test_neighbouring_stories_about_one_actor_stay_apart_when_joining(self):
        rows = [
            item("Saudi air defences destroy two Houthi drones launched at Riyadh", "Arab News",
                 "https://a.example/1", "B3", minutes=120, theatre="redsea", tag="Conflict"),
            item("Coalition destroys two Houthi drones targeting Riyadh, southern region", "Saudi Gazette",
                 "https://a.example/2", "B3", minutes=100, theatre="redsea", tag="Conflict"),
            item("Coalition rejects Houthi allegations over Sanaa University strike", "Arab News",
                 "https://a.example/3", "B3", minutes=60, theatre="redsea", tag="Conflict"),
            item("Saudi-led coalition denies Houthi claims of strikes on Sanaa University", "Gulf News",
                 "https://a.example/4", "B3", minutes=40, theatre="redsea", tag="Conflict"),
        ]
        F.enrich(rows, NOW)
        self.assertEqual(rows[0]["eventKey"], rows[1]["eventKey"])
        self.assertEqual(rows[2]["eventKey"], rows[3]["eventKey"])
        self.assertNotEqual(rows[0]["eventKey"], rows[2]["eventKey"])

    def test_a_roundup_headline_does_not_lead_an_event(self):
        # 11 Dec 2026: a roundup naming the change of Israeli government led the Saudi-Houthi strikes event.
        rows = [
            item("Middle East conflict: Eisenkot replaces Netanyahu as Israel PM; Saudi Arabia-Houthi strikes escalate",
                 "Gulf News", "https://a.example/1", "B3", minutes=300, theatre="redsea", tag="Conflict", story="s1"),
            item("Houthis threaten retaliation after Saudi strikes on Yemen following Riyadh tower attack", "Gulf News",
                 "https://a.example/2", "B3", minutes=200, theatre="redsea", tag="Conflict", story="s1"),
            item("Saudi air defences destroy two drones launched at Riyadh", "Asharq Al-Awsat",
                 "https://a.example/3", "B3", minutes=100, theatre="redsea", tag="Conflict", story="s1"),
        ]
        for row in rows:
            row.update(eventKey="one", _ts=F.to_utc(row["t"]))
        event, = F.build_events([{"members": rows, "identity": None}], NOW)
        self.assertEqual(event["title"], rows[1]["title"])
        for title in ("Stocks Tumble on AI Concerns, Eisenkot Unseats Netanyahu, More",
                      "Eisenkot wins vote to become Israel's new prime minister, and other Mideast news"):
            self.assertTrue(F.ROUNDUP_TITLE.search(title), title)
        self.assertIsNone(F.ROUNDUP_TITLE.search("Saudi Air Defenses Destroy Two Drones Launched at Riyadh, Southern Region"))

    def test_events_are_capped_and_serialisable(self):
        rows = [item(f"Houthi drone attack number {i} hits tanker near Aden port {i}", "Gulf News", f"https://a.example/n{i}",
                     minutes=i) for i in range(1, 90)]
        events = F.enrich(rows, NOW)
        self.assertLessEqual(len(events), F.MAX_EVENTS)
        import json
        json.dumps(events)


class Hardening(unittest.TestCase):
    def test_title_hold_withholds_mirror_copies(self):
        key = F.title_key("Tanker attacked near Hormuz, crew evacuated - Reuters")
        holds = F.Holds({"https://a.example/x"}, {key})
        self.assertFalse(F.news_url_allowed({"url": "https://news.google.com/rss/articles/CBMi123",
                                             "title": "Tanker attacked near Hormuz, crew evacuated - Gulf News"}, holds))
        self.assertTrue(F.news_url_allowed({"url": "https://b.example/y", "title": "Unrelated headline about markets today"}, holds))

    def test_casualty_count_ignores_ages(self):
        self.assertEqual(F.casualty_count("Three sisters aged 35, 25 and 19 were killed in a crash"), 0)
        self.assertEqual(F.casualty_count("19 killed in strike"), 19)

    def test_transitional_is_not_shipping(self):
        import re
        pattern = dict(F.TAGS)["Shipping"]
        self.assertIsNone(re.search(pattern, "Syria's Transitional Justice Court rules", re.I))
        self.assertIsNotNone(re.search(pattern, "Tankers transit the strait", re.I))

    def test_decompression_bomb_is_rejected(self):
        import gzip
        bomb = gzip.compress(b"0" * 5_000_000)
        with self.assertRaises(F.FetchError):
            F.bounded_decompress(bomb, "gzip", limit=1_000_000)
        self.assertEqual(F.bounded_decompress(gzip.compress(b"ok"), "gzip"), b"ok")
        with self.assertRaises(F.FetchError):
            F.bounded_decompress(b"not gzip", "gzip")

    def test_feed_with_entity_declaration_is_rejected(self):
        with self.assertRaises(ValueError):
            F.parse(b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "b">]><rss></rss>')

    def test_redirect_to_http_or_private_host_blocked(self):
        import urllib.error
        import urllib.request
        handler = F.SafeRedirect()
        req = urllib.request.Request("https://a.example/feed")
        for target in ("http://a.example/feed", "https://127.0.0.1/feed", "file:///etc/passwd"):
            with self.assertRaises(urllib.error.URLError):
                handler.redirect_request(req, None, 302, "Found", {}, target)


if __name__ == "__main__":
    unittest.main()


def test_refresh_publishes_wire_with_and_without_evidence(tmp_path, monkeypatch):
    import news_evidence
    import regional_news

    regional = {"health": [], "items": [{"title": "أنباء من ليبيا", "url": "https://example.org/ar"}]}
    monkeypatch.setattr(regional_news, "collect", lambda *args, **kwargs: regional)

    target = tmp_path / "feed.json"
    monkeypatch.setattr(F, "FEED_OUT", str(target))
    monkeypatch.setattr(F, "held_news_urls", lambda: F.Holds())
    now = F.iso(datetime.now(timezone.utc))
    report = item(
        "Libya election commission extends voter registration", "Associated Press",
        "https://apnews.com/article/polling", t=now, publishedAt=now,
        summary="Libya's election commission extended voter registration through Sunday after receiving requests from several municipalities.",
    )
    monkeypatch.setattr(F, "collect", lambda *_: ([report], len(F.FEEDS), len(F.FEEDS)))
    F.refresh_headlines()
    doc = json.loads(target.read_text())
    assert doc["newsEvidenceSchema"] == 2
    assert doc["guideWithdrawals"] == {}
    assert doc["regional"] == regional
    assert doc["count"] == 1 and len(doc["items"]) == 1
    stamp = json.loads((tmp_path / "feed-stamp.json").read_text())
    assert stamp == {key: doc[key] for key in ("checkedAt", "lastSuccessfulCheck")}
    assert "example.org/ar" not in (tmp_path / "news.json").read_text()
    assert doc["items"][0]["approvedUpdate"]["claimId"] in doc["briefClaimIds"]

    def fail(*_):
        raise ValueError("bad evidence")

    monkeypatch.setattr(news_evidence, "prepare", fail)
    F.refresh_headlines()
    degraded = json.loads(target.read_text())
    assert degraded["items"][0]["title"] == doc["items"][0]["title"]
    assert "approvedUpdate" not in degraded["items"][0]
    assert degraded["briefClaimIds"] == []
    assert "regional" not in degraded


def test_a_hold_also_covers_background_reading(tmp_path, monkeypatch):
    import regional_news

    target = tmp_path / "feed.json"
    now = F.iso(datetime.now(timezone.utc))
    rows = [F.background_row(item(title, "Reuters", url, t=now, publishedAt=now)) for title, url in (
        ("What is the Strait of Hormuz?", "https://example.org/held"), ("What is the Rafah crossing?", "https://example.org/fine"))]
    report = item("Libya election commission extends voter registration", "Associated Press", "https://apnews.com/article/polling",
                  t=now, publishedAt=now)
    target.write_text(json.dumps({"items": [], "background": rows}))
    monkeypatch.setattr(regional_news, "collect", lambda *args, **kwargs: {"health": [], "items": []})
    monkeypatch.setattr(F, "FEED_OUT", str(target))
    monkeypatch.setenv("MENA_HELD_NEWS_URLS", '["https://example.org/held"]')
    monkeypatch.setattr(F, "collect", lambda *_: ([report], len(F.FEEDS), len(F.FEEDS)))
    F.refresh_headlines()
    assert [row["url"] for row in json.loads(target.read_text())["background"]] == ["https://example.org/fine"]


def test_digest_peak_and_clock():
    keep, meta = F.digest_decision({}, (0, 0), (4, 100), NOW, "a")
    assert keep
    later = NOW + timedelta(hours=1)
    keep, meta = F.digest_decision(meta, (4, 100), (4, 80), later, "a")
    assert keep and meta["peak"] == 100 and meta["peakAt"] == F.iso(NOW)
    for breadth, count in [(4, 64), (3, 200), (5, 79)]:
        assert not F.digest_decision(meta, (4, 80), (breadth, count), later, "a")[0]
    assert F.digest_decision(meta, (4, 80), (4, 64), NOW + timedelta(hours=6, seconds=1), "a")[0]
    assert F.digest_decision(meta, (4, 80), (1, 1), later, "b")[0]
    assert F.digest_decision(meta, (4, 80), (1, 1), NOW, "a")[0]


def test_digest_outage_rollback_and_expiration(tmp_path, monkeypatch):
    target = tmp_path / "feed.json"
    monkeypatch.setattr(F, "FEED_OUT", str(target))
    monkeypatch.setattr(F, "held_news_urls", lambda: F.Holds())
    now = datetime.now(timezone.utc)
    previous = item("Libya election commission extends voter registration", "Associated Press",
                    "https://apnews.com/article/polling", t=F.iso(now), theatre="libya")
    stamp = F.iso(now - timedelta(minutes=20))
    previous["incidentKey"] = "incident:old"
    doc = dict(lastSuccessfulCheck=stamp, updated=stamp, items=[previous],
               health={F.feed_key(F.FEEDS[0]): {"validator": "a"}})
    target.write_text(json.dumps(doc))
    monkeypatch.setattr(F, "collect", lambda *_: ([], 0, len(F.FEEDS)))
    F.refresh_headlines()
    stale = json.loads(target.read_text())
    assert stale["coverage"]["servedStale"] and stale["count"] == 1
    assert stale["updated"] == stale["lastSuccessfulCheck"] == stamp
    assert stale["coverage"]["staleAgeSeconds"] >= 1200
    assert "incidentLinks" not in stale and "incidentKey" not in stale["items"][0]
    assert "validator" not in stale["health"][F.feed_key(F.FEEDS[0])]
    stale["digestGuard"]["acceptedAt"] = F.iso(now - timedelta(hours=7))
    target.write_text(json.dumps(stale))
    F.refresh_headlines()
    expired = json.loads(target.read_text())
    assert expired["coverage"]["state"] == "unavailable"
    assert not expired["items"] and not expired["events"]


def test_digest_no_restoration_after_hold_or_correction():
    row = item("Libya election commission extends voter registration", "Associated Press",
               "https://apnews.com/article/polling", theatre="libya")
    doc = dict(lastSuccessfulCheck=F.iso(NOW), items=[row])
    assert not F.protect_digest(doc, [], False, F.iso(NOW), F.Holds([row["url"]]), {})[0]
    fixed = dict(row, title="Libya election commission cancels voter registration")
    assert F.protect_digest(doc, [fixed], True, F.iso(NOW), F.Holds(), {})[0] == [fixed]
    assert not F.protect_digest(doc, [fixed], True, F.iso(NOW), F.Holds(), {}, failed=True)[0]


def test_news_sitemap_uses_news_metadata_only():
    body = """<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"
        xmlns:n="http://www.google.com/schemas/sitemap-news/0.9" xmlns:i="urn:image">
        <url><loc>https://example.com/story</loc><lastmod>2026-12-12</lastmod>
        <i:image><i:loc>https://example.com/image</i:loc><i:title>Picture</i:title></i:image>
        <n:news><n:publication><n:language>en</n:language></n:publication>
        <n:publication_date>2026-12-10T10:00:00Z</n:publication_date>
        <n:title>Jordan &amp; Egypt sign agreement</n:title></n:news></url>
        <url><loc>https://example.com/other</loc></url></urlset>"""
    assert F.parse(body) == [{"title": "Jordan & Egypt sign agreement", "link": "https://example.com/story",
                              "date": "2026-12-10T10:00:00Z"}]
    for bad in (body.replace(">en<", ">ar<"), body.replace("n:publication_date", "lastmod"),
                body.replace("/story", "/opinion/article"), body.replace("https://", "javascript:")):
        assert F.parse(bad) == []


def test_state_feeds_cannot_displace_regional_selection():
    topics = ["fuel exports", "water tariffs", "shipping insurance", "border crossings", "power cuts",
              "trade talks", "bank transfers", "uranium enrichment", "gas prices", "tax reform",
              "state loans", "budget cuts"]
    rows = [item(f"Iran parliament debates {topic}", "IRNA",
                 f"https://en.irna.ir/news/{n}", label="state") for n, topic in enumerate(topics)]
    merged = F.merge(rows, [], NOW)
    assert len(merged) == 8 and all(r["label"] == "state" for r in merged)


def test_review_slot_requires_exact_content_and_still_respects_cap(monkeypatch):
    from news_evidence import review_anchor_version
    monkeypatch.setattr(F, "PER_SOURCE", 1)
    newer = item("Iran parliament debates water tariffs", "Jordan News", "https://example.org/new")
    older = item("Egypt government approves fuel subsidies", "Jordan News", "https://example.org/old", minutes=90)
    anchor = F.merge([older], [], NOW)[0]
    reviews = {older["url"]: {"anchor": {"contentVersion": review_anchor_version(anchor)}}}
    assert [r["url"] for r in F.merge([newer], [anchor], NOW, reviews)] == [older["url"]]
    changed = dict(older, title="Egypt government rejects fuel subsidies")
    assert [r["url"] for r in F.merge([newer, changed], [anchor], NOW, reviews)] == [newer["url"]]
    assert [r["url"] for r in F.merge([newer], [anchor], NOW)] == [newer["url"]]


def test_legacy_link_upgrade_only_for_verified_publisher():
    entry = dict(link="http://yemenonline.info/middle-east/14824", title="[Yemen news")
    fixed = F.publisher_entry("Yemen Online", entry)
    assert fixed == dict(link="https://yemenonline.info/middle-east/14824", title="Yemen news")
    assert not F.canonical_url(F.publisher_entry("Other", entry)["link"])
    for host in ("yemenonline.info.example.com", "yemenonline.info@evil.example"):
        bad = dict(entry, link=f"http://{host}/middle-east/14824")
        assert not F.canonical_url(F.publisher_entry("Yemen Online", bad)["link"])


def test_low_volume_regional_feed_retains_one_slot_without_reviving_expired_rows(monkeypatch):
    monkeypatch.setattr(F, "MAX_ITEMS", 2)
    reports = [
        item("Iran parliament debates fuel subsidies", "Jordan News", "https://example.org/1", minutes=2),
        item("Egypt government approves water tariffs", "Jordan News", "https://example.org/2", minutes=20),
        item("Syria government announces new election date", "The Syrian Observer", "https://example.org/3", minutes=3600),
        item("Yemen cabinet approves national budget", "Yemen Online", "https://example.org/4", minutes=5000),
    ]
    assert [x["url"][-1] for x in F.merge(reports, [], NOW)] == ["1", "3"]
    reports[2]["label"] = "state"
    assert [x["url"][-1] for x in F.merge(reports, [], NOW)] == ["1", "2"]


class ContextOrdering(unittest.TestCase):
    def test_rate_uses_unique_direct_unblocked_articles(self):
        rows = [item("Story", "Desk", str(i)) for i in range(6)]
        rows += [rows[0], item("Relay", "Desk (via Google News)", "relay")]
        with patch("news_evidence.extract_update", side_effect=lambda r: (r["url"] if r["url"] != "4" else "", "")):
            scores = F.context_priority(rows, {"5"})
            self.assertEqual(scores, {str(i): 4/15 for i in range(4)})
            self.assertEqual(F.context_priority(rows[:1], set()), {"0": 0})

    def test_only_equivalent_slots_move(self):
        rows = [item("Report", src, str(i)) for i, src in enumerate("ABABABA")]
        rows[4]["grade"] = "A1"
        rows[5]["t"] = F.iso(NOW - timedelta(hours=3))
        actual = F.prefer_context(rows, {"3": .1, "4": .5, "5": .6, "6": .2})
        self.assertEqual([r["url"] for r in actual], list("0163452"))


def test_pitch_coverage_cannot_escalate_a_cluster():
    for title in ("13 year old Iranian girl invades pitch to hug favourite player",
                  "Iran girl hailed over Tehran pitch invasion to hug player",
                  "Iranian pitch invader meets favourite player"):
        assert not F.relevance_decision(title, "Al Jazeera English")[0]
        assert F.wire_noise(title)
        assert F.severity_of(title) == 1
        assert not F.tidy([item(title, "Al Jazeera English", "https://example.org/a")])


def test_real_violence_and_uncertainty():
    for title in ("Iranian troops invade Iraq", "Iran launches full-scale invasion of Iraq",
                  "Missile strike on Tehran football stadium kills 60"):
        assert F.relevance_decision(title, "Al Jazeera English")[0]
        assert F.severity_of(title) == 5
    assert F.severity_of("Iran claims its troops invade Iraq") <= 3
    assert F.severity_of("Blast in Tehran kills two in suspected assassination") == 4
    assert F.severity_of("Pitch invasion leaves 12 injured in Tehran") == 3


def test_ap_reprints_are_one_origin():
    reports = [item("Iran raises oil prices", outlet, "https://example.org/"+outlet,
                    summary="TEHRAN (AP) — The government announced new prices.")
               for outlet in ("Daily", "Times")]
    F.enrich(F.group_stories(reports), NOW)
    assert F.independent_sources(reports) == ["Associated Press"]


def test_spectator_index_parse_cleanup_and_corroboration_isolation():
    xml = b"""<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel><title>@spectatorindexen.bsky.social</title>
      <item><link>https://bsky.app/profile/spectatorindexen.bsky.social/post/abc1</link>
        <description>BREAKING: &#x1F1EE;&#x1F1F7; Iran's Revolutionary Guard says it will soon break US blockade</description>
        <pubDate>21 Dec 2026 12:25 +0000</pubDate></item>
      <item><link>https://bsky.app/profile/spectatorindexen.bsky.social/post/abc2</link>
        <description>Nuclear reactors.&#xA;&#xA;United States: 94&#xA;China: 66&#xA;France: 57&#xA;Iran: 1</description>
        <pubDate>21 Dec 2026 08:01 +0000</pubDate></item>
    </channel></rss>"""
    parsed = F.parse(xml)
    assert len(parsed) == 2
    assert parsed[0]["title"].startswith("BREAKING:")
    assert parsed[0]["snippet"] == ""
    cleaned_news = F.publisher_entry("The Spectator Index", parsed[0])
    assert cleaned_news["title"] == "Iran's Revolutionary Guard says it will soon break US blockade"
    assert not cleaned_news["title"].startswith("BREAKING:")
    cleaned_trivia = F.publisher_entry("The Spectator Index", parsed[1])
    assert cleaned_trivia["title"] == ""
    # STRICTEST blocks weak trivia mentions even with CONFLICT_ACTOR
    assert not F.relevance_decision("Iran population list", "The Spectator Index")[0]
    assert F.relevance_decision(cleaned_news["title"], "The Spectator Index")[0]
    # Corroboration isolation: 1 newsroom + The Spectator Index must NOT become confirmed
    m1 = dict(item("Oil tanker struck in Strait of Hormuz", "Gulf News", "https://gulfnews.com/t1", grade="B3", label="regional"), _ts=NOW, eventKey="ev1")
    m2 = dict(item("Oil tanker struck in Strait of Hormuz", "The Spectator Index", "https://bsky.app/profile/spectatorindexen.bsky.social/post/t2", grade="C3", label="aggregator"), _ts=NOW, eventKey="ev1")
    ev = F.build_events([{"identity": None, "members": [m1, m2]}], NOW)[0]
    assert ev["evidence"]["status"] != "confirmed"
    assert ev["evidence"]["independentCount"] == 1
    assert F.evidence_of([m1, m2], m1, 2)["status"] != "confirmed"



class WireCoverage(unittest.TestCase):
    def test_local_and_official_routes_are_distinct_and_google_mirrors_are_fallback_only(self):
        self.assertEqual(len(F.FEEDS), len({F.feed_key(feed) for feed in F.FEEDS}))
        for outlet in ("African Manager", "Echorouk", "Arab Times", "News of Bahrain", "The North Africa Post",
                       "IraqiNews", "Morocco World News", "Offshore Energy", "UN Press"):
            [feed] = [row for row in F.FEEDS if row[0] == outlet]
            self.assertTrue(feed[1].startswith("https://"))
            self.assertEqual(feed[3], "A2" if outlet == "UN Press" else "C3")
        self.assertEqual(sum(row[0] == "UN News" for row in F.FEEDS), 2)
        self.assertIn("Morocco World News", F.GN_FALLBACK.values())

    def test_each_input_is_accounted_for_before_deduplication(self):
        [feed] = [row for row in F.FEEDS if row[0] == "African Manager"]
        base = dict(title="Tunisia’s royalties from Algerian gas transit continue to shrink",
                    date=F.iso(NOW), link="https://en.africanmanager.com/energy")
        entries = [base, dict(base, date=F.iso(NOW - timedelta(days=4))), dict(base, date="invalid"),
                   dict(base, link=""), dict(base, title="Italy opens a new trade office"),
                   dict(base, title="Tunisia: Annual festival returns"), dict(base, title="Kuwait drug cases: arrests")]
        health = {}
        with patch.object(F, "FEEDS", [feed]), patch.object(F, "get", return_value=(feed, entries, "")):
            reports, _, _ = F.collect(NOW, health)
        [stats] = health.values()
        self.assertEqual(stats["entries"], stats["candidates"] + stats["invalidDates"] + sum(stats["excluded"].values()))
        self.assertEqual(stats["excluded"], dict(expired=1, invalidLink=1, no_title_anchor=1, hard_exclude=1, editorial=1))
        self.assertEqual(stats["latestPublishedAt"], F.iso(NOW))
        self.assertEqual([(x["theatre"], x["tag"]) for x in reports], [("libya", "Energy")])

    def test_stale_direct_document_does_not_disable_discovery(self):
        [feed] = [row for row in F.FEEDS if row[0] == "Morocco World News"]
        [fallback] = [row for row in F.FEEDS if F.GN_FALLBACK.get(row[1]) == feed[0]]
        entry = dict(title="Morocco approves national budget", date=F.iso(NOW - timedelta(hours=71, minutes=59)),
                     link="https://www.moroccoworldnews.com/budget")
        health = {}
        def fetch(_, cache):
            if cache:
                cache["unchanged"] = True
                return feed, [], ""
            cache["ETag"] = "test"
            return feed, [entry], ""
        later = NOW + timedelta(minutes=15)
        with patch.object(F, "FEEDS", [feed]), patch.object(F, "get", side_effect=fetch):
            F.collect(NOW, health)
            self.assertFalse(F.wanted(fallback, health, NOW))
            F.collect(later, health)
            self.assertTrue(F.wanted(fallback, health, later))
        [stats] = health.values()
        self.assertEqual((stats["status"], stats["excluded"], stats["candidates"]), ("expired", {"expired": 1}, 0))

    def test_direct_country_coverage_survives_a_busy_cycle(self):
        # Older news from the same outlet can be the only report on Kuwait.
        rows = [item(f"Iran approves budget measure {i}", f"Outlet {i % 4}", f"https://example.org/{i}", minutes=i)
                for i in range(30)]
        # Avoid duplicate folding so the reserve pool is actually exercised.
        for i, row in enumerate(rows):
            row["title"] = f"Iran budget {i}project {i}finance {i}proposal {i}debate"
        rows.extend([item("Kuwait cabinet approves tax reform", "Outlet 1", "https://example.org/kw", minutes=300),
                     item("Bahrain parliament adopts new budget", "Outlet 2", "https://example.org/bh", minutes=5000)])
        with patch.object(F, "MAX_ITEMS", 25):
            result = F.merge(rows, [], NOW)
        self.assertEqual(len(result), 25)
        self.assertEqual(result[-1]["url"], "https://example.org/kw")
        self.assertNotIn("https://example.org/bh", [r["url"] for r in result])

    def test_legal_followup_is_not_a_new_maritime_emergency(self):
        for title in ("Lebanese judge issues long-awaited indictment over 2020 port blast",
                      "2020 Beirut port blast: Lebanon arrests former army chief, senior officers",
                      "Lebanon's ex-president Aoun among officials targeted in 2020 Beirut port blast indictment",
                      "Lebanon arrests top former officials over Beirut port blast",
                      "Beirut Port: Arrest Warrants Issued for Senior Security Officials"):
            summary = "Families of more than 200 people killed in the explosion in 2020 await justice."
            self.assertEqual(F.severity_of(title, summary), 2, title)
            self.assertEqual(F.report_tag(title, summary), "Politics", title)
        self.assertGreaterEqual(F.severity_of("Missile strike hits Beirut port, kills 50 after arrests"), 4)
        self.assertEqual(F.tag_geo("Ex-president Aoun referred to parliament")[1], ["Michel Aoun"])
        self.assertEqual(F.tag_geo("Michel Aoun and President Joseph Aoun")[1], ["Michel Aoun", "Joseph Aoun"])
        self.assertNotIn("Joseph Aoun", F.tag_geo("Aoun speaks")[1])

    def test_conflicting_targets_survive_every_clustering_pass(self):
        pairs = [
            ("Coalition vows firm response after Houthi drone strikes Jeddah gas facility",
             "Coalition Vows Response to Houthi Attack on Jazan Port"),
            ("Ship ablaze at Yemeni port after reported Saudi-led strike",
             "Saudi Port Attacked as Houthis Step Up Strikes on Facilities"),
        ]
        for left, right in pairs:
            self.assertTrue(F.conflict(left, right))
            rows = [item(t, f"Outlet {i}", f"https://example.org/{i}", theatre="redsea", story="same")
                    for i, t in enumerate((left, right))]
            F.enrich(rows, NOW)
            self.assertNotEqual(rows[0]["eventKey"], rows[1]["eventKey"])
        self.assertFalse(F.conflict("Missile hits Jizan port", "Missile strikes Jazan port"))

    def test_new_routes_do_not_mislead_the_reader(self):
        self.assertEqual(F.classify_theatre("Erdoğan discusses defence budget", ""), "turkey")
        self.assertTrue(F.relevance_keep("Algeria caps cash transactions at 1 million dinars"))
        self.assertEqual(F.report_tag("Tunisia increases olive oil exports", ""), "Markets")
        self.assertTrue(F.wire_noise("sna-iran-16112019"))
        self.assertTrue(F.wire_noise("Kurdistan 17-12-2026"))
        self.assertTrue(F.wire_noise("Israel"))

    def test_recycled_notes_require_a_new_evidence_check(self):
        row = item("Kuwait cabinet approves new budget", "Arab Times", "https://example.org/budget",
                   auto=True, why="Old text", whyBy="ai", tagBy="ai", theatreBy="ai", aiOverrides={"tag": "Energy"})
        [merged] = F.merge([], [row], NOW)
        self.assertTrue({"why", "whyBy", "tagBy", "theatreBy", "aiOverrides"}.isdisjoint(merged))
        row["whyBy"] = "editor"
        [merged] = F.merge([], [row], NOW)
        self.assertEqual(merged["why"], "Old text")

def test_khaleej_retries_truncated_xml_once_without_reusing_validators(monkeypatch):
    from io import BytesIO

    feed = next(f for f in F.FEEDS if f[0] == "Khaleej Times")
    truncated = b"<rss><channel><item><title><![CDATA[Incomplete"
    complete = b"<rss><channel><item><title>Full article</title><link>https://www.khaleejtimes.com/uae/story</link></item></channel></rss>"
    requests, responses = [], [truncated, complete, truncated, truncated]

    import safe_http
    from urllib.response import addinfourl

    def fetch(handler, request):
        requests.append(dict(request.header_items()))
        response = addinfourl(BytesIO(responses.pop(0)), {"ETag": "current"}, request.full_url, 200)
        response.msg = "OK"
        return response

    monkeypatch.setattr(safe_http._HttpsHandler, "https_open", fetch)
    cache = {"ETag": "old"}
    _, rows, error = F.get(feed, cache)
    assert not error and [x["title"] for x in rows] == ["Full article"]
    assert cache == {"ETag": "current"}
    assert "If-none-match" in requests[0] and "If-none-match" not in requests[1]
    assert requests[1]["Accept-encoding"] == "identity"
    _, rows, error = F.get(feed, cache)
    assert rows is None and "ParseError" in error and cache == {}
    assert len(requests) == 4


def test_asharq_only_accepts_one_known_empty_beacon_after_valid_rss(monkeypatch):
    from io import BytesIO

    feed = next(f for f in F.FEEDS if f[0] == "Asharq Al-Awsat")
    xml = b"<rss><channel><item><title>Complete</title><link>https://english.aawsat.com/node/1</link></item></channel></rss>"
    beacon = (b'\n<script type="module" src="https://static.cloudflareinsights.com/beacon.min.js/v'
              + b"a" * 45 + b'" integrity="sha512-' + b"A" * 86
              + b'''==" data-cf-beacon='{"version":"2024.11.0","token":"''' + b"0" * 32
              + b'''","spa":2}' crossorigin="anonymous"></script>\n''')

    def read(body, route=feed, final=None):
        response = BytesIO(body)
        response.geturl = lambda: final or route[1]
        response.headers = {}
        monkeypatch.setattr(F, "open_url", lambda request, timeout: response)
        return F.get(route)[1:]

    rows, error = read(xml + beacon)
    assert not error and [r["title"] for r in rows] == ["Complete"]
    assert read(xml) == (rows, "")
    for bad in (b"junk", beacon + beacon, beacon + b"junk", b" " * 600 + beacon,
                beacon.replace(b"cloudflareinsights.com", b"cloudflareinsights.com.example"),
                beacon.replace(b"</script>", b"alert(1)</script>"),
                beacon.replace(b"crossorigin", b'onload="alert(1)" crossorigin')):
        assert read(xml + bad)[0] is None
    assert read(xml.replace(b"</item>", b"") + beacon)[0] is None
    assert read(b"<!DOCTYPE rss>" + xml + beacon)[0] is None
    assert read(xml + beacon, final="https://example.org/feed")[0] is None
    assert read(xml + beacon, (feed[0], feed[1] + "/other", *feed[2:]))[0] is None
    assert read(xml + beacon, ("Other", *feed[1:]))[0] is None


def test_only_matched_incidents_share_display_slots():
    titles = ["Sharjah truck-bus crash kills 12", "12 dead in Sharjah bus and lorry collision",
              "Two vessels struck in Hormuz", "2 ships hit in the Strait of Hormuz"]
    items = [dict(title=t, eventKey=str(i), t=F.iso(NOW)) for i, t in enumerate(titles)]
    events = [dict(key=r["eventKey"], title=r["title"], eventId="original-" + r["eventKey"],
                   evidence={"independentCount": 1}) for r in items[:3]]
    feed = dict(items=items, events=events)
    F.attach_incidents(feed, NOW, None)
    assert [g["kind"] for g in feed["incidentLinks"]] == ["matched", "possible"]
    assert [r.get("incidentKey") for r in items] == ["incident:0", "incident:0", None, None]
    assert [e.get("incidentKey") for e in events] == ["incident:0", "incident:0", None]
    assert [e["eventId"] for e in events] == ["original-0", "original-1", "original-2"]
    assert all(e["evidence"] == {"independentCount": 1} for e in events)


def test_north_africa_post_backup_checks_source_and_preserves_original():
    name = "The North Africa Post"
    direct = next(f for f in F.FEEDS if f[0] == name)
    backup = next(f for f in F.FEEDS if F.GN_FALLBACK.get(f[1]) == name)
    assert "site:northafricapost.com+" in backup[1]
    title = "Morocco Strengthens its Position in Global Air Freight Trade"
    article = dict(title=title + " - " + name, date=F.iso(NOW), src=name, srcUrl="https://northafricapost.com",
                   link="https://news.google.com/rss/articles/flight")
    items = [article, dict(article, srcUrl="https://other.example"), dict(article, src="Other News")]
    original = dict(article, title=title, link="https://northafricapost.com/flight")
    health = {}
    with patch.object(F, "FEEDS", [direct, backup]), patch.object(F, "get", side_effect=[
            (direct, None, "RemoteDisconnected"), (backup, items, ""), (direct, [original], "")]):
        relayed, _, attempted = F.collect(NOW, health)
        assert attempted == 2 and [row["source"] for row in relayed] == [name + " (via Google News)"]
        assert health[F.feed_key(direct)]["status"] == "failed"
        assert health[F.feed_key(backup)]["excluded"]["publisher"] == 2
        assert len(F.merge(relayed, [], NOW)) == 1
        later = NOW + timedelta(hours=1)
        recovered, _, attempted = F.collect(later, health)
        assert attempted == 1 and health[F.feed_key(backup)]["standby"]
        [row] = F.merge(recovered, relayed, later)
        assert row["url"] == original["link"] and row["source"] == name


def test_hormuz_warning_is_not_automatically_editorial_or_assessment_evidence():
    from news_evidence import scoped_updates
    from theatre_levels import evidence_ok

    title = "Oil tanker catches fire after hitting mine in Strait of Hormuz: Iran"
    report = item(title, "Anadolu Agency", "https://example.org/tanker", label="state",
                  grade="B2", tag="Shipping", theatre="hormuz")
    event, = F.enrich([report], NOW)
    assert event["digestEligible"] and event["severity"] == 4
    evidence = event["evidence"]
    assert evidence["status"] == "claimed" and evidence["independentCount"] == 0
    assert evidence["sourceScope"] == "State media only"
    assert not evidence_ok([report])
    # Even a stale excerpt approval must not promote this warning.
    report["approvedUpdate"] = {"kind": "publisher-excerpt", "text": title}
    for tags in (None, {"Markets", "Energy", "Shipping"}):
        assert not scoped_updates([report], [event], "", tags=tags)
        independent = dict(report, label="regional")
        assert not scoped_updates([independent], [event], "", tags=tags)
        assert scoped_updates([independent], [dict(event, evidence={"status":"reported"})],
                              "", tags=tags) == [independent]


def test_repeated_headlines_and_social_leads_cannot_confirm_a_story():
    title = "Oil tanker struck in Strait of Hormuz"
    rows = [item(title, source, f"https://example.org/{i}", label=label, _ts=NOW, eventKey="same")
            for i, (source, label) in enumerate([("One", "regional"), ("Two", "regional"),
                                                ("Lead", "osint"), ("Post", "social")])]
    rows[2]["title"] = "Unverified local footage of tanker fire"
    rows[3]["title"] = "Video from the strait"
    event, = F.build_events([{"identity": None, "members": rows}], NOW)
    # The two social posts stay in the story but do not report what the headline says.
    assert event["size"] == 4 and event["evidence"]["outlets"] == 2
    assert event["evidence"]["independentCount"] == 1
    assert event["evidence"]["status"] != "confirmed"
    assert all(entry["kind"] != "confirmation" for entry in event["timeline"])


def test_reprint_does_not_supply_second_origin_for_assessment_or_timeline():
    from theatre_levels import evidence_ok
    from news_index import milestones

    rows = [item("Tanker struck off Oman", name, f"https://example.org/{i}",
                 grade="C3", minutes=10-i, origin=name) for i, name in enumerate(["One", "Two", "Three"])]
    rows[-1]["title"] = "Oman reports damage to vessel near Muscat"
    assert not evidence_ok(rows[:2])
    assert evidence_ok(rows)
    assert [mark[0] for mark in milestones(rows).values()] == ["first", "update", "confirmation"]


def test_road_crashes_and_civil_disasters_stay_humanitarian_and_capped():
    cases = [
        "Sharjah truck-bus crash kills 12, injures 31: Latest updates on Emirates Road accident",
        "12 killed, 31 injured as truck crashes into bus on Sharjah’s Emirates Road",
        "UAE's Sharjah road accident kills 12: police",
        "Three-storey building collapses in Turkey's Gaziantep killing 5",
        "Gold mine shaft collapse kills 14 miners in Sudan's Kassala",
    ]
    for title in cases:
        assert F.report_tag(title, "") == "Humanitarian", title
        assert F.severity_of(title, "") <= 2, title
    # Cluster guard: a vaguer collision headline must not lift a road crash cluster to Conflict / Sev 4.
    rows = [
        item("Sharjah truck-bus crash kills 12, injures 31", "Gulf News", "https://example.org/a", _ts=NOW, eventKey="crash"),
        item("12 dead in Sharjah collision", "Khaleej Times", "https://example.org/b", _ts=NOW, eventKey="crash"),
    ]
    for r in rows:
        r["tag"] = F.report_tag(r["title"], "")
    event, = F.build_events([{"identity": None, "members": rows}], NOW)
    assert event["tag"] == "Humanitarian" and event["severity"] <= 2


def test_podcast_roundups_dropped_by_wire_noise_or_summary():
    assert F.WIRE_NOISE.search("Today on Trending Middle East: Hormuz shipping & Gulf markets")
    assert F.PODCAST_SUMMARY.search("Today on Trending Middle East, our panel discusses oil prices.")
    feed = ("Arab News", "https://example.org/feed", "regional", "B3")
    rows = [dict(
        title="Iran talks and Gulf shipping update",
        link="https://example.org/podcast-1",
        desc="Today on Trending Middle East: our correspondents discuss regional diplomacy and markets.",
        date=F.iso(NOW),
    )]
    with patch.object(F, "FEEDS", [feed]), patch.object(F, "get", return_value=(feed, rows, "")):
        kept, _, _ = F.collect(NOW, {})
        assert kept == []


def test_danger_told_without_a_strike_word_is_serious():
    from fetch_feeds import severity_of
    want = {4: ["Saudi air defences down UAVs over Jazan", "Projectile lands near Duqm port", "Debris falls on homes in Doha suburb", "Kuwait airspace closed until further notice",
                "Houthi projectile hits Riyadh skyscraper, Saudi officials say"],
            3: ["Sirens sound across Bahrain", "US embassy in Manama tells citizens to shelter in place", "US embassy urges Americans to leave Bahrain immediately",
                "Britain advises against all travel to Kuwait", "Residents told to stay indoors in Dammam", "QatarEnergy declares force majeure", "Israeli army orders residents of Tyre to evacuate"],
            1: ["Kuwait activates civil defence sirens in drill", "Bahrain tests warning sirens on Monday", "UK lifts advice against travel to Oman", "Qatar reopens airspace",
                "Iraqi MPs call on US forces to leave", "UN rights chief appalled by US order for Somali refugees to leave", "Residents told to leave as wildfire nears Antalya",
                "Saudi air defence drill concludes", "QatarEnergy denies force majeure", "UAE: no truth to reports of debris falling in Dubai", "UAE UAV maker lands $200m contract",
                "US no longer advises against travel to Bahrain", "US air defence systems firm wins Kuwait contract", "Bahrain to sound sirens on Saturday in monthly check",
                "Sirens sound across Israel to mark Memorial Day", "Kuwait orders expats with expired visas to leave", "Investors take cover in Dubai property", "Kuwait says no sirens sounded overnight",
                "No force majeure at Ras Laffan, QatarEnergy says", "UAV firm falls 10% on Abu Dhabi bourse", "Residents urged to stay indoors as temperatures soar"]}
    want[3] += ["Foreign Office advises against all but essential travel to Qatar", "Sirens sound in Kuwait as sandstorm grounds flights", "Heat of battle: sirens wail in Kuwait City"]
    assert severity_of("Saudi air defence deal with Raytheon") == 2 and severity_of("Kuwait denies airspace closed") == 2 and severity_of("Kuwait air defences deal with hostile drones") == 4
    want[3] += ["Sirens sound across Kuwait as space debris fears grow", "Sirens sound again in Manama hours after alert was lifted", "Sirens sound in Haifa, flights resume elsewhere",
                "Citizens urged to head to nearest safe place in Bahrain", "Loud booms heard in Doha", "Iran activates air defences over Tehran",
                "US tells citizens to leave UAE; State Department eases visa rules"]
    want[4] += ["Air defences down UAV over Al Dhafra air base in UAE; satellite images show damage", "Gas leak at Ruwais after projectile hits plant", "Saudi air defences in action over Riyadh",
                "Kuwait army says it is confronting hostile aerial targets"]
    for level, titles in want.items():
        for title in titles:
            assert severity_of(title) == level, title
    assert severity_of("Why embassies tell citizens to leave") <= 2


def test_reaction_rhetoric_severity_and_synonym_clustering():
    a = "Iran's security chief promises revenge for 'hasty assassinations'"
    b = "Iran vows 'painful revenge' after deadly explosion, accuses enemies of 'hasty assassinations'"
    assert F.severity_of(a, "") <= 2
    rows = [
        item(a, "Reuters", "https://example.org/a", _ts=NOW, theatre="iran", countries=["IR"]),
        item(b, "AP News", "https://example.org/b", _ts=NOW, theatre="iran", countries=["IR"]),
    ]
    events = F.enrich(rows, NOW)
    assert len(events) == 1
    assert len(events[0]["items"]) == 2


def test_dateline_strip_prevents_country_bleed():
    title = "Tanker Hit by Unidentified Projectile at Saudi Arabia’s Jazan Oil Terminal"
    summary = "KUWAIT CITY, Dec 22: A commercial tanker was hit near Jazan on Tuesday, maritime sources said."
    countries, _ = F.tag_geo(title, summary)
    assert "SA" in countries
    assert "KW" not in countries


def test_jordan_news_utc3_offset_ukmto_json_and_adaptive_backoff():
    # Jordan News stamps Amman local time (UTC+3) with "GMT".
    fixed = F.publisher_entry("Jordan News", {"title": "Jordan energy talks", "date": "Tue, 22 Dec 2026 12:27:00 GMT", "link": "https://www.jordannews.jo/x"})
    assert F.to_utc(fixed["date"]) == datetime(2026, 12, 22, 9, 27, tzinfo=timezone.utc)
    # UKMTO JSON incident list converts into valid unique-URL entries.
    payload = json.dumps([{
        "incidentIssuer": "UKMTO", "incidentNumber": 258, "sitecoreId": "abc-123",
        "utcDateCreated": "2026-12-22T08:00:00Z", "place": "45nm SE of Al Faw, Iraq",
        "incidentTypeName": "Attack", "otherDetails": "UKMTO WARNING 258-26 vessel struck by projectile",
    }]).encode()
    [entry] = F._parse_ukmto(payload)
    assert entry["title"] == "UKMTO #258 · Attack · 45nm SE of Al Faw, Iraq"
    assert entry["link"] == "https://www.ukmto.org/recent-incidents?incident=abc-123"
    assert F.canonical_url(entry["link"]) == entry["link"]
    # Persistent failure on a fallback-covered direct feed backs off to 12 hours.
    feed = next(f for f in F.FEEDS if f[0] == "Arab News")
    health = {F.feed_key(feed): {"fails": 8}}
    F.note_health(feed, health, NOW, False, "HTTPError 403")
    assert F.to_utc(health[F.feed_key(feed)]["next"]) == NOW + timedelta(minutes=720)


