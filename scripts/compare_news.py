"""Run the public World Monitor builder and MENA collector on identical local XML files.

python scripts/compare_news.py replay ../worldmonitor /tmp/feeds
Use a trusted checkout at 4c15ee7525ee5eb0e5f3fd49b4a1eee1f39cc4d1 with tsx 4.23.15,
@noble/hashes 1.4.0 and @upstash/ratelimit 2.2.4. Provide uncompressed publisher
documents named <feed_key>.xml (the first 12 hex chars of SHA-1 of the feed URL).
Only matching Middle East feeds run. Network fetch is replaced in both processes.
Redis, history, AI and the hosted services are excluded. Use fresh captures.

python scripts/compare_news.py live
Read WORLDMONITOR_API_KEY from the environment. One call per service, no redirects.
Only aggregate measurements leave memory. Exact article overlap is not event recall.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
from time import perf_counter
from unittest.mock import patch
import urllib.request

import fetch_feeds as f

REFERENCE = "https://www.worldmonitor.app/api/news/v1/list-feed-digest?variant=full&lang=en"
MENA = "https://harveyuae.github.io/MENA-Monitor-Terminal/data/feed.json"
BUILD = """
import {__testing__ as api} from './server/worldmonitor/news/v1/list-feed-digest.ts';
import {VARIANT_FEEDS,INTEL_SOURCES} from './server/worldmonitor/news/v1/_feeds.ts';
import fs from 'node:fs';
const files=JSON.parse(fs.readFileSync(0,'utf8'));
const feeds=VARIANT_FEEDS.full.middleeast.filter(x=>files[x.url]);
VARIANT_FEEDS.full={middleeast:feeds};
INTEL_SOURCES.length=0;
const captures=new Map(feeds.map(x=>[x.url,fs.readFileSync(files[x.url])]));
const used=new Set();
globalThis.fetch=async input=>{
 const url=String(input.url||input);
 if(!captures.has(url)) return new Response('',{status:503});
 used.add(url);
 return new Response(captures.get(url),{headers:{'content-type':'application/xml'}});
};
const result=await api.buildDigest('full','en');
console.log(JSON.stringify({urls:[...used],result}));
"""


def compare(reference, mena):
    selected = reference["categories"]["middleeast"]["items"]
    if not selected or not mena["items"]:
        raise ValueError("Empty comparison")
    links = {f.canonical_url(row["url"]) for row in mena["items"]} - {""}
    found = 0
    for row in selected:
        entry = f.publisher_entry(row["source"], {"link": row.get("link", "")})
        found += f.canonical_url(entry["link"]) in links
    return dict(referenceSelected=len(selected), menaReports=len(mena["items"]), matchedLinks=found,
                referenceState=reference["coverage"]["state"], menaState=mena["coverage"]["state"],
                referenceGenerated=reference["generatedAt"], menaChecked=mena["checkedAt"],
                menaSuccessful=mena.get("lastSuccessfulCheck"))


def replay(world, directory, published=None):
    paths = {x[1]: directory.resolve() / (f.feed_key(x) + ".xml") for x in f.FEEDS}
    available = {url: str(path) for url, path in paths.items() if path.is_file()}
    if not available:
        raise ValueError("No matching captures")
    result = subprocess.check_output(["node", "--import", "tsx", "--input-type=module", "-e", BUILD],
        input=json.dumps(available), cwd=world, text=True, timeout=60, env={"PATH": os.environ["PATH"]})
    run = json.loads(result.strip().splitlines()[-1])
    urls = set(run["urls"])
    feeds = [x for x in f.FEEDS if x[1] in urls]
    coverage = run["result"]["coverage"]
    if not urls or len(urls) != coverage["feedTotal"] or coverage["feedCompleted"] != len(urls):
        raise ValueError("Reference did not complete the matched feeds")

    def read(feed, cache=None):
        return feed, f.parse(paths[feed[1]].read_bytes()), ""

    now = f.to_utc(run["result"]["generatedAt"])
    with patch.object(f, "FEEDS", feeds), patch.object(f, "get", read):
        new, reached, attempted = f.collect(now, {})
        if reached != attempted or reached != len(urls):
            raise ValueError("MENA did not complete the matched feeds")
        items = f.tidy(f.collapse_report_sections(f.merge(new, [], now)))
        events = f.enrich(items, now)
    extra = {"publishedMatchedLinks": compare(run["result"], published)["matchedLinks"]} if published else {}
    return dict(feeds=reached, events=len(events), **extra, **compare(run["result"], {
        "items": items, "coverage": {"state": "replay"}, "checkedAt": f.iso(now)}))


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def read_live(url):
    headers = {"User-Agent": "MENA-Monitor-Digest-Comparison/1.0 (+https://github.com/HarveyUAE/MENA-Monitor-Terminal)"}
    if url == REFERENCE:
        headers["X-WorldMonitor-Key"] = os.environ["WORLDMONITOR_API_KEY"]
    started = perf_counter()
    with urllib.request.build_opener(NoRedirect()).open(urllib.request.Request(url, headers=headers), timeout=30) as response:
        body = response.read(8_000_001)
    if len(body) > 8_000_000:
        raise ValueError("Oversize response")
    return json.loads(body), round((perf_counter()-started)*1000)


def live():
    if not os.getenv("WORLDMONITOR_API_KEY"):
        raise SystemExit("Live comparison unavailable. Set WORLDMONITOR_API_KEY in the execution environment.")
    with ThreadPoolExecutor(2) as pool:
        (ref, r_ms), (mena, m_ms) = pool.map(read_live, (REFERENCE, MENA))
    return dict(observed=datetime.now(timezone.utc).isoformat(), referenceMs=r_ms, menaMs=m_ms, **compare(ref, mena))


if __name__ == "__main__":
    if sys.argv[1:] == ["live"]:
        print(json.dumps(live()))
    elif len(sys.argv) == 4 and sys.argv[1] == "replay":
        print(json.dumps(replay(Path(sys.argv[2]), Path(sys.argv[3]))))
    else:
        raise SystemExit(__doc__)
