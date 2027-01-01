"""Trial only, never merged: both readers on every headline and report of ten editions, to see how well each agrees with the known labels."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage20"); (HERE / "usage20").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "900"
import settle_sources as S
from second_readers import Readers
out, r = {}, Readers(os.environ["OPENAI_API_KEY"].strip())
for name in json.loads((HERE / "plan.json").read_text())["editions"]:
    q = json.loads((HERE / f"q_{name}.json").read_text()); texts = [x["text"] for x in q]
    one = r.first(texts, [S.TELLS], "sources"); two = r.second(texts, S.RULE, ("yes", "no", "unclear"), "sources")
    out[name] = {x["key"]: [(a or {}).get("tells"), b] for x, a, b in zip(q, one, two)}
    print(name, len(q), sum(a is None for a in one), sum(b is None for b in two), flush=True)
(HERE / "round20.json").write_text(json.dumps(out)); print((HERE / "usage20/bench.json").read_text(), r.why.failed)
