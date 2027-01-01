"""Trial only, never merged: what kind of event does each story report, by the severity table?"""
import json, os, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage")
import settle_stories as S, settle_severity as V
from second_readers import Readers
plan = json.loads((HERE / "plan.json").read_text()); rows = json.loads((HERE / plan["stories"]).read_text())
r = Readers(os.environ["OPENAI_API_KEY"].strip()); texts = [S.told(x["reports"]) for x in rows]; out = {}
for name, run in {"first": lambda: r.first(texts, [V.KIND], "severity"), "turned": lambda: r.first(texts, [V.TURNED], "severity"),
                  "second": lambda: r.second(texts, V.RULE, V.LEVEL, "severity")}.items():
    out[name] = dict(zip((x["id"] for x in rows), run())); print(name, sum(v is not None for v in out[name].values()), r.why.failed, r.why.last)
(HERE / plan["answers"]).write_text(json.dumps(out)); print((HERE / "usage/bench.json").read_text()[-700:])
