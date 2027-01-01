"""Trial only, never merged: the severity rows on stories that are labelled."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage5"); (HERE / "usage5").mkdir(exist_ok=True)
import settle_stories as S, settle_severity as V, settled
from second_readers import Readers
r = Readers(os.environ["OPENAI_API_KEY"].strip()); rows = json.loads((HERE / "sev_all.json").read_text()); texts = [S.told(x["reports"]) for x in rows]
one = r.first(texts, [V.KIND], "severity"); two = r.second(texts, V.RULE, settled.LEVELS, "severity")
(HERE / "sev_answers5.json").write_text(json.dumps({x["id"]: [(a or {}).get("kind"), b] for x, a, b in zip(rows, one, two)}))
print("failed", r.why.failed, r.why.last, (HERE / "usage5/bench.json").read_text())
