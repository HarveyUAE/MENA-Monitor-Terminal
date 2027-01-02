"""Four additional historical probes, first run on frozen engine 6f3dc417bb46.

Run python tests/test_warning_holdout.py. All cases are positives. They cannot
measure specificity, precision, calibration, or intraday lead time. Inputs are
analyst paraphrases of selected prior publications (not as-served terminal
headlines). Dates are UTC. Timestamps approximate conservative availability
after the cited report, including local date-end when no time was given.
The engine author did not see these fixtures before this revision. They are
development cases thereafter. The reviewer had seen the rules; no claim of
blind sampling. Resolve broad 24-hour theatre risk against the named events
only as a diagnostic proxy. Source selection, grading and exact clocks remain
uncertain. Failure to warn on sparse evidence need not indicate a bad rule.
"""
import hashlib
import json
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import early_warning

FROZEN = "6f3dc417bb465a320469b99c4b40e5e76378b63d806b9cef0c793032c715093e"
AJ = "https://www.aljazeera.com/news/"
UN = "https://digitallibrary.un.org/"
# event, theatre, cutoff, event date (local), outcome source, observations.
CASES = (
    ("Haftar's Tripoli offensive", "libya", "2019-04-03T23:50:00Z", "2019-04-04",
     "https://documents.un.org/api/symbol/access?l=en&s=S%2F2019%2F682&t=pdf#page=1", (
         ("2019-04-03T20:30:00Z", "SABC News", "LNA", "B3",
          "Haftar spokesman says forces are preparing to advance into western Libya including Tripoli",
          "https://www.sabcnews.com/sabcnews/libya-strongmans-forces-prepare-to-advance-on-capital/"),
         ("2019-04-03T22:00:00Z", "Egypt Today", "LNA", "B3",
          "Libyan National Army gathering forces for possible mission, spokesman hints at Tripoli",
          "https://www.egypttoday.com/Article/1/67891/Eastern-Libya-forces-moving-west-say-Tripoli-key-to-national"),
     )),
    ("Turkey launches Operation Peace Spring, distinct from earlier border fire",
     "turkey", "2019-10-09T09:00:00Z", "2019-10-09",
     AJ + "2019/10/9/turkey-launches-military-operation-in-northeast-syria", (
         ("2019-10-08T23:59:00Z", "Reuters", "Reuters", "B3",
          "Turkey deploys tanks in convoy towards Syrian border",
          "https://www.reutersconnect.com/item/turkey-deploys-tank-convoy-to-syrian-border/dGFnOnJldXRlcnMuY29tLDIwMTk6bmV3c21sX1ZBQjA4TlE2Rg"),
         ("2019-10-09T08:00:00Z", "VOA", "Turkish Armed Forces", "B3",
          "Turkish military says troops ready to launch operation against Kurdish forces in Syria",
          "https://www.voanews.com/a/middle-east_turkish-military-proclaims-itself-ready-move-against-kurds-syria/6177292.html"),
     )),
    ("Fighting resumes in northern Ethiopia after five-month truce",
     "nile", "2022-08-23T23:59:00Z", "2022-08-24",
     UN + "nanna/record/3993041/files/A_HRC_51_SR.43-EN.pdf?registerDownload=1&version=1&withMetadata=0&withWatermark=0#page=6", (
         ("2022-08-23T21:00:00Z", "Addis Standard", "ENDF", "B3",
          "Ethiopian military warns against spreading unverified reports on army affairs",
          "https://ethiopanorama.com/?p=174268"),
         ("2022-08-23T23:55:00Z", "News Ghana", "Xinhua", "C3",
          "Ethiopia reiterates commitment to peace but accuses TPLF of preparing for another war",
          "https://newsghana.com.gh/ethiopian-government-reiterates-commitment-to-peaceful-resolution-of-conflict/"),
     )),
    ("Sudanese army and RSF fighting in Khartoum", "sudan", "2023-04-14T22:30:00Z", "2023-04-15",
     UN + "record/4091792/files/A_HRC_57_CRP.6-EN.pdf#page=17", (
         ("2023-04-13T22:00:00Z", "Al Jazeera", "Sudanese Army", "B3",
          "Sudan army warns RSF mobilised forces in Khartoum and other cities",
          AJ + "2023/4/13/sudans-army-warns-of-rsfs-movements-in-khartoum-other-cities"),
         ("2023-04-14T22:00:00Z", "Al Jazeera", "Mediators", "B3",
          "Mediators say RSF leader ready to meet Sudan army chief to de-escalate tensions",
          AJ + "2023/4/14/hemeti-ready-to-meet-al-burhan-to-ease-sudan-tensions-mediators"),
     )),
)


def probe():
    for event, key, cutoff, date, url, observations in CASES:
        rows = [dict(t=t, firstSeenAt=t, theatre=key, source=source, grade=grade,
                     reportingOrigin=origin, title=title, url=link)
                for t, source, origin, grade, title, link in observations]
        result = early_warning.assess(rows, cutoff)[key]
        h = result["horizons"]["24h"]
        yield dict(theatre=key, event=event, date=date, cutoff=cutoff,
                   outcome_source=url, level=h["level"], active=result["active"],
                   hit=h["level"] in {"high", "critical"}, groups=h["groups"])


class HoldoutTest(unittest.TestCase):
    def test_source_separation(self):
        for _, _, cutoff, _, outcome, rows in CASES:
            for t, _, _, _, _, url in rows:
                self.assertLess(t, cutoff)
                self.assertNotEqual(url, outcome)

    def test_output_contract(self):
        results = list(probe())
        self.assertEqual({x["theatre"] for x in results}, {"libya", "turkey", "nile", "sudan"})
        for x in results:
            self.assertFalse(x["active"], x["event"])
            self.assertIn(x["level"], {"insufficient", "watch", "high", "critical"})


if __name__ == "__main__":
    digest = hashlib.sha256(Path(early_warning.__file__).read_bytes()).hexdigest()
    print(json.dumps(dict(engine=digest, original_revision=digest == FROZEN,
                          results=list(probe())), indent=2))
    unittest.main()
