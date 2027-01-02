import unittest
from scripts.early_warning import extract, stamp, forward_cues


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

    def test_consequences_are_context_across_theatres(self):
        from scripts.early_warning import AREAS, assess
        now = '2027-01-02T12:25:00Z'
        for key in AREAS:
            rows = [dict(title=title, theatre=key, source=str(i), url=f'https://desk.example/{i}',
                         grade='B2', t=now) for i, title in enumerate([
                'Airlines cancel flights after joint strikes',
                'Officials on high alert following missile attacks',
                'Airspace closes amid renewed air strikes',
                'Military suspends transit support for shipping companies',
                'Government threatens oil exports after airstrikes',
                'Leader vows retaliation'])]
            view = assess(rows, now)[key]
            original = view['horizons']['6h']
            self.assertEqual(original['level'], 'critical', key)
            for horizon in view['horizons'].values():
                check = horizon['review']['direction']
                self.assertEqual(check['level'], 'watch', key)
                self.assertEqual(check['remaining'], ['decision'])
                self.assertIn('aviation', check['removed'])
            self.assertFalse(view['active'])

    def test_preserve_distinct_future_actions(self):
        now = '2027-01-02T12:25:00Z'
        for title, cue in [
            ('Iran closes airspace as Israel vows to strike tonight', 'decision'),
            ('Iran closes airspace as Israel vows to strike tonight', 'aviation'),
            ('Iran halts transits through Hormuz', 'maritime'),
            ('Troops on high alert as Trump weighs more strikes', 'deliberation'),
            ('After strikes, Iran closes airspace ahead of further attacks', 'aviation'),
            ('Iran vows revenge after deadly attack', 'decision'),
            ('Coalition vows firm response after drone strikes', 'decision'),
            ('Pakistan deploys troops as Houthi attacks mount', 'readiness'),
            ('Flights suspended ahead of possible attacks', 'aviation'),
            ('Authorities halt transit through Hormuz', 'maritime'),
            ('Leader vows retaliation after strikes on Iran', 'decision'),
            ('After strikes on Iran, government plans to retaliate', 'decision'),
            ('Airlines cancel flights after warnings of possible attacks', 'aviation'),
            ('Iran closes airspace amid fears of new strikes', 'aviation'),
        ]:
            with self.subTest(title=title):
                self.assertIn(cue, forward_cues(title.casefold()))
