"""Adversarial probes against synthetic non-news records. No I/O or feeds."""
from copy import deepcopy
import unittest
from scripts.early_warning import assess, stamp
from scripts.warning_context import build, collect, valid_link

AT = '2027-01-02T12:30:00Z'
NOW = stamp(AT)
CHECK = '2027-01-02T12:10:00Z'
FUTURE = '2027-01-02T12:45:00Z'
STALE = '2026-12-31T12:10:00Z'


def allowed(url):
    return True


class Context(unittest.TestCase):
    def setUp(self):
        self.warning = dict(at=CHECK, status='partial', theatres=assess([], CHECK))
        self.notice = dict(url='https://ae.usembassy.gov/security-alert/', date='2027-01-02',
                           kind='Security alert', text='Take cover now')
        self.alerts = dict(items=[self.notice], checkedAt=CHECK, triedAt=CHECK)
        self.advice = dict(checkedAt=CHECK, level=4, was=3, url='https://travel.state.gov/country')
        self.travel = dict(countries={'AE': dict(us=self.advice, alerts=self.alerts)})
        self.report = dict(title='UKMTO #4 · Attack · Strait of Hormuz', precision='minute',
                           source='ukmto', scope='hormuz', recordId='ukmto:id1', kind='official',
                           url='https://www.ukmto.org/recent-incidents#id1', noticeFacts={'type':'Attack'},
                           firstSeenAt=CHECK, publishedAt='2027-01-02T12:00:00Z')
        self.event = dict(reports=[self.report], evidenceVersion='v1', firstSeenAt=CHECK,
                          updatedAt=CHECK, scope='hormuz')
        self.uk = dict(status='ok', checkedAt=CHECK, lastSuccessAt=CHECK)
        self.situation = dict(checkedAt=CHECK, curatedOnly=False, sources={'ukmto':self.uk},
                              events=[self.event])
        self.gps = dict(generatedAt=CHECK, scans=[dict(at=CHECK, cells={'x':['PRIVATE']})],
                        areas='7/13', windowHours=6)

    def context(self, old=None, permit=allowed):
        return build(self.warning, self.travel, self.situation, self.gps, old or {}, NOW, permit)

    def test_notices_do_not_edit_warning_or_expose_ids(self):
        prior = deepcopy(self.warning)
        result = self.context()
        self.assertEqual(self.warning, prior)
        self.assertNotIn('PRIVATE', str(result))
        self.assertEqual(result['coverage']['aviation']['areas'], '7/13')
        self.assertEqual(set(result['theatres']), set(prior['theatres']))
        self.assertEqual([x['kind'] for x in result['theatres']['gulf']['notices']], ['embassy'])
        self.assertEqual(result['theatres']['hormuz']['notices'][0]['revision'], 'v1')

    def test_duplicate_and_held(self):
        self.event['reports'].append(deepcopy(self.report))
        self.alerts['items'].append(deepcopy(self.notice))
        out = self.context()['theatres']
        for k in ['gulf','hormuz']:
            self.assertEqual(len(out[k]['notices']), 1)
        self.assertFalse(any(x['notices'] for x in self.context(permit=lambda u:False)['theatres'].values()))

    def test_reject_unusable_edition(self):
        for t in (FUTURE, STALE):
            self.warning['at'] = t
            self.assertEqual(self.context()['status'], 'unavailable')
        self.warning['at'] = CHECK
        del self.warning['theatres']['nile']
        self.assertEqual(self.context()['status'], 'unavailable')

    def test_only_new_observed_change(self):
        old = self.context()
        self.assertEqual(len(self.context(old)['theatres']['gulf']['notices']), 1)
        old['levels']['AE'].update(value=3, checked='2027-01-02T11:40:00Z')
        self.assertIn('advice change', [x['kind'] for x in self.context(old)['theatres']['gulf']['notices']])
        old['at'] = STALE
        self.assertNotIn('advice change', [x['kind'] for x in self.context(old)['theatres']['gulf']['notices']])

    def test_time_and_source_quality(self):
        for t in [STALE, FUTURE]:
            self.uk['lastSuccessAt'] = self.alerts['triedAt'] = self.gps['scans'][0]['at'] = t
            c = self.context()
            self.assertNotIn('aviation', c['coverage'])
            self.assertFalse(c['theatres']['gulf']['notices'])
            self.assertFalse(c['theatres']['hormuz']['notices'])

    def test_maritime_rejects_mismatched_or_impossible_records(self):
        for changes in [dict(scope='redsea'), dict(kind='wire'), dict(precision='day'),
                        dict(publishedAt=FUTURE), dict(firstSeenAt='2027-01-02T12:25:00Z')]:
            with self.subTest(changes=changes):
                self.event['reports'] = [dict(self.report, **changes)]
                self.assertFalse(self.context()['theatres']['hormuz']['notices'])

    def test_host(self):
        for host in ('ae.usembassy.gov.evil.test', 'a@ae.usembassy.gov', ':password@ae.usembassy.gov',
                     'ae.usembassy.gov:0', 'ae.usembassy.gov:444'):
            with self.subTest(host=host):
                self.assertFalse(valid_link('https://' + host + '/news', 'ae.usembassy.gov'))

    def test_ended_notices_cannot_support_active_protection(self):
        for wording in ('The shelter-in-place order has been lifted', 'No evacuation required',
                        'Evacuation order rescinded'):
            with self.subTest(wording=wording):
                self.notice['text'] = wording
                self.assertNotEqual(self.context()['theatres']['gulf']['cases'][1]['reading'], 'supporting cues')

    def test_attack_is_not_a_precaution(self):
        self.assertNotEqual(self.context()['theatres']['hormuz']['cases'][1]['reading'], 'supporting cues')

    def test_one_source_does_not_establish_commitment_and_posture(self):
        self.warning['theatres']['iran']['horizons']['24h'].update(
            groups=1, preparation=['decision','readiness'])
        self.assertNotEqual(self.context()['theatres']['iran']['cases'][0]['reading'], 'supporting cues')

    def test_protective_scope(self):
        for text, count in [('Shelter in place. Do not leave your home.', 1),
                            ('Shelter-in-place order terminated', 0)]:
            self.notice['text'] = text
            with self.subTest(text=text):
                self.assertEqual(len(self.context()['theatres']['gulf']['notices']), count)

    def test_maritime_negation(self):
        self.report.update(noticeFacts={'type':'Advisory'}, excerpt='No elevated electronic interference has been observed.')
        self.assertFalse(self.context()['theatres']['hormuz']['notices'][0]['protective'])

    def test_last_success_cutoff(self):
        self.uk['lastSuccessAt']='2027-01-02T11:54:00Z'
        self.assertFalse(self.context()['theatres']['hormuz']['notices'])
