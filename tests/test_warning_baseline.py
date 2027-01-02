"""Clock, provenance and negative-control checks for the fixed comparator."""
import unittest
from scripts.maritime_baseline import H, SPLIT, inputs, known, partition, run, stamp


class BaselineChecks(unittest.TestCase):
    def setUp(self):
        self.row = dict(scope='hormuz', precision='minute', title='UKMTO #123 · Attack · Gulf',
                        recordId='ukmto:example', eventAt='2026-12-20T00:00:00Z',
                        publishedAt='2026-12-20T00:20:00Z', firstSeenAt='2026-12-20T00:30:00Z')

    def test_clock_and_scope(self):
        self.assertEqual(known([self.row, self.row], 'hormuz', SPLIT), ['ukmto:example'])
        self.assertFalse(known([self.row], 'redsea', SPLIT))
        self.assertFalse(known([self.row], 'hormuz', SPLIT + H))
        for key in ('eventAt', 'publishedAt', 'firstSeenAt'):
            for value in ('2026-12-21T00:00:00Z', '2026-12-21T01:00:00Z', None, 'bad'):
                with self.subTest(key=key, value=value):
                    self.assertFalse(known([{**self.row, key: value}], 'hormuz', SPLIT))
        for update in (dict(precision='day'), dict(title='UKMTO #123 · Advisory · Gulf'),
                       dict(firstSeenAt='2026-12-20T00:10:00Z')):
            self.assertFalse(known([{**self.row, **update}], 'hormuz', SPLIT))

    def test_split(self):
        self.assertEqual(partition(SPLIT - 7*H), 'discovery')
        self.assertEqual(partition(SPLIT - 6*H), 'purged')
        self.assertEqual(partition(SPLIT), 'holdout')

    def test_asof_reconstruction_unchanged_by_removing_unseen_records(self):
        events = inputs()[0]['events']
        for row in run(details=True)['rows']:
            now = stamp(row['cutoff'])
            available = [e for e in events if stamp(e['firstSeenAt']) < now
                         and stamp(e['publishedAt']) < now and stamp(e['eventAt']) < now]
            self.assertEqual(row['prior'], known(available, row['scope'], now))
            if row['positive']:
                self.assertNotIn(row['target'], row['prior'])

    def test_known_archive(self):
        out = run()
        self.assertEqual((out['all']['hits'], out['all']['proxyFalseAlarms']), (35, 28))
        self.assertEqual((out['purged'], out['distinctCutoffs']), (2, 99))
        self.assertEqual((out['holdout']['hits'], out['holdout']['proxyFalseAlarms']), (18, 14))
        self.assertEqual(out['holdoutMatched']['attacks'], 13)
        self.assertIsNone(out['holdoutByScope']['redsea']['proxyFalseAlarmRate'])

    def test_first_incident_and_window_overlap(self):
        audit = run()['windowAudit']
        self.assertEqual(audit['earlierIncidentWindows'], 9)
        self.assertEqual(audit['shortestTimeToFirstSeconds'], 16)
        self.assertEqual(audit['attackWindowsOverlappingControls'], 14)
        self.assertEqual(audit['excludedClockConflicts'], 1)
        self.assertEqual(audit['noRecordedPrior24h'], dict(windows=12, alarms=0))
