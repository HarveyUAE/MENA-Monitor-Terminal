"""Compare replacement decisions and accepted peak clocks with a trusted World Monitor checkout.

Run python scripts/benchmark_guard.py ../worldmonitor with tsx 4.23.15 installed there.
Tested against 4c15ee7525ee5eb0e5f3fd49b4a1eee1f39cc4d1. Tests the policy layer only.
"""
from datetime import datetime, timezone
from itertools import product
import json
import subprocess
import sys

import fetch_feeds as f


def compare(path):
    now = datetime(2026, 12, 12, tzinfo=timezone.utc)
    clock = int(now.timestamp())
    cases = list(product([-1, 0, 1, 21599, 21600, 21601], [0, 21600, 21601],
                         [3, 4, 5], [1, 63, 64, 79, 80, 81, 100, 120], ["a", "b"], [80, 75]))
    source = """
import {shouldReplaceAccepted, nextPeak} from './server/worldmonitor/news/v1/_lastgood.ts';
import fs from 'node:fs';
const [clock,cases]=JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify(cases.map(([age,pAge,b,n,cat,measured])=>{
  const previous={acceptedAt:(clock-age)*1000,categoryCount:4,itemCount:80,
    peakItemCount:100,peakAt:(clock-pAge)*1000,catalogFingerprint:'a'};
  const candidate={categoryCount:b,itemCount:n};
  if(!shouldReplaceAccepted(previous,candidate,clock*1000,measured,cat).replace) return [false];
  const peak=nextPeak(previous,n,clock*1000,clock*1000,measured,cat);
  return [true,peak.peakItemCount,peak.peakAt/1000];
})));
"""
    expected = json.loads(subprocess.check_output(
        ["node", "--import", "tsx", "--input-type=module", "-e", source], cwd=path,
        input=json.dumps([clock, cases]), text=True))
    if len(expected) != len(cases):
        raise ValueError("Incomplete reference output")
    for case, result in zip(cases, expected):
        age, peak_age, breadth, depth, catalog, measured = case
        meta = dict(acceptedAt=f.iso(datetime.fromtimestamp(clock-age, timezone.utc)), count=80,
                    peakAt=f.iso(datetime.fromtimestamp(clock-peak_age, timezone.utc)), peak=100, catalog="a")
        keep, updated = f.digest_decision(meta, (4, measured), (breadth, depth), now, catalog)
        actual = [keep, updated["peak"], int(f.to_utc(updated["peakAt"]).timestamp())] if keep else [False]
        if actual != result:
            raise ValueError((case, actual, result))
    print(f"Matched {len(cases)} replacement decisions including peak retention on acceptance.")


if __name__ == "__main__":
    compare(sys.argv[1])
