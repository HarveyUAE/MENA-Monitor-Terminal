"""Collect paired, ephemeral publisher samples. Publish aggregate metrics only."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import compare_news as c
import fetch_feeds as f
from evidence_quality import coverage

PANEL = frozenset(("The Guardian", "Haaretz", "Naharnet", "Egypt Independent", "Jordan News",
                   "Syria Direct", "The Syrian Observer", "Palestine News Network", "IRNA", "Mehr News",
                   "Yemen Online", "Sana'a Center", "+972 Magazine", "The Public Source"))


def capture(directory, feed):
    try:
        body = f.fetch_bytes(feed[1], headers={"User-Agent": f.UA}, timeout=15)
        if f.parse(body):
            (directory / (f.feed_key(feed) + ".xml")).write_bytes(body)
            return True
    except (OSError, ValueError, f.FetchError, f.ET.ParseError):
        pass
    return False


def sample(world):
    # Egypt Independent also has a business feed. Keep the comparison panel
    # fixed to its original general feed so the time series stays comparable.
    feeds = [row for row in f.FEEDS if row[0] in PANEL and
             (row[0] != "Egypt Independent" or row[1] == "https://www.egyptindependent.com/feed/")]
    if len(feeds) != len(PANEL) or {x[0] for x in feeds} != PANEL:
        raise ValueError("Verify changed panel membership")
    with TemporaryDirectory() as tmp, ThreadPoolExecutor(6) as pool:
        directory = Path(tmp)
        results = list(pool.map(lambda feed: capture(directory, feed), feeds))
        missing = [x[0] for x, ok in zip(feeds, results) if not ok]
        print(json.dumps(dict(panelSize=len(feeds), unavailable=missing)))
        if sum(results) < 10:
            raise ValueError("Too few usable sample feeds")
        public, ms = c.read_live(c.MENA)
        replay = c.replay(world, directory, public)
        if replay["feeds"] != sum(results):
            raise ValueError("Not all captured feeds were compared")
        return dict(replay=replay, publishedTopTen=coverage(public), publishedReadMs=ms,
                    publishedState=public["coverage"]["state"], publishedChecked=public["checkedAt"])


if __name__ == "__main__":
    print(json.dumps(sample(Path(sys.argv[1]))))
