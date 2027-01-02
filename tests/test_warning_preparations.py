"""The independent preparation check is a diagnostic only."""
import unittest
from scripts.early_warning import AREAS, assess, snapshot
from scripts.replay_warnings import read_archive

NOW = '2027-01-02T12:00:00Z'
AT = '2027-01-02T09:00:00Z'
PLACES = dict(gulf='Dubai', hormuz='Hormuz', iran='Iran', iraq='Iraq', lebanon='Lebanon',
              levant='Israel', libya='Libya', nile='Egypt', redsea='Yemen', sudan='Sudan', turkey='Turkey')


def report(title, i, **changes):
    defaults = dict(title=title, source=f'Desk {i}', url=f'https://desk{i}.example/r/{i}',
                    reportingOrigin=f'Origin {i}', grade='B2', t=AT, publishedAt=AT, firstSeenAt=AT)
    return {**defaults, **changes}


def state(rows, key='iran'):
    return assess(rows, NOW)[key]['preparations']['state']


A = report('UK withdraws diplomats from Iran', 1)
B = report('Britain evacuates embassy staff from Iran', 2)
C = report('President weighs strikes on Iran', 3)


class Preparations(unittest.TestCase):
    def test_all_desks_and_primary_independence(self):
        self.assertEqual(set(PLACES), set(AREAS))
        for key, place in PLACES.items():
            a = report('UK withdraws diplomats from ' + place, 1)
            for title, expected in [('Britain evacuates staff from ' + place, 'corroborated'),
                                    (place + ' closes airspace', 'multiple'),
                                    ('President weighs strikes on ' + place, 'convergence')]:
                rows = [a, report(title, 2)]
                current = assess(rows, NOW)
                view = current[key]
                self.assertEqual(view['preparations']['state'], expected, (key, title))
                self.assertEqual(len(view['preparations']['evidence']), 2)
                self.assertEqual(set(view['preparations']['sensitiveTo']), {'Desk 1', 'Desk 2'})
                self.assertEqual(assess(rows[::-1], NOW), current)
                self.assertTrue(all(v['preparations']['state'] == 'insufficient'
                                    for k, v in current.items() if k != key))
                if expected == 'convergence':
                    self.assertEqual(view['horizons']['6h']['level'], 'watch')

    def test_no_independent_origin(self):
        for a, b in [
            (A, dict(B, reportingOrigin='')), (A, dict(B, reportingOrigin=A['reportingOrigin'])),
            (A, dict(B, url='https://news.desk1.example/another')),
            (A, dict(B, title='Breaking: '+A['title'])),
            (dict(A, reportingOrigin='AP'), dict(B, reportingOrigin='Associated Press')),
            (dict(A, reportingOrigin='FCDO'), dict(B, reportingOrigin='UK Foreign Office')),
            (dict(A, evidenceFamily='Reuters'), dict(B, evidenceFamily='Reuters')),
            (A, dict(B, title='Britain says it evacuated embassy staff from Iran')),
            (A, dict(B, title='France withdraws diplomats from Iran')),
            (A, dict(B, title='UK withdraws diplomats from Tehran')),
        ]:
            self.assertEqual(state([a, b]), 'single', b)
        bridge = dict(C, source=A['source'], reportingOrigin=B['reportingOrigin'])
        self.assertEqual(state([A, B, bridge]), 'single')

    def test_matching_formation_and_direction(self):
        a = report('US deploys tanks to Iran', 1)
        for title in ['US sends jets to Iran', 'US deploys tanks from Iran to Europe',
                      'US deploys tanks in Iran for annual parade']:
            self.assertEqual(state([a, report(title, 2)]), 'single')
        for key, place in PLACES.items():
            if key in ('hormuz', 'gulf'):
                continue
            self.assertEqual(state([report(place+' deploys tanks in '+place, 1),
                                    report(place+' sends tanks to '+place, 2)], key), 'corroborated', key)

    def test_censor_clocks_quality_and_moderation(self):
        for changes in [dict(firstSeenAt=None), dict(firstSeenAt='2027-01-02T12:01:00Z'),
                        dict(t='2027-01-01T23:59:59Z'), dict(publishedAt='invalid'),
                        dict(held=True), dict(contested=True), dict(undated=True), dict(label='state'),
                        dict(correction=True), dict(evidenceRole='shared'), dict(grade='C3'),
                        dict(url='http://example.org/'), dict(withdrawn=True)]:
            self.assertEqual(state([A, dict(B, **changes)]), 'single', changes)
        self.assertEqual(state([A, dict(B, t='2027-01-02T00:00:00Z')]), 'corroborated')
        self.assertEqual(snapshot(dict(items=[A, B], checkedAt=AT, lastSuccessfulCheck=AT,
                                       coverage={'state':'fresh'}), NOW)['theatres'], {})

    def test_no_false_discussion_or_action(self):
        for title in ['Iran weighs airline strike over wages', 'US orders probe into attack in Iran',
                      'Iran orders attack victims to leave hospital', 'Trump weighs strikes on Iran: 2025 timeline',
                      'Trump weighs strikes on Iran but cancels planned action', 'Iran orders attack suspects detained', 'Iran vows to stop attack']:
            self.assertEqual(state([A, report(title, 4)]), 'single', title)
        for title in ['Iran closes airspace following missile strikes', 'Iran closes airspace due to technical fault',
                      'Iran refuses to close airspace', 'Iran deploys troops in annual parade',
                      'UK weighs whether to evacuate staff from Iran', 'UK plans to withdraw diplomats from Iran',
                      'Iran deploys troops to Iraq', 'UK evacuates diplomats', 'Iran halts transit support']:
            self.assertEqual(state([C, report(title, 4, theatre='iran')]), 'insufficient', title)
        self.assertEqual(state([A, report('Iraq closes airspace', 2)]), 'single')
        self.assertEqual(state([C, report('US weighs attacks on Iran', 5)]), 'insufficient')

    def test_archive_convergence_does_not_claim_confirmation(self):
        archive = {s['sha'][:7]: s for s in read_archive()}
        for key in ('f6d5ca4', '5cf0144'):
            s = archive[key]
            self.assertEqual(assess(s['items'], s['committed'])['iran']['preparations']['state'], 'insufficient')
        s = archive['fc8e7ad']
        view = assess(s['items'], s['committed'])['iran']
        self.assertEqual(view['preparations']['state'], 'convergence')
        self.assertEqual(view['horizons']['6h']['level'], 'watch')
        self.assertFalse(view['active'])
        self.assertEqual(view['preparations']['sensitiveTo'], [])

    def test_dense_iran_timing(self):
        from scripts.replay_preparations import replay
        results = replay()
        self.assertEqual([x['state'] for x in results], ['insufficient'] * 12 + ['convergence'] * 22)
        self.assertTrue(all(x['partial'] for x in results))
        self.assertEqual(results[12]['at'], '2027-01-01T18:02:00.000Z')
        self.assertEqual(next(x['at'] for x in results if x['sixHour'] == 'high'),
                         '2027-01-01T21:16:33.000Z')
