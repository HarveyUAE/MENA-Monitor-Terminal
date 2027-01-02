import unittest
from scripts.early_warning import extract, stamp


class Direction(unittest.TestCase):
    def test_no_fresh_intent_or_restraint_from_commentary(self):
        now = '2027-01-02T12:25:00Z'
        for title in [
            "Democrats prepare move to block Trump's military strikes on Iran",
            "Trump decided when to strike Iran, but Israel spent months preparing the operation",
            "Burnham urged Trump to consider ‘alternatives’ to Iran attacks in call",
            "From 'nothing imminent' to war: Trump’s ambiguous messages on Iran",
            "Iranian airspace expected to stay closed after strikes on Tehran",
        ]:
            with self.subTest(title=title):
                r = extract(dict(title=title, source="Wire", t=now, theatre="iran"), stamp(now))
                self.assertFalse(set((r or {}).get('cues', [])) & {'decision','readiness','deliberation','restraint'})
