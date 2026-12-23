"""Regenerate taxonomy.js (the browser copy) from data/taxonomy.json (the single source of theatre names).

Usage: python3 scripts/sync_taxonomy.py          write taxonomy.js
       python3 scripts/sync_taxonomy.py --check  exit 1 when taxonomy.js is out of date (also run by the tests)
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "taxonomy.json"
TARGET = ROOT / "taxonomy.js"

TEMPLATE = """/* Generated from data/taxonomy.json by scripts/sync_taxonomy.py. Do not edit by hand: change the JSON and re-run it.
 * One name per theatre for every surface: News card, rail, drawer, map, TV, storyline header, Situation and Following.
 * Outputs: window.MenaTaxonomy = {data, theatre, name, short, storyline, storylineName, scopeLabel, areaOf, mapHref, canon}. Also exported for Node tests. */
(function (root) {
  "use strict";
  const data = __DATA__;
  const byId = new Map(data.theatres.map((t) => [t.id, t]));
  const lines = new Map(data.storylines.map((s) => [s.id, s]));
  const canon = (id) => (Object.hasOwn(data.merged || {}, id) ? data.merged[id] : id);
  const theatre = (id) => byId.get(canon(id)) || null; // stored data can still name a merged theatre
  const name = (id, fallback) => (byId.get(id) ? byId.get(id).name : fallback === undefined ? id : fallback);
  const short = (id, fallback) => (byId.get(id) ? byId.get(id).short : fallback === undefined ? id : fallback);
  const storyline = (id) => lines.get(id) || null;
  const storylineName = (id, fallback) => (lines.get(id) ? lines.get(id).name : fallback === undefined ? id : fallback);
  const scopeLabel = (id, fallback) => {
    const scope = data.scopes[id];
    if (!scope) return fallback === undefined ? id : fallback;
    return scope.theatre ? name(scope.theatre) : scope.label;
  };
  const areaOf = (id) => (byId.get(id) ? byId.get(id).area : "");
  const mapHref = (id) => {
    const t = byId.get(id);
    return t ? `#map/24h/${t.map.layer}/${t.map.lat},${t.map.lon},${t.map.zoom}` : "#map";
  };
  const api = { data, theatre, name, short, storyline, storylineName, scopeLabel, areaOf, mapHref, canon, ids: [...byId.keys()] };
  if (typeof module === "object" && module.exports) module.exports = api;
  if (root) root.MenaTaxonomy = api;
})(typeof window !== "undefined" ? window : null);
"""


def render():
    data = json.loads(SOURCE.read_text(encoding="utf-8"))
    return TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def main(argv):
    text = render()
    if "--check" in argv:
        current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
        if current != text:
            print("taxonomy.js is out of date: run python3 scripts/sync_taxonomy.py", file=sys.stderr)
            return 1
        return 0
    TARGET.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
