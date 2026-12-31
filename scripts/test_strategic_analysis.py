import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fetch_feeds
import strategic_analysis as desk

NOW = datetime(2026, 12, 31, 18, tzinfo=timezone.utc)


def row(title, source="Example", theatre="hormuz"):
    return dict(title=title, url="https://example.com/" + source, source=source,
                t=NOW.isoformat(), theatre=theatre, grade="B2", eventKey="a")


class Strategy(unittest.TestCase):
    def test_one_underlying_count(self):
        rows = [row("22 vessels struck in Strait of Hormuz in December: JMIC", "Mehr News"),
                row("Joint Maritime Information Center Counts 22 Ships Struck in Hormuz in December", "The Defense Post"),
                row("At least 22 vessels hit in Strait of Hormuz attacks since December began", "Middle East Eye")]
        events = fetch_feeds.enrich(rows, NOW)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["size"], 3)
        self.assertEqual(events[0]["evidence"]["origins"], 1)
        self.assertEqual(events[0]["evidence"]["status"], "attributed")
        self.assertEqual(rows[-1]["bulletinCredit"], "unresolved")
        self.assertLessEqual(sum(r.get("evidenceRole") == "counted" for r in rows), 1)

    def test_shared_document(self):
        from unittest.mock import patch
        rows = [row("Finance ministry outlines a new budget", "Daily"),
                row("Public expenditure plan released to parliament", "Review")]
        records = {r["url"]: {"url": "https://example.org/budget"} for r in rows}
        with patch.object(fetch_feeds.news_index, "curated_records", return_value=records):
            self.assertEqual(len(fetch_feeds.mark_provenance(rows, rows)), 1)
            self.assertEqual(sorted(r["evidenceRole"] for r in rows), ["counted", "shared"])

    def test_disjoint(self):
        r = row("22 vessels hit in Strait of Hormuz in December, JMIC says")
        self.assertTrue(desk.bulletin(r)[1])
        self.assertNotEqual(desk.bulletin(r), desk.bulletin(row(r["title"].replace("22","23"))))
        for change in ("November", "December 2025", "December denied", "December in Iraq"):
            self.assertIsNone(desk.bulletin(row(r["title"].replace("December", change))))

    def test_sparse(self):
        days = [(NOW.date()-timedelta(days=i)).isoformat() for i in range(1,15)]
        daily = [dict(day=d,direction=k,count=2) for d in days for k in ("inbound","outbound")]
        oil = {"days":[dict(day=d,crude={"ships":1},petrochem={"ships":0}) for d in days]}
        end = NOW.date()-timedelta(days=1)
        self.assertTrue(desk.comparable_days(daily,oil,end))
        self.assertFalse(desk.comparable_days(daily[:-1],oil,end))
        self.assertFalse(desk.comparable_days(daily+daily[:1],oil,end))
        self.assertFalse(desk.comparable_days(daily,{"days":oil["days"][7:]},end))

        self.assertFalse(desk.comparable_days(daily,{"days":oil["days"][::7]},end))
        oil["days"][0]["crude"]["ships"] = 11
        self.assertFalse(desk.comparable_days(daily,oil,end))

    def test_divergence(self):
        c = dict(through="2026-12-30",current=197,prior=162)
        b = dict(through=c["through"],current=1204634,tankers=19)
        a = dict(through="2026-12-23",current=1107586,tankers=8)
        out = desk.compare(c,b,a)
        self.assertEqual(out["gap"],12.8)
        self.assertEqual(out["rows"][3]["change"],-54.2)
        self.assertIsNone(desk.compare(c,b,b))
        empty = desk.compare(c,b,dict(a,current=0,tankers=0))
        self.assertIsNone(empty["gap"])
        self.assertIsNone(empty["rows"][3]["change"])

    def test_links(self):
        feed = dict(updated=NOW.isoformat(), coverage=dict(state="fresh",partialSources=True),
                    items=[row("President raises taxes"),row("Taxes",theatre="gulf"),
                           row("Fujairah shipments",theatre="gulf"),row("Fujairah shipments",theatre="gulf"),
                           dict(row("Tanker arrives"),t=(NOW+timedelta(minutes=1)).isoformat())])
        out = desk.desk(feed,NOW)
        self.assertTrue(out["partial"])
        profiles = out["profiles"]
        self.assertEqual([c["leads"] for c in profiles["hormuz"]["cases"]],[0,0,0])
        for a, profile in profiles.items():
            for edge in profile["links"]:
                self.assertTrue(any(e["to"]==a for e in profiles[edge["to"]]["links"]))
        self.assertEqual(next(e["leads"] for e in profiles["hormuz"]["links"] if e["to"]=="gulf"),1)
        self.assertIsNone(desk.desk(feed,NOW+timedelta(hours=4))["profiles"]["iran"]["cases"][0]["leads"])
