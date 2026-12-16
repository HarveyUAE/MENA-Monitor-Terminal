import json
import unittest
from datetime import datetime, timezone

from refresh_signals import ACCOUNTS, collect, regions, snapshot, theatres

NOW = datetime(2026, 12, 15, tzinfo=timezone.utc)
KEY = "unocha.org"
DID = "did:plc:" + ACCOUNTS[KEY][1]


def feed(title="Floods in Gaza", **changes):
    post = {"author": {"did": DID, "handle": KEY},
            "uri": f"at://{DID}/app.bsky.feed.post/test123",
            "record": {"text": title, "createdAt": NOW.isoformat()}}
    post.update(changes)
    return json.dumps({"feed": [{"post": post}, {"post": post, "reason": {}}]})


class Signals(unittest.TestCase):
    def test_social(self):
        rows = collect(KEY, feed(), NOW)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["areas"], ["Israel & Palestine"])
        self.assertEqual(rows[0]["url"], f"https://bsky.app/profile/{DID}/post/test123")
        with self.assertRaises(ValueError):
            collect(KEY, feed(author={"did": "other", "handle": KEY}), NOW)
        self.assertFalse(collect(KEY, feed(uri="at://other/app.bsky.feed.post/abc"), NOW))

    def test_signals_carry_wire_theatre_keys_next_to_their_region_labels(self):
        row, = collect(KEY, feed("Hezbollah strikes near Beirut as Iran warns Israel"), NOW)
        self.assertEqual(row["areas"], ["Iran", "Israel & Palestine", "Levant & Iraq"])
        self.assertEqual(set(row["theatres"]), {"iran", "levant", "lebanon"})
        self.assertEqual(theatres("Tankers queue at Hormuz"), ["hormuz"])
        self.assertEqual(theatres("South Sudan floods"), [])
        self.assertEqual(theatres("Weather in Brazil"), [])

    def test_area_labels_fill_theatres_the_text_does_not_name(self):
        self.assertEqual(theatres("Security Council LIVE: Syria's fragile progress", ["Levant & Iraq"]), ["syria"])
        self.assertEqual(theatres("Gaza floods claim child's life", ["Israel & Palestine"]), ["levant"])
        self.assertEqual(theatres("Food insecurity is deepening", ["Red Sea"]), ["redsea"])
        self.assertEqual(theatres("Energy shock hits households", ["Gulf"]), ["gulf"])
        self.assertEqual(theatres("Hormuz crisis shock", ["Gulf"]), ["hormuz"])
        self.assertEqual(theatres("Energy crisis hits importers", ["Regional"]), [])

    def test_retained_signals_gain_theatres_when_a_source_is_down(self):
        def offline(url):
            raise TimeoutError

        old_row = dict(source=KEY, title="Floods in Gaza", url="https://bsky.app/x", areas=["Israel & Palestine"],
                       at=NOW.isoformat())
        state = snapshot(dict(sources=[], items=[old_row]), NOW, set(), offline)
        self.assertEqual(state["items"][0]["theatres"], ["levant"])
        self.assertEqual(state["items"][0]["areas"], ["Israel & Palestine"])

    def test_relevance(self):
        self.assertFalse(regions("South Sudan and Gulf of Mexico"))
        self.assertFalse(collect(KEY, feed("We are hiring in Iraq"), NOW))
        self.assertFalse(collect(KEY, feed("News from Brazil"), NOW))
        self.assertFalse(collect(KEY, feed(), NOW.replace(month=11)))
        self.assertFalse(collect(KEY, feed(), NOW.replace(year=2027)))

    def test_web(self):
        raw = b"""<rss><channel><item><title>Lebanon update</title>
        <link>https://news.un.org/story/42</link>
        <pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
        self.assertEqual(len(collect("un", raw, NOW)), 1)
        self.assertFalse(collect("un", raw.replace(b"news.un.org", b"news.un.org@example.org"), NOW))
        with self.assertRaises(ValueError):
            collect("un", b"<!DOCTYPE rss>" + raw, NOW)

    def test_retention_and_holds(self):
        def offline(url):
            raise TimeoutError

        rows = collect(KEY, feed(), NOW)
        old = dict(sources=[dict(id=KEY, checked=NOW.isoformat())], items=rows)
        state = snapshot(old, NOW.replace(day=16), set(), offline)
        self.assertFalse(state["sources"][0]["ok"])
        self.assertEqual(state["sources"][0]["checked"], NOW.isoformat())
        self.assertEqual(state["items"], rows)
        self.assertFalse(snapshot(old, NOW, {rows[0]["url"]}, offline)["items"])
        self.assertFalse(snapshot(old, NOW.replace(day=31), set(), offline)["items"])
