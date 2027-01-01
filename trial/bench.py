"""Trial only, never merged: the released method on all nine labelled days."""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage4"); (HERE / "usage4").mkdir(exist_ok=True)
import fit_same_event as F, measure_settling as M
from second_readers import Readers
r = Readers(os.environ["OPENAI_API_KEY"].strip())
out = {day["day"]: M.asked(day, r) for day in F.days()}
print("failed", r.why.failed, r.why.last)
(HERE / "answers4.json").write_text(json.dumps(out))
