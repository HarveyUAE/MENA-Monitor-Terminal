"""Compare the two story groupers on labelled pairs using a trusted local World Monitor checkout.

Reference revision 4c15ee7525ee5eb0e5f3fd49b4a1eee1f39cc4d1 with @noble/hashes 1.4.0.
Usage: python scripts/benchmark_digest.py ../worldmonitor
This measures pair decisions only. Both fixtures are development sets.
"""
import ast
from copy import deepcopy
from statistics import median
from time import perf_counter
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

import fetch_feeds as f

FIXTURE = Path(__file__).resolve().parents[1] / "tests/fixtures/digest-pairs.json"


def grouped(a, b):
    now = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)
    rows = [dict(title=t, source=str(i), url=f"https://example.org/{i}", grade="B2", label="regional",
                 t=f.iso(now), theatre=f.classify_theatre(t, ""), tag=f.report_tag(t, "")) for i,t in enumerate((a,b))]
    f.enrich(f.group_stories(rows), now)
    return rows[0]["eventKey"] == rows[1]["eventKey"]


def compare(world):
    source = (world / "tests/story-identity.test.mjs").read_text()
    reference = []
    for label, expected in (("POSITIVE", True), ("NEGATIVE", False)):
        block = source.split("const " + label + "_PAIRS = [", 1)[1].split("];", 1)[0]
        for line in block.splitlines():
            if line.strip().startswith("["):
                a, b = ast.literal_eval(line.strip().rstrip(","))
                reference.append([a, b, expected])
    if len(reference) != 23:
        raise ValueError("Reference suite changed. Verify the pinned revision.")
    code = """
import {clusterTexts} from './shared/story-identity.js';
import fs from 'node:fs';
const pairs = JSON.parse(fs.readFileSync(0,'utf8'));
console.log(JSON.stringify(pairs.map(([a,b])=>clusterTexts([a,b]).length===1)));
"""
    for label, pairs in (("World Monitor",reference), ("MENA",json.loads(FIXTURE.read_text()))):
        result = subprocess.check_output(["node","--input-type=module","-e",code],
                                         cwd=world, input=json.dumps(pairs), text=True)
        for name, decisions in (("World Monitor", json.loads(result)), ("MENA", [grouped(a,b) for a,b,_ in pairs])):
            wrong = [i for i, (_,_,expected) in enumerate(pairs) if decisions[i] != expected]
            print(f"{label} pairs / {name}: {len(pairs)-len(wrong)}/{len(pairs)}, missed indices {wrong}")


def timings(world, snapshot, runs=31):
    """Measure local story grouping only. Exclude network, JSON loading and input copying."""
    rows = json.loads(snapshot.read_text())["items"]
    code = """
import {assignStoryIdentity} from './server/worldmonitor/news/v1/dedup.mjs';
import {normalizeStoryText} from './shared/story-identity.js';
import {createHash} from 'node:crypto';
import fs from 'node:fs';
const rows = JSON.parse(fs.readFileSync(0,'utf8')).map(r=>({...r,publishedAt:Date.parse(r.t),description:r.summary}));
const times=[];
for (let i=0; i<Number(process.argv[1]); i++) {
  const start=performance.now();
  const assignments=await assignStoryIdentity(rows,normalizeStoryText,
    async s=>createHash('sha256').update(s).digest('hex'));
  times.push(performance.now()-start);
  if (assignments.size!==rows.length) throw Error("Missing assignments");
}
console.log(JSON.stringify(times));
"""
    reference = json.loads(subprocess.check_output(["node","--input-type=module","-e",code,str(runs)],
                            cwd=world,input=json.dumps(rows),text=True))
    local = []
    for _ in range(runs):
        batch = deepcopy(rows)
        start = perf_counter()
        groups = f.cluster_events(f.group_stories(batch))
        for g in groups:
            f.independent_sources(g["members"])
        local.append(1000 * (perf_counter() - start))
    print(f"{len(rows)} pre-tagged reports, {runs-6} timed iterations after six warm-ups")
    for name, values in (("World Monitor",reference),("MENA",local)):
        print(f"{name}: first call {values[0]:.1f} ms, warm median {median(values[6:]):.1f} ms")


if __name__ == "__main__":
    checkout = Path(sys.argv[1]).resolve()
    compare(checkout)
    if len(sys.argv) > 2:
        timings(checkout, Path(sys.argv[2]))
