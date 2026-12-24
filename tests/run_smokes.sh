#!/usr/bin/env bash
# Run the headless browser smokes against a local static server and report every failure at the end.
# Usage: bash tests/run_smokes.sh [outDir]      (needs Playwright with chromium; see tests/README.md)
# tests/type_audit.mjs is not run here: its desktop Today view is known to fail at baseline (13 type
# combos against a maximum of 12), and it reports INFO only unless AUDIT_STRICT=1.
set -u
cd "$(dirname "$0")/.."
OUT="${1:-/tmp/smoke-out}"
PORT=8765
BASE="http://localhost:$PORT/"
mkdir -p "$OUT"
python3 -m http.server "$PORT" --bind 127.0.0.1 >"$OUT/http.log" 2>&1 &
SERVER=$!
trap 'kill "$SERVER" 2>/dev/null' EXIT
sleep 1
if ! kill -0 "$SERVER" 2>/dev/null; then
  echo "Port $PORT is in use, so the smokes would test another server's files. Free it and run again." >&2
  exit 1
fi
export ROOT="$PWD" SERVE_ROOT="$PWD"
failed=()
# Each CI runner gets a disjoint subset. A local run still executes every file.
files=(tests/*smoke*.mjs)
# On CI the injection check has a job of its own, and it is too long to share a runner.
if [ -n "${SMOKE_SHARDS:-}" ]; then
  kept=()
  for file in "${files[@]}"; do [ "$file" = tests/injection_smoke.mjs ] || kept+=("$file"); done
  files=("${kept[@]}")
fi
for ((i=${SMOKE_SHARD:-0}; i<${#files[@]}; i+=${SMOKE_SHARDS:-1})); do
  file=${files[i]}
  name=$(basename "$file" .mjs)
  echo "::group::$name"
  if timeout 300 node "$file" "$BASE" "$OUT/$name"; then
    echo "PASS $name"
  else
    echo "::warning title=Browser smoke failed::$name"
    failed+=("$name")
  fi
  echo "::endgroup::"
done
if ((${#failed[@]})); then
  echo "Failed smokes: ${failed[*]}"
  exit 1
fi
echo "All browser smokes passed"
