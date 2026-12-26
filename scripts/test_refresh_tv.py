import json
import os
import unittest
from datetime import datetime, timezone, timedelta

import refresh_tv as r

HERE = os.path.dirname(os.path.abspath(__file__))
NOW = datetime(2026, 12, 2, 16, 0, tzinfo=timezone.utc)


def fixture():
    return open(os.path.join(HERE, "fixtures", "yt_live_aje.html"), encoding="utf8").read()


class ExtractLive(unittest.TestCase):
    def test_extracts_most_frequent_live_video_and_channel(self):
        got = r.extract_live(fixture())
        self.assertEqual(got["video"], "gCNeDWCI0vo")
        self.assertEqual(got["channel"], "UCNye-wNBqNL5ZzHSJj3l8Bg")
        self.assertTrue(got["live"])

    def test_no_live_flag_means_no_video(self):
        html = fixture().replace('"isLive":true', '"isLive":false')
        got = r.extract_live(html)
        self.assertIsNone(got["video"])
        self.assertFalse(got["live"])

    def test_rare_ids_are_ignored(self):
        html = '"isLive":true "videoId":"abcdefghijk" "videoId":"abcdefghijk"'
        self.assertIsNone(r.extract_live(html)["video"])

    def test_canonical_undefined_is_not_used(self):
        self.assertIn('href="undefined"', fixture())
        self.assertEqual(r.extract_live(fixture())["video"], "gCNeDWCI0vo")


class Embeddable(unittest.TestCase):
    def test_status_mapping(self):
        self.assertIs(r.classify_oembed(200), True)
        self.assertIs(r.classify_oembed(401), False)
        self.assertIs(r.classify_oembed(403), False)
        self.assertIsNone(r.classify_oembed(500))
        self.assertIsNone(r.classify_oembed(404))


class Build(unittest.TestCase):
    def setUp(self):
        html = fixture().encode()
        self.fetch = lambda url, timeout=20: (200, html)
        self.embed = lambda v: (True, "Al Jazeera English | Live")

    def build(self, prev=None, fetch=None, embed=None):
        return r.build(prev or {}, NOW, fetch or self.fetch, embed or self.embed)

    def test_aje_entry_has_video_embeddable_and_label(self):
        e = self.build()["channels"]["Al Jazeera English"]
        self.assertEqual(e["video"], "gCNeDWCI0vo")
        self.assertTrue(e["embeddable"])
        self.assertEqual(e["checkedAt"], "2026-12-02T16:00:00Z")
        self.assertEqual(e["funding"], "Qatar-funded")

    def test_cameras_stand_apart_from_the_channels(self):
        built = self.build()
        self.assertEqual(set(built["cameras"]), set(r.CAMERAS))
        self.assertFalse(set(built["cameras"]) & set(built["channels"]))
        # The fixture is Al Jazeera's page, so a camera whose name leads there is refused.
        for name, e in built["cameras"].items():
            self.assertTrue(e["view"] and e["funding"] and not e["video"], name)
        html = fixture().replace("UCNye-wNBqNL5ZzHSJj3l8Bg", r.CAMERAS["Mecca"]["channel"]).encode()
        built = self.build(fetch=lambda url, timeout=20: (200, html))
        self.assertTrue(built["cameras"]["Mecca"]["video"])
        self.assertFalse(built["cameras"]["Medina"]["video"])
        changed = json.loads(json.dumps(built))
        changed["cameras"]["Mecca"].pop("video")
        self.assertNotEqual(r.material(built), r.material(changed))

    def test_every_channel_has_funding_and_slot(self):
        for n, e in self.build()["channels"].items():
            self.assertTrue(e.get("funding"), n)
            self.assertIn(e.get("slot"), {"regional-en", "gulf-ar", "markets", "intl"}, n)

    def test_hls_only_for_allowlist(self):
        ch = self.build()["channels"]
        with_hls = {n for n, e in ch.items() if e.get("hls")}
        self.assertEqual(with_hls, set(r.HLS_ALLOWLIST))
        self.assertEqual(with_hls, {"Al Jazeera English", "Al Jazeera Arabic", "DW News"})
        blob = json.dumps(ch)
        for bad in ("bloomberg.com/media-manifest", "akamaized.net/x=4", "skycdp.com", "cnbc-live", "edgenextcdn"):
            self.assertNotIn(bad, blob)

    def test_link_out_never_embeddable(self):
        ch = self.build()["channels"]
        for n in r.LINK_OUT:
            self.assertTrue(ch[n]["linkOnly"])
            self.assertFalse(ch[n]["embeddable"])
            self.assertNotIn("video", ch[n])
            self.assertNotIn("hls", ch[n])

    def test_channel_swap(self):
        ch = self.build()["channels"]
        for gone in ("France 24 English", "Al Arabiya", "Asharq News"):
            self.assertNotIn(gone, ch)
            self.assertNotIn(gone, r.HLS_ALLOWLIST)
        ab = ch["Asharq Bloomberg"]
        self.assertEqual(r.CHANNELS["Asharq Bloomberg"]["channel"], "UCRJUVYt9gjg8MnlGacySUdg")
        self.assertEqual(ab["handle"], "AsharqNews")
        self.assertNotIn("hls", ab)
        self.assertFalse(ab.get("linkOnly"))
        cn = ch["CNBC Arabia"]
        self.assertIn("CNBC Arabia", r.CHANNELS)
        self.assertNotIn("CNBC Arabia", r.LINK_OUT)
        self.assertEqual(r.CHANNELS["CNBC Arabia"]["handle"], "cnbcarabiaTV")
        self.assertEqual(r.CHANNELS["CNBC Arabia"]["channel"], "UCsHdPPJXT-yKVTLGkn3DSvQ")
        self.assertFalse(cn.get("linkOnly"))
        self.assertNotIn("hls", cn)
        self.assertEqual(cn["funding"], "Commercial; CNBC franchise (Middle East Business News, Dubai)")

    def test_catalogue_counts(self):
        self.assertEqual(len(r.CHANNELS), 12)
        self.assertEqual(len(r.LINK_OUT), 3)
        self.assertEqual(len(self.build()["channels"]), 15)

    def test_embedding_disabled_is_recorded(self):
        e = self.build(embed=lambda v: (False, None))["channels"]["Bloomberg TV"]
        self.assertIs(e["embeddable"], False)

    def test_fetch_failure_reuses_recent_previous_only(self):
        def boom(url, timeout=20):
            raise OSError("down")
        prev = {"channels": {"DW News": {"video": "AAAAAAAAAAA", "embeddable": True,
                                         "checkedAt": "2026-12-01T20:00:00Z"}}}
        e = self.build(prev, fetch=boom)["channels"]["DW News"]
        self.assertEqual(e["video"], "AAAAAAAAAAA")
        self.assertTrue(e["stale"])
        old = {"channels": {"DW News": {"video": "AAAAAAAAAAA", "embeddable": True,
                                        "checkedAt": "2026-11-20T00:00:00Z"}}}
        e = self.build(old, fetch=boom)["channels"]["DW News"]
        self.assertNotIn("video", e)
        self.assertIsNone(e["embeddable"])

    def test_failed_lookup_rejects_future_or_invalid_cached_video(self):
        for timestamp, video in [("2026-12-03T16:00:00Z", "AAAAAAAAAAA"), ("2026-12-02T15:00:00Z", "bad")]:
            prev = {"checkedAt": timestamp, "video": video, "embeddable": True}
            entry = r.check_channel("DW News", r.CHANNELS["DW News"], prev, NOW, lambda *_: (503, b""))
            self.assertTrue(entry["checkFailed"])
            self.assertNotIn("video", entry)

    def test_material_ignores_timestamps(self):
        a = self.build()
        b = r.build({}, NOW + timedelta(hours=1), self.fetch, self.embed)
        self.assertEqual(r.material(a), r.material(b))


if __name__ == "__main__":
    unittest.main()
