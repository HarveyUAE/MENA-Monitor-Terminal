"""Trial only, never merged: the readers' answers for four fresh editions, in the order the site asks: matches, then source labels and severities."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage32"); (HERE / "usage32").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "400"
import fetch_feeds as f, settle_severity as V, settle_sources as S, settle_stories as M
from second_readers import Readers
out = {}
for day in json.loads((HERE / "plan.json").read_text())["days"]:
    d = json.loads((HERE / f"day_{day}.json").read_text()); at, r = f.to_utc(d["updated"]), Readers(os.environ["OPENAI_API_KEY"].strip())
    matches = {}
    for _ in range(2):
        d["events"] = f.enrich(d["items"], at, matches=matches); matches |= M.ask(M.doubts(d["items"], matches, {e["key"] for e in d["events"]}), r)
    d["events"] = f.enrich(d["items"], at, matches=matches)
    kinds = V.ask(V.questions(d, {})[:65], r); d["events"] = f.enrich(d["items"], at, matches=matches, kinds=kinds)
    tells = S.ask(S.questions(d, {}), r); out[day] = {"matches": matches, "kinds": kinds, "tells": tells}
    print(day, len(matches), len(kinds), len(tells), r.why.failed, r.late, flush=True)
(HERE / "round32.json").write_text(json.dumps(out)); print((HERE / "usage32/bench.json").read_text())
