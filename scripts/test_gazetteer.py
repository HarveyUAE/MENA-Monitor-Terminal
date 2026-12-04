"""Validate scripts/gazetteer.json and the tagging it drives (no network)."""
import json
import os
import re
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_feeds as F  # noqa: E402

DATA = json.load(open(F.GAZETTEER_PATH, encoding="utf8"))
MENA = {"SA", "AE", "QA", "KW", "BH", "OM", "IR", "IQ", "SY", "LB", "JO", "IL", "PS", "YE", "EG", "LY", "SD",
        "TN", "DZ", "MA", "TR"}


class GazetteerShape(unittest.TestCase):
    def test_every_mena_country_is_present_with_terms(self):
        self.assertTrue(MENA <= set(DATA["countries"]))
        for cc, v in DATA["countries"].items():
            self.assertRegex(cc, r"^[A-Z]{2}$")
            self.assertTrue(v["name"] and len(v["terms"]) >= 2, cc)

    def test_size_matches_the_plan(self):
        terms = sum(len(v["terms"]) for v in DATA["countries"].values())
        self.assertGreaterEqual(terms, 400)
        self.assertGreaterEqual(len(DATA["entities"]), 300)

    def test_entities_are_well_formed_and_unique(self):
        names = [e["name"] for e in DATA["entities"]]
        self.assertEqual(len(names), len(set(names)))
        for e in DATA["entities"]:
            self.assertTrue(e["name"] and e["type"], e)
            for cc in e["countries"]:
                self.assertIn(cc, DATA["countries"], e["name"])
            self.assertIsInstance(e["aliases"], list)

    def test_no_term_is_a_bare_stopword(self):
        risky = {"us", "it", "is", "in", "on", "or", "he", "we", "the", "and"}
        for v in DATA["countries"].values():
            for t in v["terms"]:
                self.assertNotIn(t.lower() if t != "US" else "", risky)

    def test_compiles_and_loads(self):
        g = F.Gazetteer(DATA)
        self.assertTrue(g.ci_rx and g.cs_rx)


class Tagging(unittest.TestCase):
    CASES = [
        ("Houthis strike Jazan refinery", {"SA", "YE"}, {"Houthis"}),
        ("Hezbollah fires rockets at Haifa as Beirut protests grow", {"LB", "IL"}, {"Hezbollah"}),
        ("Aramco and ADNOC raise Asian crude prices", {"SA", "AE"}, {"Saudi Aramco", "ADNOC"}),
        ("RSF drone strike hits Port Sudan", {"SD"}, {"Rapid Support Forces"}),
        ("PIF buys stake as Tadawul rallies", {"SA"}, {"Public Investment Fund", "Tadawul"}),
        ("Strait of Hormuz transit slows after UKMTO warning", {"GB"}, {"Strait of Hormuz", "UKMTO"}),
        ("Sisi meets Erdogan in Ankara", {"EG", "TR"}, {"Abdel Fattah al-Sisi", "Recep Tayyip Erdogan"}),
        ("OFAC designates Iranian shadow fleet tankers", {"US", "IR"}, {"US Treasury", "shadow fleet"}),
        ("Libya's Haftar and Tripoli government agree oil deal", {"LY"}, {"Libyan National Army"}),
    ]

    def test_gazetteer_cases(self):
        for title, want_c, want_e in self.CASES:
            c, e = F.tag_geo(title)
            self.assertTrue(want_c <= set(c), (title, c))
            self.assertTrue(want_e <= set(e), (title, e))

    def test_no_false_country_from_substrings(self):
        c, _ = F.tag_geo("Omanagement consultants hire Jordanesque staff")
        self.assertEqual(c, [])

    def test_possessives_and_plurals_match(self):
        c, e = F.tag_geo("Iran's navy seizes tanker; Houthi's leader warns Saudis")
        self.assertTrue({"IR", "YE", "SA"} <= set(c))

    def test_sample_feed_is_mostly_tagged(self):
        path = os.path.join(F.ROOT, "data", "feed.json")
        if not os.path.exists(path):
            self.skipTest("no feed.json")
        items = json.load(open(path, encoding="utf8")).get("items", [])
        if len(items) < 50:
            self.skipTest("feed too small")
        tagged = sum(1 for x in items if F.tag_geo(x.get("title", ""), x.get("summary", ""))[0])
        self.assertGreater(tagged / len(items), 0.6)


if __name__ == "__main__":
    unittest.main()
