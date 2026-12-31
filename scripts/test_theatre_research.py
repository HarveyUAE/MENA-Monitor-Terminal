import json
import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone, timedelta

sys.path.insert(0,str(Path(__file__).resolve().parent))
import hypothesis_engine as h
import theatre_research as r


class Models:
    def __init__(self,second="two"):
        self.second = second
        self.calls = []

    def complete(self,prompt,max_tokens,task,unlike):
        self.calls.append(unlike)
        rows = json.loads(prompt.split(" . Data: ")[1])
        return json.dumps({"votes":{str(i):"C" if unlike else "S" for i,_,_,titles in rows if titles}}), (
            self.second if unlike else "one")


class Trial(unittest.TestCase):
    def snapshot(self,i,old,region="hormuz",hours=0):
        now = datetime(2026,1,1,tzinfo=timezone.utc)+timedelta(days=i,hours=hours)
        t = now.isoformat()
        title = ("Tanker struck in Gulf of Oman" if i%2==0 else "Hormuz shipping update")+f" number {i}"
        e = dict(eventId=str(i),theatre=region,title=title,digestEligible=True,materialRevision="1",
                 first=t,firstSeenAt=t,last=t,newFactAt=t,evidence=dict(status="confirmed",provenance=True,
                 contestChecked=True,independentCount=2,confirmers=["a","b"]))
        f = dict(events=[e],updated=t,coverage=dict(state="partial"))
        return h.build(f,old,now),e

    def test_generation(self):
        self.assertEqual(set(r.PLACES),set(self.snapshot(0,{})[0]["profiles"]))
        for k,pattern in r.PLACES.items():
            e = dict(eventId="x",theatre=k,title=pattern.split("|")[0]+" peacekeeping mandate ends")
            self.assertEqual(r.discover(k,[e])["topic"],"peacekeeping")
            for bad in (" software pipeline"," football sanctions"," mobile carrier hit by outage"," treats GERD"):
                self.assertIsNone(r.discover(k,[dict(e,title=pattern.split("|")[0]+bad)]))

    def test_independence(self):
        d,e = self.snapshot(0,{})
        m = Models()
        r.panel(d,{},[e],m)
        self.assertEqual(m.calls,["","one"])
        case = d["profiles"]["hormuz"]["cases"][0]
        self.assertEqual(case["votes"],["Supports","Challenges"])
        r.panel(d,d,[e],m)
        self.assertEqual(len(m.calls),2)
        r.panel(d,{},[e],Models("vendor/one-2026-01-01:free"))
        self.assertIsNone(case["votes"])
        self.assertEqual(d["panel"]["status"],"Unavailable")

    def test_daily_settlement(self):
        d,_ = self.snapshot(0,{})
        for i,region,hours in [(1,"iraq",0),(1,"hormuz",4),(0,"hormuz",2)]:
            out,_ = self.snapshot(i,d,region,hours)
            self.assertFalse(out["study"]["hormuz.transit"]["history"])
        for i in range(1,62):
            d,_ = self.snapshot(i,d)
            a = d["profiles"]["hormuz"]["cases"][0]["confidence"]
            self.assertEqual(a["n"],i)
            self.assertEqual(a["hits"],i//2)
            self.assertEqual(a["scored"],max(0,i-30))
            self.assertEqual("calibrated" in a,i>=60)
        self.assertTrue(0.45<a["calibrated"]<0.55)
        self.assertEqual(d,self.snapshot(61,d)[0])
