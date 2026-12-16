"""Compare event clustering on data/feed.json between a baseline git ref and the working tree.

Usage: python scripts/compare_clustering.py [BASE_REF] [--list]
Default BASE_REF is HEAD~0 of the file as committed in `git show REF:scripts/fetch_feeds.py`. Prints cluster counts,
how many clusters of the new code merge two or more of the baseline's clusters, and the blockade and F-35 checks."""
import copy
import importlib.util
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def run(mod, items):
    items = copy.deepcopy(items)
    for x in items:
        x.pop("eventKey", None)
    clusters = mod.cluster_events(items)
    return [[m["url"] for m in c["members"]] for c in clusters], {x["url"]: x["title"] for x in items}


def main():
    refs = [a for a in sys.argv[1:] if not a.startswith("--")]
    ref = refs[0] if refs else "HEAD"
    src = subprocess.run(["git", "show", f"{ref}:scripts/fetch_feeds.py"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    tmp = Path(tempfile.mkdtemp()) / "fetch_feeds_base.py"
    tmp.write_text(src, encoding="utf-8")
    items = json.loads((ROOT / "data/feed.json").read_text(encoding="utf-8"))["items"]
    base, titles = run(load(tmp, "fetch_feeds_base"), items)
    new, _ = run(load(HERE / "fetch_feeds.py", "fetch_feeds_new"), items)
    owner = {u: i for i, c in enumerate(base) for u in c}
    merged = [c for c in new if len({owner[u] for u in c}) >= 2]
    print(f"baseline {ref}: {len(base)} clusters, {sum(len(c) == 1 for c in base)} singletons")
    print(f"working tree: {len(new)} clusters, {sum(len(c) == 1 for c in new)} singletons")
    print(f"new clusters merging 2+ baseline clusters: {len(merged)}")
    if "--list" in sys.argv:
        for c in merged:
            print("  --")
            for u in c:
                print("   ", titles[u][:110])
    for label, rx in (("blockade", r"blockade"), ("S-400 / F-35", r"S-400|F-35")):
        for name, groups in (("baseline", base), ("new", new)):
            hit = [c for c in groups if any(re.search(rx, titles[u], re.I) for u in c)]
            print(f"{label} {name}: {len(hit)} clusters containing a matching headline, sizes {sorted(len(c) for c in hit)}")


if __name__ == "__main__":
    main()
