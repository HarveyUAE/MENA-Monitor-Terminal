"""Offline six-hour recurrence comparator, independent of production warning rules.

One same-scope UKMTO Attack in the previous 24 hours by incident clock, with
both publication and first observation strictly before the prediction cutoff.
The rule, 21 December split and six-hour boundary purge were fixed before
scoring this comparator. No training. Earlier holdout reports become available
to subsequent predictions only when their clocks permit it.

The holdout is a retrospective temporal partition of a previously reviewed
archive, not a blind prospective test. Data quality limits include archive
attrition, later edits not captured in observation timestamps, overlapping
positive windows, intentionally matched sampling and inferred controls.
A control alarm is a proxy false alarm only. No precision or calibration claim.
"""
import argparse
import json

if __package__:
    from .warning_benchmark import H, inputs, stamp, validate
else:
    from warning_benchmark import H, inputs, stamp, validate

SPLIT = stamp('2026-12-21T00:00:00Z')


def known(events, scope, at):
    ids = set()
    for e in events:
        if (scope != e.get('scope') or not e.get('recordId')
                or e.get('precision') != 'minute' or ' · Attack · ' not in e.get('title', '')):
            continue
        occurred, published, seen = (stamp(e.get(k)) for k in
                                     ('eventAt', 'publishedAt', 'firstSeenAt'))
        if (occurred and published and seen
                and at - 24*H <= occurred <= published <= seen < at):
            ids.add(e['recordId'])
    return sorted(ids)


def partition(at):
    if at >= SPLIT:
        return 'holdout'
    if at + 6*H < SPLIT:
        return 'discovery'
    return 'purged'


def summarize(rows):
    p = [r for r in rows if r['positive']]
    n = [r for r in rows if not r['positive']]
    hits = sum(bool(r['prior']) for r in p)
    alarms = sum(bool(r['prior']) for r in n)
    return dict(attacks=len(p), hits=hits, misses=len(p)-hits,
                inferredControls=len(n), proxyFalseAlarms=alarms,
                sensitivity=round(hits/len(p), 4) if p else None,
                proxyFalseAlarmRate=round(alarms/len(n), 4) if n else None)


def audit_windows(rows, events):
    """Outcome-only diagnostics. Never feed these hindsight fields to known()."""
    valid = [e for e in events if stamp(e['eventAt']) <= stamp(e['publishedAt']) <= stamp(e['firstSeenAt'])]
    attacks = [r for r in rows if r['positive']]
    controls = [r for r in rows if not r['positive']]
    earlier = 0
    leads = []
    onset = []
    for row in attacks:
        at = stamp(row['cutoff'])
        times = {e['recordId']: stamp(e['eventAt']) for e in valid if e['scope'] == row['scope']}
        first = min(t for t in times.values() if at < t <= at + 6*H)
        earlier += first < times[row['target']]
        leads.append(int((first - at).total_seconds()))
        if not any(at - 24*H <= t <= at for t in times.values()):
            onset.append(row)
    overlap = sum(any(c['scope'] == r['scope'] and abs(stamp(c['cutoff']) - stamp(r['cutoff'])) < 6*H
                      for c in controls) for r in attacks)
    return dict(excludedClockConflicts=len(events)-len(valid), earlierIncidentWindows=earlier,
                shortestTimeToFirstSeconds=min(leads, default=None), attackWindowsOverlappingControls=overlap,
                noRecordedPrior24h=dict(windows=len(onset), alarms=sum(bool(r['prior']) for r in onset)))


def run(details=False):
    manifest, snaps = inputs()
    validate(manifest, snaps)
    events = manifest['events']
    rows = []
    for ix, pos, neg in manifest['pairs']:
        event = events[ix]
        pair = []
        for key in (pos, neg):
            cutoff = stamp(snaps[key]['at'])
            prior = known(events, event['scope'], cutoff)
            if key == pos and event['recordId'] in prior:
                raise ValueError('Positive target was used as its own evidence')
            pair.append(dict(target=event['recordId'], scope=event['scope'], sha=key,
                             cutoff=snaps[key]['at'], prior=prior,
                             period=partition(cutoff), positive=key == pos))
        intact = pair[0]['period'] == pair[1]['period'] != 'purged'
        rows.extend(dict(r, intact=intact) for r in pair)
    result = dict(all=summarize(rows), purged=sum(r['period'] == 'purged' for r in rows),
                  distinctCutoffs=len({(r['scope'], r['sha']) for r in rows}))
    for group in ('discovery', 'holdout'):
        subset = [r for r in rows if r['period'] == group]
        result[group] = summarize(subset)
        matched = [r for r in subset if r['intact']]
        result[group+'Matched'] = summarize(matched)
        result[group+'ByScope'] = {
            scope: summarize([r for r in subset if r['scope'] == scope])
            for scope in ('redsea', 'hormuz')}
    result['windowAudit'] = audit_windows(rows, events)
    if details:
        result['rows'] = rows
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--details', action='store_true')
    print(json.dumps(run(parser.parse_args().details), indent=2))
