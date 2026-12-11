"""The Today map key in index.html must show the same colours that map.js draws."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf8") as f:
        return f.read()


class SitePaletteTest(unittest.TestCase):
    def test_today_map_key_matches_map_colours(self):
        js = read("map.js")
        tags = dict(re.findall(r'(\w+):"(#[0-9a-f]{6})"', re.search(r"const TAG_COLORS = \{(.*?)\};", js).group(1)))
        extra = dict(re.findall(r'(MARITIME_COLOR|CHOKEPOINT_COLOR) = "(#[0-9a-f]{6})"', js))
        key = dict((label, colour) for colour, label in re.findall(
            r'<i style="--c:(#[0-9a-f]{6})"></i>([^<]+)</li>',
            re.search(r'<ul class="map-key" id="todayMapKey".*?</ul>', read("index.html")).group(0)))
        want = {"Maritime incidents": extra["MARITIME_COLOR"], "Security": tags["Conflict"], "Maritime": tags["Shipping"],
                "Energy": tags["Energy"], "Sanctions": tags["Sanctions"], "Politics and talks": tags["Politics"],
                "Macro and markets": tags["Markets"], "Chokepoints": extra["CHOKEPOINT_COLOR"]}
        self.assertEqual(key, want)

    def test_map_uses_no_old_neon_colours(self):
        for name in ("map.js", "map.css", "index.html"):
            text = read(name).lower()
            for colour in ("#00e5ff", "#ef5350", "#29b6f6", "#ab47bc", "#66bb6a", "#ffd54f", "#fdd835"):
                with self.subTest(file=name, colour=colour):
                    self.assertNotIn(colour, text)


if __name__ == "__main__":
    unittest.main()
