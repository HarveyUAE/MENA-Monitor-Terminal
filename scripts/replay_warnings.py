"""Offline incident replay. Run python scripts/replay_warnings.py [--json].

The archive contains the items (fields used for assessment) from ten pinned data/feed.json
versions. sha is the commit, blob the GitHub blob SHA for the *original* file.
Use https://github.com/HarveyUAE/MENA-Monitor-Terminal/blob/{sha}/data/feed.json
to audit each observation. No current provider, model or data calls are made.
"""
import argparse
import base64
import gzip
import copy
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ARCHIVE = Path(__file__).resolve().parent / 'fixtures'
DIGEST = '73f7c007903140eb28dd583cc8eaf3b8183e006e2f886f2d03e63ff1c78cbf26'
THEATRES = set('gulf hormuz iran iraq levant lebanon libya nile redsea sudan turkey'.split())
HOURS = {'6h': 6, '24h': 24, '72h': 72, '7d': 168}
# Time anchors are publicly reported incident/response times, NOT launch
# timestamps or evidence that a warning reached a reader by a given time.
OUTCOMES = {
    'riyadh': {
        'theatre': 'gulf', 'anchor': '2026-12-26T11:03:00Z',
        'event': 'Civil defence response to lethal Houthi missile debris in Riyadh, 14:03 Saudi.',
        'sources': [
            'https://www.spa.gov.sa/en/N2765327',
            'https://www.business-standard.com/world-news/2-killed-24-injured-in-saudi-as-intercepted-missile-debris-hits-homes-126122600856_1.html',
        ],
    },
    'jazan': {
        'theatre': 'gulf', 'anchor': '2026-12-30T01:46:00Z',
        'event': 'Report of projectile hitting tanker at Jazan refinery, 04:46 Saudi. Attribution not assumed.',
        'sources': ['https://www.thenationalnews.com/news/mena/2026/12/30/tanker-at-aramco-refinery-struck-by-projectile-ukmto-says/'],
    },
    'iran': {
        'theatre': 'iran', 'anchor': '2027-01-01T22:00:00Z',
        'event': 'First reported blasts around 01:30 Iran during resumption of major joint US-Israeli strikes.',
        'sources': [
            'https://airlive.net/military/2027/01/01/major-new-strikes-underway-on-iran-as-explosions-rock-tehran-and-cities-across-the-country/',
            'https://www.emirates247.com/world/us-israel-launch-new-airstrikes-against-iran-after-months-long-lull-in-fighting/9488',
            'https://www.idf.il/en/mini-sites/iran-israel-war-2027/live-updates-iran-israel-war-2027/idf-live-updates-january-2-2027/',
            'https://www.timesofisrael.com/liveblog_entry/trump-reportedly-says-no-decisions-yet-on-striking-iran-as-israeli-security-cabinet-meets/',
        ],
    },
}
# Only the resumption of the joint campaign has a documented preceding lull.
# Do not label other theatres quiet merely because headlines were absent.
CASES = {
    'f6d5ca4': 'iran', '6aa9fd0': 'riyadh', 'e485388': 'riyadh',
    'd09d14a': 'jazan', '4a18909': 'jazan', '5cf0144': 'iran',
    'fabe516': 'iran', 'fc8e7ad': 'iran', 'e0c3c50': 'iran', '6185736': 'iran',
}
LIMITS = [
    'Purposefully sampled, correlated episodes, including the incident that motivated development. No out-of-sample skill claim.',
    'Only three named event proxies have outcomes. All eleven theatres are exercised. Others remain unscored.',
    'A high theatre warning does not identify a specific attack. An active state alone cannot earn advance-warning credit.',
    'Controls mean no renewed major joint strikes in Iran inside that horizon. Other threats can justify a warning.',
    'Hours are measured to approximate report/response times. No claim of exact lead time, first trigger, delivery or deployment.',
    'Partial publisher coverage. Commit time bounds evidence availability. Publication timestamps alone are insufficient.',
    'Ordinal levels only. No Brier score or calibration claim. Long-term scenarios are unresolved.',
]


def utc(s):
    t = datetime.fromisoformat(s.replace('Z', '+00:00'))
    if t.tzinfo is None:
        raise ValueError('Timezone required')
    return t.astimezone(timezone.utc)


def read_archive():
    parts = [gzip.decompress(base64.b64decode((ARCHIVE / f'warning_archive_{i}.json.gz.b64').read_bytes()))
             for i in (1, 2)]
    data = b''.join(parts)
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError('Archive changed. Reconcile pinned snapshots before scoring.')
    archive = [snap for part in parts for snap in json.loads(part)]
    if [x['sha'][:7] for x in archive] != list(CASES):
        raise ValueError('Incomplete or reordered replay archive')
    return archive


def replay(assess):
    counts = {h: Counter() for h in HOURS}
    observations = []
    for snap in read_archive():
        sha = snap['sha']
        cutoff = utc(snap['committed'])
        if not utc(snap['checked']) <= cutoff:
            raise ValueError(f'Inconsistent observation clock at {sha}')
        rows = [copy.deepcopy(x) for x in snap['items']
                if all(utc(x[field]) <= cutoff for field in ('t', 'firstSeenAt', 'publishedAt'))]
        # Only evidence and clock go into the engine. No outcome labels,
        # post-event records, reconstructed source families or later grades.
        prediction = assess(rows, snap['committed'])
        if set(prediction) != THEATRES:
            raise ValueError(f'Wrong theatre coverage at {sha}')
        event = CASES[sha[:7]]
        target = OUTCOMES[event]
        theatre = target['theatre']
        delta = (utc(target['anchor']) - cutoff).total_seconds() / 3600
        levels = {key: {h: value['horizons'][h]['level'] for h in HOURS}
                  for key, value in prediction.items()}
        results = {}
        for h, duration in HOURS.items():
            level = levels[theatre][h]
            if level not in {'insufficient', 'watch', 'high', 'critical'}:
                raise ValueError(f'Unknown level {level}')
            warning = level in ('high', 'critical')
            if delta <= 0:
                result = 'after'
            elif delta > duration and event != 'iran':
                result = 'unscored'
            elif delta <= duration:
                result = 'hit' if warning else 'miss'
            elif level == 'insufficient':
                result = 'abstain'
            else:
                result = 'false_alarm' if warning else 'clear'
            results[h] = result
            counts[h][result] += 1
        observations.append({
            'sha': sha, 'utc': snap['committed'], 'included': len(rows),
            'futureExcluded': len(snap['items']) - len(rows),
            'partial': snap['coverage']['partialSources'],
            'episode': event, 'hoursToAnchor': round(delta, 2),
            'theatre': theatre, 'active': bool(prediction[theatre]['active']),
            'levels': levels, 'results': results,
        })
    # Collapse repeated positive snapshots to an episode-level 24h view.
    # Negative windows remain distinct, non-overlapping controls for Iran.
    episode_hits = {}
    for event in OUTCOMES:
        hits = [o['hoursToAnchor'] for o in observations
                if o['episode'] == event and o['results']['24h'] == 'hit']
        episode_hits[event] = max(hits, default=None)
    n_pos = len(episode_hits)
    n_neg = sum(counts['24h'][k] for k in ('clear', 'false_alarm', 'abstain'))
    comparison = {
        'model': {'missedEpisodes': sum(t is None for t in episode_hits.values()),
                  'falseAlarms': counts['24h']['false_alarm'], 'abstainedControls': counts['24h']['abstain']},
        'alwaysWarn': {'missedEpisodes': 0, 'falseAlarms': n_neg},
        'neverWarn': {'missedEpisodes': n_pos, 'falseAlarms': 0},
    }
    return {'outcomes': OUTCOMES, 'observations': observations, 'counts': counts,
            'earliestSampledWarningHours24h': episode_hits, 'comparison24h': comparison,
            'limits': LIMITS}


def main():
    if __package__:
        from .early_warning import assess
    else:
        from early_warning import assess
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    report = replay(assess)
    if args.json:
        print(json.dumps(report, indent=2))
        return
    for o in report['observations']:
        print(o['utc'], o['episode'], o['hoursToAnchor'], 'active=', o['active'],
              *(f"{h}={o['levels'][o['theatre']][h]}/{o['results'][h]}" for h in HOURS))
    print(json.dumps(report['counts'], indent=2))
    print('Earliest sampled 24h warning, hours to proxy', report['earliestSampledWarningHours24h'])
    print('24h comparison', report['comparison24h'])
    print(*LIMITS, sep='\n')


if __name__ == '__main__':
    main()
