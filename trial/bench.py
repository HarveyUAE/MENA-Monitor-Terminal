"""Trial only, never merged: the stricter self-check on the four settled editions."""
import json, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage10"); (HERE / "usage10").mkdir(exist_ok=True)
import fetch_feeds as f, self_check as C
key = os.environ["OPENAI_API_KEY"].strip(); out = {}
for n, name in enumerate(json.loads((HERE / "plan.json").read_text())["editions"]):
    feed = json.loads((HERE / name).read_text()); at = f.to_utc(feed["updated"]); m, k = json.loads((HERE / f"settled_{name}").read_text())
    feed["events"] = f.enrich(feed["items"], at, matches=m, kinds=k); x = C.Examiner(key)
    out[name] = done = C.check(feed, x, datetime(2027, 3, 1, tzinfo=timezone.utc) + timedelta(days=7 * n), m, k)
    print(name, x.failed, json.dumps({k: v for k, v in done.items() if k != "misses"}), flush=True)
(HERE / "check10.json").write_text(json.dumps(out)); print((HERE / "usage10/bench.json").read_text())
