"""Trial only, never merged: the finished self-check on four editions, settled as the site does."""
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage8"); (HERE / "usage8").mkdir(exist_ok=True)
import fetch_feeds as f, self_check as C
key = os.environ["OPENAI_API_KEY"].strip(); out = {}
for n, name in enumerate(json.loads((HERE / "plan.json").read_text())["editions"]):
    feed = json.loads((HERE / name).read_text()); now = f.to_utc(feed["updated"]); matches, kinds = json.loads((HERE / f"settled_{name}").read_text())
    for when, m, k in (("before", {}, {}), ("after", matches, kinds)):
        feed["events"] = f.enrich(feed["items"], now, matches=m, kinds=k); x = C.Examiner(key)
        # the planted cases go by the week, so each reading gets a week of its own
        out[f"{name} {when}"] = done = C.check(feed, x, datetime(2027, 1, 4 + 7 * (2 * n + (when == "after")), tzinfo=timezone.utc), m, k)
        print(name, when, x.failed, json.dumps({k: v for k, v in done.items() if k != "misses"}), flush=True)
(HERE / "check8.json").write_text(json.dumps(out)); print((HERE / "usage8/bench.json").read_text())
