"""Chronological, offline challenge for the 24h warning; run python tests/test_warning_history.py.

These are selected historical *reconstructions*, never archived terminal feeds.
Short paraphrases, assigned theatres/grades, and conservative UTC availability
times rounded up after publication or update are test inputs. They are not
verbatim headlines, actual ingestion times or independent calibration samples.
The binary target is a new direct strike in the stated direction in 24 hours.
Other regional violence does not count. A control means the specified strike
did not occur in that window, not that heightened concern was irrational.
High and critical count as warnings. Insufficient is an abstention; it misses
a positive and earns no specificity credit on a negative. Already-active flags
on these anticipatory inputs are reported separately. No outcomes are inputs.
"""
from datetime import datetime
import unittest

if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.early_warning import assess

COMMONS = "https://commonslibrary.parliament.uk/research-briefings/CBP-10113/"
GUARDIAN = "https://www.theguardian.com/"
INVESTING = "https://www.investing.com/news/"
CENTCOM = "https://www.centcom.mil/MEDIA/PUBLIC-RELEASES/Article/"


def item(time, source, title, url, theatre="iran", origin=None, grade="B3"):
    return dict(t=time, firstSeenAt=time, source=source, title=title, url=url,
                theatre=theatre, reportingOrigin=origin or source, grade=grade)


# case, theatre, cutoff, target occurred, independent resolution source, inputs
CASES = [
    ("UK/US strike against Houthis in Yemen", "redsea", "2024-01-11T22:45:00Z", True,
     CENTCOM + "3643866/us-forces-allies-conduct-joint-strikes/", [
         item("2024-01-11T00:00:00Z", "United Nations",
              "UN Security Council demands a halt to Houthi attacks on Red Sea shipping",
              "https://digitallibrary.un.org/record/4033392?ln=en", "redsea", grade="A1"),
         item("2024-01-11T22:40:00Z", "The Guardian",
              "UK cabinet meets amid expectations of imminent military strikes on Houthis in Yemen",
              GUARDIAN + "politics/2024/jan/11/uk-cabinet-set-to-discuss-possible-uk-strikes-on-houthi-rebels",
              "redsea"),
     ]),
    ("Iran attacks Israel in April", "iran", "2024-04-13T06:00:00Z", True,
     CENTCOM + "3740744/defense-of-israel-activities-update/", [
         item("2024-04-13T02:00:00Z", "The Guardian",
              "France orders evacuation of diplomats' families from Iran over threat to Israel",
              GUARDIAN + "world/2024/apr/12/france-diplomats-families-iran-israel-travel-warnings"),
         item("2024-04-13T04:30:00Z", "The Guardian",
              "Qantas reroutes flights to avoid Iranian airspace ahead of anticipated attack on Israel",
              GUARDIAN + "business/2024/apr/13/qantas-pauses-perth-to-london-route-due-to-expected-iranian-attack-on-israel"),
         item("2024-04-13T05:00:00Z", "Reuters",
              "Biden expects Iran to attack Israel soon as US moves warships into position",
              INVESTING + "politics/biden-says-he-expects-iran-to-attack-israel-soon-warns-dont-3376984"),
     ]),
    # UK Parliament identifies 1 October as the second direct attack after April.
    ("Iran attacks Israel in August", "iran", "2024-08-12T23:00:00Z", False,
     COMMONS, [
         item("2024-08-12T07:00:00Z", "The Guardian",
              "US accelerates carrier deployment and sends submarine amid fears of Iranian attack on Israel",
              GUARDIAN + "world/article/2024/aug/12/us-military-strike-group-jets-submarine-middle-east-iran-attack-israel"),
         item("2024-08-12T21:30:00Z", "The Guardian",
              "Israel prepares for possible retaliatory attack from Iran",
              GUARDIAN + "world/article/2024/aug/12/israel-prepares-for-likely-retaliatory-attack-by-iran-as-tensions-mount"),
         item("2024-08-12T22:00:00Z", "RFE/RL",
              "White House warns Iran could attack Israel this week",
              "https://www.rferl.org/a/kirby-iran-israel-attack-hamas-haniyeh/33076104.html"),
     ]),
    # The response came on 26 October, outside the specified 24 hours.
    ("Israel retaliates against Iran on Oct 21-22", "iran", "2024-10-21T10:00:00Z", False,
     COMMONS, [
         item("2024-10-20T16:00:00Z", "Reuters",
              "US investigates leak about Israeli preparations for retaliatory strike on Iran",
              INVESTING + "world-news/investigation-underway-into-leak-of-us-intelligence-on-israeliran-houses-johnson-says-3671912"),
         item("2024-10-21T07:00:00Z", "The Guardian",
              "US says THAAD missile defence is in place in Israel as it weighs retaliation against Iran",
              GUARDIAN + "world/live/2024/oct/21/middle-east-crisis-live-israel-strikes-beirut-idf-may-be-destroying-population-in-north-gaza-un-body-says?page=with%3Ablock-671608628f08d025c3e96a91",
              "levant", "Reuters"),
     ]),
    ("Israel strikes Iran in June", "iran", "2025-06-12T20:00:00Z", True,
     "https://dppa.un.org/en/speeches-and-statements/usg-dicarlo-urges-both-israel-and-iran-to-exercise-maximum-restraint", [
         item("2025-06-12T09:00:00Z", "Reuters",
              "US orders departure of nonessential personnel from Iraq as tensions with Iran rise",
              INVESTING + "commodities-news/us-embassy-in-iraq-preparing-for-ordered-evacuation-due-to-heightened-security-risks-sources-say-4091748",
              "iraq"),
         item("2025-06-12T14:00:00Z", "CBS News",
              "US restricts travel for embassy staff in Israel as Israel reportedly ready to strike Iran",
              "https://www.cbsnews.com/news/israel-iran-possible-strike-americans-mideast-alert-iran-nuclear-program/",
              "levant"),
         item("2025-06-12T19:00:00Z", "The Jerusalem Post",
              "Trump says Israeli strike on Iran possible but stops short of calling it imminent",
              "https://www.jpost.com/middle-east/article-857465"),
     ]),
]


def challenge():
    for name, theatre, cutoff, positive, source, rows in CASES:
        data = assess([dict(r) for r in rows], cutoff)[theatre]
        level = data["horizons"]["24h"]["level"]
        alert = level in ("high", "critical")
        result = ("hit" if alert else "miss") if positive else (
            "false alarm" if alert else "abstain" if level == "insufficient" else "correct control")
        yield dict(case=name, theatre=theatre, cutoff=cutoff, positive=positive,
                   level=level, active=data["active"], result=result, outcome_url=source)


class WarningHistory(unittest.TestCase):
    def test_no_hindsight(self):
        for name, theatre, cutoff, positive, source, rows in CASES:
            with self.subTest(case=name):
                self.assertTrue(rows)
                for row in rows:
                    self.assertLess(datetime.fromisoformat(row["t"].replace("Z", "+00:00")),
                                    datetime.fromisoformat(cutoff.replace("Z", "+00:00")))
                    self.assertTrue(row["url"].startswith("https://"))
                    self.assertNotEqual(source, row["url"])

    def test_challenge_contract(self):
        results = list(challenge())
        self.assertEqual(len(results), len(CASES))
        for result in results:
            with self.subTest(case=result["case"]):
                self.assertIn(result["level"], ("insufficient", "watch", "high", "critical"))
                self.assertIsInstance(result["active"], bool)
                self.assertFalse(result["active"], "Preparatory reporting alone cannot establish an attack")


if __name__ == "__main__":
    import json
    print(json.dumps(list(challenge()), indent=2))
    unittest.main()
