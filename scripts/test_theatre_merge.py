"""Merged theatres: stored data that names a retired id must land on the theatre that covers it."""
import json
import unittest
from pathlib import Path

from theatre_merge import MERGED, retire

TAX = json.loads((Path(__file__).resolve().parent.parent / "data" / "taxonomy.json").read_text(encoding="utf-8"))


class MergeTests(unittest.TestCase):
    def test_retired_ids_are_gone_and_point_at_live_theatres(self):
        live = {t["id"] for t in TAX["theatres"]}
        self.assertFalse(live & set(MERGED))
        self.assertLessEqual(set(MERGED.values()), live)

    def test_reports_move_counts_add_up_and_assessments_drop(self):
        doc = retire({"items": [{"theatre": "horn", "theatres": ["horn", "nile", "iran"]}, {"origin": "eastmed"}, {"theatre": "iran"}],
                      "days": [{"counts": {"horn": 2, "nile": 1, "iran": 4}}, {"counts": {"eastmed": 3}}],
                      "theatres": {"horn": {"level": 4}, "nile": {"level": 3}}})
        self.assertEqual(doc["items"], [{"theatre": "nile", "theatres": ["nile", "iran"]}, {"origin": "levant"}, {"theatre": "iran"}])
        self.assertEqual(doc["days"], [{"counts": {"nile": 3, "iran": 4}}, {"counts": {"levant": 3}}])
        self.assertEqual(doc["theatres"], {"nile": {"level": 3}})


if __name__ == "__main__":
    unittest.main()
