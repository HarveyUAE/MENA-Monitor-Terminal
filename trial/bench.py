"""Trial only, never merged: the final questions about source labels, asked as the site will ask them."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage31"); (HERE / "usage31").mkdir(exist_ok=True); os.environ["AI_BUDGET_SECONDS"] = "600"
import settle_sources as S
from second_readers import Readers
r = Readers(os.environ["OPENAI_API_KEY"].strip()); out = {d: S.ask(q, r) for d, q in json.loads((HERE / "plan.json").read_text()).items()}
(HERE / "round31.json").write_text(json.dumps(out)); print({d: len(a) for d, a in out.items()}, (HERE / "usage31/bench.json").read_text(), r.why.failed)
