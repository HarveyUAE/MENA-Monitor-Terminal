import unittest
from scripts.warning_benchmark import inputs, run, validate


class MaritimeReplay(unittest.TestCase):
    def test_match_counts(self):
        r = run()
        self.assertEqual(len(r['pairs']), 50)
        self.assertEqual(r['versions'], 99)
        self.assertEqual(sum(r['counts']['inferredControl'].values()), 50)
        self.assertEqual(sum(r['counts']['attack'].values()), 50)

    def test_reject_outcome_as_control(self):
        m, s = inputs()
        m['pairs'][0][2] = m['pairs'][0][1]
        with self.assertRaises(ValueError):
            validate(m, s)

    def test_reject_future_record(self):
        m, s = inputs()
        next(x for x in s.values() if x['rows'])['rows'][0]['firstSeenAt'] = '2031-01-01T00:00:00Z'
        with self.assertRaises(ValueError):
            validate(m, s)
