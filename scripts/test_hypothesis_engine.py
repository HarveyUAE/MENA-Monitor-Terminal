import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hypothesis_engine as h


class Review(unittest.TestCase):
    def setUp(self):
        self.at = h.stamp("2026-12-31T10:00:00Z")
        t = self.at.isoformat()
        self.e = dict(eventId="a", theatre="hormuz", title="Tanker struck in Gulf of Oman",
                      digestEligible=True, materialRevision="1", first=t, last=t, firstSeenAt=t,
                      newFactAt=t, evidence=dict(status="confirmed", provenance=True, contestChecked=True,
                                               independentCount=2, confirmers=["A","B"]))
        self.f = dict(updated=t, coverage=dict(state="partial"), events=[self.e])

    def test_revisions(self):
        result = h.build(self.f,{},self.at)
        self.assertEqual(len(result["profiles"]),11)
        self.assertEqual(len(h.registry()),44)
        self.assertEqual(result,h.build(self.f,result,self.at))
        self.assertEqual(result["days"][0]["active"],1)
        self.f["events"].append(dict(self.e,eventId="b",title="Normal shipping resumes in Strait of Hormuz"))
        revised = h.build(self.f,result,self.at)
        self.assertEqual(revised["days"][0]["mixed"],1)
        self.assertEqual(len(revised["profiles"]["hormuz"]["cases"][0]["history"]),2)

    def test_exclusions(self):
        for suffix in [" last year returns to service"," reportedly"," denied","?"]:
            self.assertFalse(h.candidate(dict(self.e,title=self.e["title"]+suffix),self.at))
        self.assertFalse(h.claims([self.e,dict(self.e,materialRevision="2")],self.at))
        self.assertFalse(h.candidate(dict(self.e,primaryRecords=[{}], evidence=dict(
            self.e["evidence"], official=True, independentCount=0)),self.at))
        self.assertTrue(h.build(dict(self.f,curatedOnly=True),{},self.at)["paused"])
        with self.assertRaises(ValueError):
            h.build(self.f,{},self.at+h.WINDOW)

    def test_context(self):
        for key,title,sign in [("sudan.regional","Cross-border fighting ends in Sudan",-1),
                              ("iran.pressure","Iran imposes sanctions on five US companies",0),
                              ("iran.pressure","EU imposes sanctions on Iranian companies",1),
                              ("iraq.oil","Iraqi oil exports fall after OPEC cuts",0),
                              ("gulf.activity","UAE tourism declines due to record heat",0),
                              ("gulf.diplomacy","Hostages released in Gaza as Qatar condemns violence",0)]:
            self.assertEqual(h.direction(h.registry()[key],dict(theatre=key.split(".")[0],title=title)),sign)
