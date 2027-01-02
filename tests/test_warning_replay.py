"""Replay integrity checks independent of the fitted or proposed rules."""
import unittest

from scripts.replay_warnings import HOURS, THEATRES, replay, utc


class ReplayTests(unittest.TestCase):
    def result(self, level):
        def fake(rows, now):
            self.assertTrue(all(utc(x['t']) <= utc(now) for x in rows))
            self.assertFalse(any('outcome' in x for x in rows))
            return {t: {'active': True, 'horizons': {h: {'level': level} for h in HOURS}}
                    for t in THEATRES}
        return replay(fake)

    def test_always_warn_does_not_earn_post_event_credit(self):
        r = self.result('critical')
        self.assertEqual(r['counts']['24h'], {'hit': 5, 'false_alarm': 2, 'after': 3})
        self.assertEqual(sum(x['futureExcluded'] for x in r['observations']), 1)
        self.assertEqual(r['comparison24h']['model']['falseAlarms'], 2)
        self.assertEqual(len(r['earliestSampledWarningHours24h']), 3)

    def test_abstention_is_neither_a_correct_negative_nor_a_warning(self):
        r = self.result('insufficient')
        self.assertEqual(r['counts']['24h'], {'miss': 5, 'abstain': 2, 'after': 3})
        self.assertEqual(r['comparison24h']['model']['missedEpisodes'], 3)
        self.assertEqual(r['counts']['6h']['unscored'], 2)
