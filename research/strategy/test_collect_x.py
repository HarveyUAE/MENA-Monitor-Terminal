import copy
import unittest
from datetime import datetime, timezone

from collect_x import HERE, PINS, normalize, read, validate


class Sample(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now(timezone.utc)
        self.pages = {h: dict(returned=0, items=[]) for h in PINS}
        self.post = dict(platform=dict(id="2138579609016750502", source="twitter",
                                      url="https://x.com/political0s/status/2138579609016750502"),
                         publishedAt="2026-12-31T10:00:00Z",
                         content=dict(author=dict(id=PINS["political0s"], username="political0s"),
                                      text="untrusted"),
                         metadata=dict(isQuote=False, isReply=False, isRetweet=False))
        self.pages["political0s"] = dict(returned=2, items=[self.post, copy.deepcopy(self.post)])

    def test_unique(self):
        sample = normalize(self.pages, self.now)
        self.assertEqual(validate(sample, self.now)["standalone"], 0)
        self.assertNotIn("untrusted", str(sample))

    def test_skip(self):
        self.pages["political0s"] = dict(returned=1, items=[self.post])
        for field in ("isQuote", "isReply", "isRetweet"):
            self.post["metadata"][field] = True
            self.assertEqual(normalize(self.pages, self.now)["accounts"]["political0s"]
                             ["excluded"], {"referencedOrUnknown": 1})
            self.post["metadata"][field] = False

    def test_conflict(self):
        self.post["metadata"]["isQuote"] = True
        self.assertEqual(validate(normalize(self.pages, self.now), self.now)["standalone"], 0)

    def test_spoof(self):
        self.post["content"]["author"]["id"] = "0"
        with self.assertRaises(ValueError):
            normalize(self.pages, self.now)

    def test_not_evidence(self):
        sample = read(HERE / "sample.json")
        self.assertEqual(validate(sample, self.now)["scored"], 0)
        sample["reviews"] = [{"verified": True}]
        with self.assertRaises(ValueError):
            validate(sample, self.now)
