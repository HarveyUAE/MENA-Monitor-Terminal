"""Trial only, never merged: settle a live edition as the site would, then mark it with the self-check."""
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage6"); (HERE / "usage6").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "300"
import fetch_feeds as f, settle_stories as S, settle_severity as V, self_check as C
from second_readers import Readers
key = os.environ["OPENAI_API_KEY"].strip(); feed = json.loads((HERE / "feed_live.json").read_text()); now = f.to_utc(feed["updated"]); matches, kinds = {}, {}
if (HERE / "settled6.json").exists():
    matches, kinds = json.loads((HERE / "settled6.json").read_text())
else:
    for turn in range(3):
        feed["events"] = f.enrich(feed["items"], now, matches=matches, kinds=kinds); r = Readers(key)
        a = S.doubts(feed["items"], matches, {e["key"] for e in feed["events"]}); b = V.questions(feed, kinds)
        matches.update(S.ask(a, r)); kinds.update(V.ask(b, r)); print(turn, len(a), len(b), r.why.failed, r.why.last, flush=True)
    (HERE / "settled6.json").write_text(json.dumps([matches, kinds]))
out = {}
for name, m, k in (("before", {}, {}), ("after", matches, kinds), ("again", matches, kinds)):
    if name == "before" and not json.loads((HERE / "plan.json").read_text()).get("before"): continue
    feed["events"] = f.enrich(feed["items"], now, matches=m, kinds=k)
    x = C.Examiner(key); out[name] = C.check(feed, x, datetime.now(timezone.utc)); print(name, x.failed, json.dumps({k: v for k, v in out[name].items() if k != "misses"}), flush=True)
    out[name + "Titles"] = {s["id"]: [s["title"], s["label"], [C.shown(r) for r in s["reports"]]] for s in C.leading(feed)}
(HERE / "check6.json").write_text(json.dumps(out)); print((HERE / "usage6/bench.json").read_text())
