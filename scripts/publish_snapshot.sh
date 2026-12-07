#!/usr/bin/env bash
# Retry the non-fast-forward race between independent snapshot publishers.
set -euo pipefail

for attempt in 1 2 3 4; do
  if git pull --rebase --autostash origin main && git push origin HEAD:main; then
    exit 0
  fi
  if test -d "$(git rev-parse --git-path rebase-merge)" ||
     test -d "$(git rev-parse --git-path rebase-apply)"; then
    git rebase --abort || true
    echo "Snapshot conflicts with changes already on main." >&2
    exit 1
  fi
  if (( attempt < 4 )); then
    sleep "$((attempt*2 + RANDOM % 4))"
  fi
done

echo "Snapshot could not be published after four attempts." >&2
exit 1
