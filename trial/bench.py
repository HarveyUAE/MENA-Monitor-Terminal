"""Trial only, never merged: three past editions before and after settling, and the filter trial's flags under the owner's scope."""
import json, os, sys
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage7"); (HERE / "usage7").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "500"
import fetch_feeds as f, settle_stories as S, settle_severity as V, self_check as C, filter_review as F
from second_readers import Readers
key = os.environ["OPENAI_API_KEY"].strip(); plan = json.loads((HERE / "plan.json").read_text()); out = {}
for name in plan.get("editions", []):
    feed = json.loads((HERE / name).read_text()); now = f.to_utc(feed["updated"]); store = HERE / f"settled_{name}"; matches, kinds = {}, {}
    if store.exists(): matches, kinds = json.loads(store.read_text())
    else:
        for turn in range(3):
            feed["events"] = f.enrich(feed["items"], now, matches=matches, kinds=kinds); r = Readers(key)
            a = S.doubts(feed["items"], matches, {e["key"] for e in feed["events"]}); b = V.questions(feed, kinds)
            matches.update(S.ask(a, r)); kinds.update(V.ask(b, r)); print(name, turn, len(a), len(b), r.why.failed, r.why.last, flush=True)
        store.write_text(json.dumps([matches, kinds]))
    for when, m, k in (("before", {}, {}), ("after", matches, kinds)):
        feed["events"] = f.enrich(feed["items"], now, matches=m, kinds=k); x = C.Examiner(key)
        out[f"{name} {when}"] = done = C.check(feed, x, datetime.now(timezone.utc)); print(name, when, x.failed, json.dumps({k: v for k, v in done.items() if k != "misses"}), flush=True)
        out[f"{name} {when} titles"] = {s["id"]: [s["title"], s["label"], [C.shown(r) for r in s["reports"]]] for s in C.leading(feed)}
if plan.get("filter"):
    d = json.loads((HERE / "fs.json").read_text()); rows = d["flags"] + d["samples"]; cases = json.loads((HERE.parent / "tests/fixtures/news-relevance.json").read_text())
    everything = rows + cases; texts = [F.text_of(r) for r in everything]; r = Readers(key)
    one = r.first(texts, F.BELONGS, "filter"); two = r.second(texts, F.RULE, F.ANSWERS, "filter"); x = C.Examiner(key); three = []
    for i in range(0, len(texts), 30):
        said = x.ask(F.RULE, "\n\n".join(f"ITEM {n}\n{t}" for n, t in enumerate(texts[i:i + 30], 1))).get("answers") or {}; three += [said.get(str(n)) for n in range(1, len(texts[i:i + 30]) + 1)]
    out["filter"] = [[row["title"], row["source"], row.get("rule") or row["expect"], "case" if "expect" in row else "sample" if n >= len(d["flags"]) else "flag", bool(row.get("wire")), a and a["belongs"], b, c]
                     for n, (row, a, b, c) in enumerate(zip(everything, one, two, three))]
    print("filter", len(out["filter"]), r.why.failed, x.failed, flush=True)
(HERE / "check7.json").write_text(json.dumps(out)); print((HERE / "usage7/bench.json").read_text())
