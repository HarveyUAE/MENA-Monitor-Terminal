import unittest
from live import recent_posts
from strategic import instant

NOW = instant("2026-12-31T00:00:00Z")
POST = "<item><link>https://political0.substack.com/p/test</link><pubDate>Wed, 30 Dec 2026 00:00:00 GMT</pubDate></item>"
RSS = ("<rss><channel><link>https://political0.substack.com/</link>" + POST*2 + "</channel></rss>").encode()


class Publication(unittest.TestCase):
    def test_filter(self):
        self.assertEqual(recent_posts(RSS, NOW, lambda _: True), 1)
        self.assertEqual(recent_posts(RSS, NOW, lambda _: False), 0)
        self.assertEqual(recent_posts(RSS.replace(b"2026", b"2027"), NOW, lambda _: True), 0)

    def test_reject(self):
        for raw in (b"<!DOCTYPE rss>" + RSS, RSS.replace(b"political0", b"other")):
            with self.assertRaises(ValueError):
                recent_posts(raw, NOW, lambda _: True)
