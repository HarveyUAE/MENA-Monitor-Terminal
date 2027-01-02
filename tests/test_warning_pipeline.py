"""Explicit operational boundaries of the experimental workflow."""
import unittest
from scripts.early_warning import AREAS, WINDOWS, snapshot, assess
from scripts.replay_warnings import read_archive

NOW = "2027-01-02T01:00:00Z"


def make(when=NOW):
    return dict(items=[], coverage=dict(state="fresh", partialSources=True),
                checkedAt=when, lastSuccessfulCheck=when)


class Pipeline(unittest.TestCase):
    def test_areas_and_explicit_preparations(self):
        for key in AREAS:
            rows = [dict(title=title, theatre=key, source=str(i), url=f"https://example.org/{i}", t=NOW, grade="B2")
                    for i, title in enumerate(("Foreign ministry evacuates embassy staff",
                                               "Government authorizes airstrikes",
                                               "Authorities close airspace"))]
            out = assess(rows, NOW)
            self.assertEqual(set(out[key]["horizons"]), set(WINDOWS))
            self.assertEqual(out[key]["horizons"]["6h"]["level"], "critical")
            self.assertTrue(all(v["horizons"]["24h"]["level"] == "insufficient"
                                for t, v in out.items() if t != key))

    def test_unusable(self):
        for feed in [make("2027-01-01T22:59:00Z"), make("2027-01-02T02:00:00Z"),
                     dict(make(), curatedOnly=True), dict(make(), coverage={"state":"fresh", "servedStale":True}),
                     dict(make(), coverage={"state":"fresh","providerDegraded":True})]:
            self.assertEqual(snapshot(feed,NOW)["theatres"], {})

    def test_history(self):
        s = snapshot(make(), NOW)
        self.assertEqual(s["status"], "partial")
        self.assertEqual(len(snapshot(make(), NOW, s)["history"]), 1)
        self.assertEqual(len(snapshot(make(), "2027-01-02T01:15:00Z", s)["history"]), 2)
        with self.assertRaises(ValueError):
            snapshot(make(), NOW, dict(s, at="2027-01-02T01:15:00Z"))

    def test_ongoing_is_separate(self):
        c = dict(active=True, checkedAt=NOW, theatres=["iran"])
        self.assertTrue(snapshot(make(), NOW, campaign=c)["theatres"]["iran"]["active"])
        for t in ["2026-12-31T23:00:00Z", "2027-01-02T01:30:00Z"]:
            self.assertFalse(snapshot(make(), NOW, campaign=dict(c,checkedAt=t))["theatres"]["iran"]["active"])

    def test_frozen_development_and_onset(self):
        before, after = read_archive()[-2:]
        pred = assess(before["items"], before["committed"])["iran"]
        self.assertFalse(pred["active"])
        h = pred["horizons"]["24h"]
        self.assertEqual(h["level"], "high")
        self.assertEqual(h["review"]["strictLevel"], "watch")
        self.assertTrue(h["review"]["sensitiveTo"])
        self.assertTrue(assess(after["items"], after["committed"])["iran"]["active"])
