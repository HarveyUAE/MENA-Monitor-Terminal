import unittest
from pathlib import Path

from intake import leads
from strategic import build, instant, matches, read, score


def day(i):
    return f"2026-12-{i:02d}T00:00:00Z"


NOW = instant(day(31))
ROW = dict(analyst="political0s", access="publisher", event="a", criterion="index above 100 at close", baselineSource="frozen model",
           origin="one", reviewer="desk", published=day(1), seen=day(2), frozen=day(3),
           start=day(4), end=day(5), resolved=day(6), prospective=True, edited=False,
           independent=True, explicit=True, status="resolved", source="https://x.com/political0s/status/1",
           outcomeSource="https://record.example/1", probability=.9, baseline=.5, outcome=1)


class Pilot(unittest.TestCase):
    def setUp(self):
        self.book = read(Path(__file__).with_name("pilot.json"))
        self.feed = dict(updated=day(30), items=[])

    def test_scope(self):
        result = build(self.book, self.feed, NOW)
        self.assertEqual({c["language"] for c in result["reviews"]}, set("ar he en tr fa".split()))
        self.assertTrue(all(not c["verified"] for c in result["reviews"]))
        self.assertIsNone(result["diagnostic"]["pairedBrier"])
        self.assertFalse(result["reviews"][-1]["within90Days"])

    def test_contamination(self):
        c = self.book["reviews"][0]
        for extra in (dict(score=100), dict(origin="another", url=c["url"]+"#x")):
            with self.assertRaises(ValueError):
                build(dict(self.book, reviews=[dict(c, **extra)] if "score" in extra
                           else [c, dict(c, **extra)]), self.feed, NOW)
        with self.assertRaises(ValueError):
            build(self.book, dict(self.feed, updated=day(31).replace("2026","2030")), NOW)

    def test_mirror(self):
        self.book["reviews"][0]["access"] = "publisher"
        with self.assertRaises(ValueError):
            build(self.book, self.feed, NOW)

    def test_matching(self):
        self.assertFalse(matches("piranha", "iran"))
        item = dict(eventKey="one", firstSeenAt=day(29), publishedAt=day(28),
                    title="@political0s هرمز")
        self.feed["items"] = [item, item, dict(item, eventKey="future", firstSeenAt=day(31))]
        out = build(self.book, self.feed, NOW)
        self.assertEqual(out["reviews"][0]["relatedEventKeys"], ["one"])
        self.assertEqual(out["mentionLeads"]["political0s"], ["one"])

    def test_aliases(self):
        self.assertEqual(score([ROW]*20, NOW, self.book["analysts"])["eligible"], 0)
        copies = [dict(ROW, event=str(i)) for i in range(20)]
        self.assertEqual(score(copies, NOW, self.book["analysts"])["eligible"], 0)
        for changes in (dict(outcomeSource="https://www.x.com/a/1"), dict(edited=True),
                        dict(outcomeSource="https://m.x.com./a"), dict(access="secondary"),
                        dict(analyst="unknown"), dict(source="https://teapaw.org/a"),
                        dict(frozen=day(5)), dict(prospective=False), dict(explicit=False),
                        dict(status="open"), dict(resolved=day(4))):
            self.assertEqual(score([dict(ROW, **changes)], NOW, self.book["analysts"])["eligible"], 0)

    def test_paired(self):
        loss = dict(ROW, outcome=0, criterion="different outcome", event="b",
                    origin="two", source="https://x.com/political0s/status/2")
        actual, baseline = score([ROW, loss], NOW, self.book["analysts"])["pairedBrier"]
        self.assertAlmostEqual(actual, .41)
        self.assertEqual(baseline, .25)
        with self.assertRaises(ValueError):
            score([dict(ROW, probability=True)], NOW, self.book["analysts"])

    def test_intake(self):
        post = dict(id="2", author_id="1", created_at=day(1), text="untrusted")
        page = dict(includes=dict(users=[dict(id="1", username="political0s", protected=False)]),
                    meta=dict(next_token="x"), data=[post, dict(post, referenced_tweets=[{}])])
        result = leads(page, "1", NOW)
        self.assertTrue(result["morePages"])
        self.assertEqual(len(result["leads"]), 1)
        self.assertNotIn("untrusted", str(result))
        with self.assertRaises(ValueError):
            leads(page, "3", NOW)
        with self.assertRaises(ValueError):
            leads(dict(page, errors=["partial"]), "1", NOW)
