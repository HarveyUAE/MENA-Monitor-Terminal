"""data/taxonomy.json is the one table of theatre and storyline names; every consumer must agree with it."""
import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

TAX = json.loads((ROOT / "data" / "taxonomy.json").read_text(encoding="utf-8"))
THEATRES = {t["id"]: t for t in TAX["theatres"]}


def read(name):
    return (ROOT / name).read_text(encoding="utf-8")


class TaxonomyTest(unittest.TestCase):
    def test_browser_copy_is_in_sync(self):
        done = subprocess.run([sys.executable, str(SCRIPTS / "sync_taxonomy.py"), "--check"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_every_theatre_is_complete_and_names_are_unique(self):
        names = [t["name"] for t in TAX["theatres"]]
        self.assertEqual(len(names), len(set(names)))
        for t in TAX["theatres"]:
            for key in ("id", "name", "short", "kind", "storyline", "area", "tvScope"):
                self.assertTrue(t.get(key), (t["id"], key))
            self.assertEqual(sorted(t["map"]), ["lat", "layer", "lon", "zoom"])
            self.assertIn(t["area"], TAX["areas"])

    def test_collector_theatres_exist(self):
        import fetch_feeds
        ids = {row[0] for row in fetch_feeds.THEATRES}
        self.assertLessEqual(ids, set(THEATRES))
        self.assertIn("gulf", THEATRES)   # the collector's fallback theatre

    def test_map_table_in_index_html_uses_the_taxonomy(self):
        html = read("index.html")
        block = html[html.index("const T=["):html.index("const TM=Object.fromEntries")]
        ids = re.findall(r'^\["(\w+)",taxName\("\1"\),taxKind\("\1"\),taxLonLat\("\1"\),', block, re.M)
        self.assertEqual(sorted(ids), sorted(THEATRES))

    def test_storylines_agree_with_the_taxonomy(self):
        js = read("storylines.js")
        found = re.findall(r'id: "([\w-]+)", name: nm\("\1", "([^"]+)"\), theatres: \[([^\]]*)\]', js)
        self.assertEqual(sorted(f[0] for f in found), sorted(s["id"] for s in TAX["storylines"]))
        lines = {s["id"]: s for s in TAX["storylines"]}
        for sid, fallback, theatres in found:
            self.assertEqual(re.findall(r'"(\w+)"', theatres), lines[sid]["theatres"], sid)
            self.assertEqual(fallback, lines[sid]["name"], sid)
        for s in TAX["storylines"]:
            self.assertLessEqual(set(s["theatres"]), set(THEATRES))
            if len(s["theatres"]) == 1 and not s.get("thematic"):
                self.assertEqual(s["name"], THEATRES[s["theatres"][0]]["name"], s["id"])
            if s.get("primary"):
                self.assertEqual(s["name"], THEATRES[s["primary"]]["name"], s["id"])
        for t in TAX["theatres"]:
            self.assertIn(t["id"], lines[t["storyline"]]["theatres"], t["id"])

    def test_tv_scopes_use_taxonomy_labels(self):
        js = read("tv.js")
        scopes = re.findall(r'^\s{4}(\w+): \{ label: tvLabel\("(\w+)", "([^"]+)"\)', js, re.M)
        self.assertEqual(sorted(k for k, _, _ in scopes), sorted(TAX["scopes"]))
        for key, arg, fallback in scopes:
            self.assertEqual(key, arg)
            scope = TAX["scopes"][key]
            label = THEATRES[scope["theatre"]]["name"] if scope.get("theatre") else scope["label"]
            self.assertEqual(fallback, label)
        for key, scope in TAX["scopes"].items():
            for id_ in scope.get("theatres") or []:
                self.assertIn(id_, THEATRES)
                self.assertIn(id_, re.search(r"theatres: (\[[^\]]*\]|null)", js[js.index(f"    {key}: {{"):]).group(1).replace('"', "") if scope.get("theatres") else "")

    def test_area_names_exist_in_the_signals_collector(self):
        import refresh_signals
        self.assertTrue(set(TAX["areas"]) <= set(refresh_signals.REGIONS))

    def test_no_consumer_keeps_its_own_theatre_names(self):
        for name, banned in {"implications.js": ["Red Sea and Suez", '"Türkiye"'], "following.js": ["Israel and Gaza"],
                             "briefings.js": ["Israel & Palestine"], "situation.js": ["Red Sea and Suez"],
                             "tv.js": ["Red Sea & Suez"], "index.html": ["Red Sea and Suez"]}.items():
            text = read(name)
            for phrase in banned:
                self.assertNotIn(phrase, text, f"{name} still hard-codes {phrase}")

    def test_atom_feed_uses_taxonomy_names(self):
        import build_atom
        self.assertEqual(build_atom.THEATRES, {t["id"]: t["name"] for t in TAX["theatres"]})


if __name__ == "__main__":
    unittest.main()
