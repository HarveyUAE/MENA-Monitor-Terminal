"""Trial only, never merged: run the settling method on labelled days, as the site would, and save its answers."""
import json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
os.environ["AI_USAGE_DIR"] = str(HERE / "usage"); (HERE / "usage").mkdir(exist_ok=True)
import ai_usage, fetch_feeds as f, fit_same_event as F, settle_stories as S
from second_readers import Readers
plan = json.loads((HERE / "plan.json").read_text()); out = {}
spent = lambda: ai_usage.spent(HERE / "usage", datetime.now(timezone.utc).strftime("%Y-%m-%d"))
for day in F.days():
    if day["day"] not in plan["days"]:
        continue
    answers, t = {}, time.time()
    for turn in range(plan["turns"]):
        rows = F.reports(day)
        f.enrich(rows, max(f.to_utc(r["t"]) for r in rows), matches=answers)
        todo = S.doubts(rows, answers)
        if not todo or spent() > plan["usd"]:
            break
        readers = Readers(os.environ["OPENAI_API_KEY"].strip())
        new = S.ask(todo, readers)
        answers.update(new)
        print(day["day"], "turn", turn, "asked", len(todo), "answered", len(new), "failed", readers.why.failed, readers.why.last, f"${spent():.4f} {time.time() - t:.0f}s", flush=True)
    out[day["day"]] = answers
(HERE / plan["answers"]).write_text(json.dumps(out))
