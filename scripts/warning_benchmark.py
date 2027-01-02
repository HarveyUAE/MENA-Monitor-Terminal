"""Offline UKMTO sensitivity test, using six-hour headlines at historical commits.

Labels: UKMTO Attack records from data/situation-archive.json (commit and blob
pairs in source). Collapse repeated updates by scope + incident minute.
Use archived eventAt, not the later official publication or collection date.
Exclude #223, #226 and #227 before 30 Nov, #228 with inconsistent clocks and
#277 lacking a nonoverlapping matched control. Labels are attack notices, not
verified losses or independent campaigns. A negative means no matching attack
in these archives, not confirmed calm. Gaps and delayed reports are possible.

For each attack, aim three hours before incident. Match one different date
within two UTC clock hours in the same theatre, excluding control overlaps
within theatre. Positive windows can overlap. Do not infer population rates.
Only assess() is tested. Inputs are the frozen cue-bearing rows from 99
pinned data/feed.json versions, excluding no eligible six-hour cues at build.
No future outcome passed to engine. For changed extraction rules rehydrate
from local copies via --feeds DIR, naming each file <full-commit-sha>.json.
"""
import argparse
import base64
from collections import Counter
from datetime import timedelta
import gzip
import hashlib
import json
import re
from pathlib import Path

if __package__:
    from .early_warning import assess, stamp
else:
    from early_warning import assess, stamp

ROOT = Path(__file__).resolve().parent / 'fixtures'
LABEL_DIGEST = 'd796f535973a108edebc67a44fa704a77a1551efd50e9c9e3ee16b42d432e080'
DIGEST = '7a4cf6e75755f660d7dd2ced875264c1e304b6fc9e326e03c2b288049c847d49'
H = timedelta(hours=1)


def inputs():
    labels = (ROOT / 'ukmto_cases.json').read_bytes()
    if hashlib.sha256(labels).hexdigest() != LABEL_DIGEST:
        raise ValueError('Label fixture hash mismatch')
    manifest = json.loads(labels)
    raw = gzip.decompress(base64.b64decode((ROOT / 'ukmto_signals.json.gz.b64').read_bytes()))
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError('Signal fixture hash mismatch')
    return manifest, {s['sha']: s for s in json.loads(raw)}


def validate(m, snaps):
    ids = set()
    for record in m['events']:
        key = record.get('recordId') or ''
        if (not re.fullmatch(r'ukmto:[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', key)
                or key in ids or record.get('url') != 'https://www.ukmto.org/recent-incidents#' + key[6:]):
            raise ValueError('Invalid or duplicate UKMTO identity')
        ids.add(key)
    used, controls = set(), []
    for ix, ps, ns in m['pairs']:
        ev = m['events'][ix]
        event = stamp(ev['eventAt'])
        scope = ev['scope']
        p, n = (stamp(snaps[k]['at']) for k in (ps, ns))
        published, seen = stamp(ev.get('publishedAt')), stamp(ev.get('firstSeenAt'))
        if (not (event and published and seen and event <= published <= seen)
                or not re.fullmatch(r'UKMTO(?: #\d+)? · Attack · .+', ev.get('title') or '')
                or ev['precision'] != 'minute'
                or not p < event <= p+6*H
                or (scope, event) in used):
            raise ValueError('Invalid event window')
        used.add((scope, event))
        offset = ((p-n).total_seconds()/3600 + 12) % 24
        if p.date() == n.date() or abs(offset-12) > 2.001:
            raise ValueError('Bad control match')
        if any(t == scope and abs(n-u) < 6*H for t, u in controls):
            raise ValueError('Repeated control window')
        if any(e['scope'] == scope and n <= stamp(e['eventAt']) <= n+6*H for e in m['events']):
            raise ValueError('Control contains attack')
        controls.append((scope, n))
    for s in snaps.values():
        at = stamp(s['at'])
        if not at-1*H <= stamp(s['checked']) <= at:
            raise ValueError('Invalid check time')
        for row in s['rows']:
            if not all(at-6*H <= stamp(row[k]) <= at for k in ('t','publishedAt','firstSeenAt') if k in row):
                raise ValueError('Signal outside historical cutoff')


def run(feeds=None):
    m, snaps = inputs()
    validate(m, snaps)
    predictions = {}
    for key, snap in snaps.items():
        rows = snap['rows']
        if feeds:
            data = (Path(feeds) / (key+'.json')).read_bytes()
            gitblob = b'blob ' + str(len(data)).encode() + b'\0' + data
            if hashlib.sha1(gitblob).hexdigest() != snap['blob']:
                raise ValueError('Unexpected feed blob for '+key)
            rows = json.loads(data)['items']
        predictions[key] = assess(rows, snap['at'])
    counts = {'attack': Counter(), 'inferredControl': Counter()}
    results = []
    for i, p, n in m['pairs']:
        ev = m['events'][i]
        entry = {'event': ev['title'], 'scope': ev['scope'], 'eventAt': ev['eventAt']}
        for name, sha in [('attack', p), ('inferredControl', n)]:
            level = predictions[sha][ev['scope']]['horizons']['6h']['level']
            counts[name][level] += 1
            entry[name] = dict(sha=sha, at=snaps[sha]['at'], level=level)
        results.append(entry)
    return dict(input='original' if feeds else 'frozen cues', counts=counts, versions=len(snaps),
                coverage=Counter('unknown' if not s.get('coverage') else
                                 'partial' if s['coverage'].get('partialSources') else
                                 s['coverage'].get('state') for s in snaps.values()),
                recentRows=sum(s['recent'] for s in snaps.values()),
                missingFirstSeen=sum(s['noFirstSeen'] for s in snaps.values()),
                frozenRows=sum(len(s['rows']) for s in snaps.values()), pairs=results)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--feeds')
    parser.add_argument('--details', action='store_true')
    args = parser.parse_args()
    result = run(args.feeds)
    if not args.details:
        result.pop('pairs')
    print(json.dumps(result, indent=2))
