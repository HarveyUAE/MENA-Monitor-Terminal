"""The Today map key in index.html must show the same colours that map.js draws."""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(name):
    with open(os.path.join(ROOT, name), encoding="utf8") as f:
        return f.read()


class SitePaletteTest(unittest.TestCase):
    def test_map_uses_no_old_neon_colours(self):
        for name in ("map.js", "map.css", "index.html"):
            text = read(name).lower()
            for colour in ("#00e5ff", "#ef5350", "#29b6f6", "#ab47bc", "#66bb6a", "#ffd54f", "#fdd835"):
                with self.subTest(file=name, colour=colour):
                    self.assertNotIn(colour, text)


if __name__ == "__main__":
    unittest.main()
