"""Trial only, never merged: the finished self-check on two editions, and the filter review on the trial so far."""
import json, os, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage9"); (HERE / "usage9").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "500"
import fetch_feeds as f, self_check as C, filter_review as R
from second_readers import Readers
key = os.environ["OPENAI_API_KEY"].strip(); out = {}
state = json.loads((HERE / "fs.json").read_text()); cases = json.loads((HERE.parent / "tests/fixtures/news-relevance.json").read_text())
r, x = Readers(key), C.Examiner(key); real = R.examine
def examine(rows, examiner):
    found = real(rows, examiner); out["marks"] = [[row["title"], row["source"], row.get("expect") or row["rule"], bool(row.get("wire")), said] for row, said in zip(rows, found)]; return found
R.examine = examine
now = datetime(2027, 1, 1, 18, tzinfo=timezone.utc); out["review"] = R.review(state, cases, r, x, now); print("review", r.why.failed, x.failed, json.dumps(out["review"]), flush=True)
for n, name in enumerate(json.loads((HERE / "plan.json").read_text())["editions"]):
    feed = json.loads((HERE / name).read_text()); at = f.to_utc(feed["updated"]); matches, kinds = json.loads((HERE / f"settled_{name}").read_text())
    for when, m, k in (("before", {}, {}), ("after", matches, kinds)):
        feed["events"] = f.enrich(feed["items"], at, matches=m, kinds=k); x = C.Examiner(key)
        out[f"{name} {when}"] = done = C.check(feed, x, datetime(2027, 2, 1, tzinfo=timezone.utc) + timedelta(days=7 * (2 * n + (when == "after"))), m, k)
        print(name, when, x.failed, json.dumps({k: v for k, v in done.items() if k != "misses"}), flush=True)
(HERE / "check9.json").write_text(json.dumps(out)); print((HERE / "usage9/bench.json").read_text())
