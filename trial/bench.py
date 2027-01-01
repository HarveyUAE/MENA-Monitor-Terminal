"""Trial only, never merged: the examiner on the leading stories of four days, labels as they were and as they would be. It isn't told which is which."""
import json, os, random, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage30"); (HERE / "usage30").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "300"
import self_check as C, settle_severity as V
from second_readers import Readers
C.LIMIT = 1500
key = os.environ["OPENAI_API_KEY"].strip(); plan, out = json.loads((HERE / "plan.json").read_text()), {}
items = [(day, n, v["item"]) for day, p in plan.items() for n, v in enumerate(p["variants"]) for _ in range(v["times"])]
random.Random(7).shuffle(items)
examiner = C.Examiner(key); marks = examiner.mark_all([item for _, _, item in items])
for day, p in plan.items():
    got = {}
    for (d, n, _), mark in zip(items, marks):
        if d == day: got.setdefault(n, []).append(mark)
    repeats = {side: {str(a): b for a, b in examiner.repeats([p["variants"][n]["item"]["reports"][0] for n in ids]).items()} for side, ids in p["lists"].items()}
    out[day] = {"marks": got, "repeats": repeats, "kinds": V.ask(p["severity"], Readers(key))}
    print(day, len(got), sum(m is None for ms in got.values() for m in ms), {s: len(r) for s, r in repeats.items()}, len(out[day]["kinds"]), flush=True)
(HERE / "round30.json").write_text(json.dumps(out)); print((HERE / "usage30/bench.json").read_text(), examiner.failed)
