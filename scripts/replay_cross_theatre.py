"""Additional event challenges for the ten-snapshot archive, with separate labels.

These are selected positives during ongoing conflicts. They test sensitivity
to named events, not theatre-wide accuracy or the onset of new campaigns.
Time windows bound independent public reports, not the precise time of impact.
Do not pool these cases with the development incident as independent trials.
"""
import json

if __package__:
    from .early_warning import assess
    from .replay_warnings import replay, utc
else:
    from early_warning import assess
    from replay_warnings import replay, utc


# Snapshot keys, outcome definitions and external evidence are deliberately
# separate from the original evidence passed to assess(). All times UTC.
CASES = [
    ('redsea', '6aa9fd0', '2026-12-26T13:14:00Z',
     'Deadly attack on a school sheltering displaced people in Taiz. Reuters, 08:14 EST. Responsibility attributed by the Yemeni government.',
     'https://new.streetinsider.com/Reuters/Seven%2Bkilled%2Bin%2Bstrike%2Bon%2Bschool%2Bin%2BYemens%2BTaiz%2C%2Bmedical%2Bsources%2Bsay/27514833.html'),
    ('hormuz', '5cf0144', '2026-12-31T22:56:00Z',
     'Tanker master reported an explosion from an unknown projectile off Sohar. UKMTO 283-26 incident time, distinct from warning 001-27.',
     'https://www.defconlevel.com/alert/2027-01-01-tanker-reports-explosion-from-unknown-projectile-north-of-sohar-oman'),
    ('levant', '5cf0144', '2027-01-01T17:10:00Z',
     'Reported daily death toll in Gaza rose to 20, highest since 10 December. Reuters carried by Arab News, 20:10 Saudi. A toll threshold, not first strike.',
     'https://www.arabnews.com/middle-east/israeli-strikes-in-gaza-kill-20-in-highest-daily-toll-under-eisenkot-3018470'),
    ('lebanon', 'fc8e7ad', '2027-01-01T21:46:00Z',
     'IDF announcement of strike on Kfar Tebnit building. Times of Israel 23:46 local. No independent verification of military use.',
     'https://www.timesofisrael.com/liveblog_entry/idf-says-it-bombed-south-lebanon-building-used-by-hezbollah-operatives/'),
    ('iraq', 'fc8e7ad', '2027-01-02T01:11:00Z',
     'Iraq announces four sites targeted, including PMF headquarters. Reuters carried by Arab News, 04:11 Saudi. Correlated with Iran campaign.',
     'https://www.arabnews.com/middle-east/iraq-says-four-sites-including-pmf-headquarters-in-baghdad-targeted-in-attacks-3018539'),
]


def additional():
    snapshots = {o['sha'][:7]: o for o in replay(assess)['observations']}
    rows = []
    for theatre, key, report, description, source in CASES:
        snap = snapshots[key]
        if not 0 < (utc(report) - utc(snap['utc'])).total_seconds() <= 86400:
            raise ValueError(f'Out of 24-hour window: {description}')
        level = snap['levels'][theatre]['24h']
        rows.append(dict(theatre=theatre, sha=snap['sha'], asOf=snap['utc'], reportOrIncidentAt=report,
                         outcome=description, source=source, level=level, warned=level in ('high', 'critical')))
    return rows


if __name__ == '__main__':
    print(json.dumps(additional(), indent=2))
