"""Trial only: the live review on today's data, printed and not written. Never merge."""
import json, sys
from copy import deepcopy
from pathlib import Path
import facts, refresh_risk as risk, theatre_levels as levels
from ai_drafts import Models, now_utc
from fetch_feeds import held_news_urls, sports_feature
D = Path("data"); now = now_utc(); holds = held_news_urls()
read = lambda n: json.loads((D / f"{n}.json").read_text())
snap = levels.snapshot_of(read("desk")); store = facts.load(D, now)
ev = levels.gather_evidence(read("feed"), read("wire-archive"), read("situation"), holds, now, read("portwatch"), True)
ev = {k: [r for r in v if not sports_feature(r["title"])] for k, v in ev.items()}
for n in range(int(sys.argv[1])):
    models = Models(); models.background = facts.block(store)
    real = models.complete
    def complete(prompt, **kw):
        out = real(prompt, **kw)
        if kw["task"] in ("analysis", "second"):
            for k, p in levels.read_reply(out[0], list(ev)).items():
                if isinstance(p, dict): print(f"  {kw['task']:8} {out[1]} {k}: {p.get('level')} refs={p.get('refs')} {str(p.get('criterion'))[:260]}")
        return out
    models.complete = complete
    print(f"=== run {n+1}")
    with risk.strongest(models):
        new = risk.regional(deepcopy(snap), ev, models, now, store)
    for group in ("theatres", "states"):
        for k, r in new[group].items():
            print(f"{k:8} {(snap[group].get(k) or {}).get('level')} > {r['level']} own={r.get('own')} {r['reasons']} drivers={r.get('drivers')} | {r['line']}")
