"""Retrospective, selected cases only. Replay the Iran evidence screen offline.

The projection retains rows with an Iran cue at age <=12h in the original
version, not the complete wire. For broader extraction changes, use --feeds
with the original data/feed.json blobs named <commit sha>.json.
"""
import argparse
import base64
import gzip
import hashlib
import json
from pathlib import Path

if __package__:
    from .early_warning import assess, stamp
else:
    from early_warning import assess, stamp


DIGEST = '71211f0152129e08ed78ed8bc2f808f623f26ae4adbd06ae93634bd4e349f04a'


def replay(feeds=None):
    path = Path(__file__).with_name('fixtures') / 'iran_preparations.json.gz.b64'
    raw = gzip.decompress(base64.b64decode(path.read_bytes()))
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError('Unexpected Iran preparation archive')
    data = json.loads(raw)
    result = []
    for snap in data['snaps']:
        at = stamp(snap['at'])
        if stamp(snap['checked']) > at or (result and stamp(result[-1]['at']) >= at):
            raise ValueError('Invalid snapshot clock')
        rows = [data['rows'][i] for i in snap['items']]
        if feeds:
            blob = (Path(feeds) / (snap['sha'] + '.json')).read_bytes()
            prefix = b'blob ' + str(len(blob)).encode() + b'\0'
            if hashlib.sha1(prefix + blob).hexdigest() != snap['blob']:
                raise ValueError('Unexpected feed for ' + snap['sha'])
            rows = json.loads(blob)['items']
        v = assess(rows, snap['at'])['iran']
        result.append(dict(sha=snap['sha'], at=snap['at'], partial=snap['partial'],
                           sixHour=v['horizons']['6h']['level'], state=v['preparations']['state'],
                           sensitiveTo=v['preparations']['sensitiveTo'],
                           sources=[r['source'] for r in v['preparations']['evidence']]))
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--feeds')
    print(json.dumps(replay(parser.parse_args().feeds), indent=2))
