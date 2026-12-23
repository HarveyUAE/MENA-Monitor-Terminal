#!/usr/bin/env bash
# Retry the non-fast-forward race between independent snapshot publishers.
set -euo pipefail

# Two jobs write data/ai-brief.json, and a conflict there must not discard everything else a job collected.
# AI_BRIEF_CONFLICT=main keeps the published brief (the headline job only corrects its odds, and does so again on
# its next run); =mine keeps this job's newer brief.
settle_brief() {
  test -n "${AI_BRIEF_CONFLICT:-}" || return 1
  test "$(git diff --name-only --diff-filter=U)" = data/ai-brief.json || return 1
  # During a rebase "ours" is main and "theirs" is the commit being replayed.
  if test "$AI_BRIEF_CONFLICT" = main; then git checkout --ours data/ai-brief.json
  else git checkout --theirs data/ai-brief.json; fi
  git add data/ai-brief.json
  if git diff --cached --quiet; then GIT_EDITOR=true git rebase --skip
  else GIT_EDITOR=true git rebase --continue; fi
}

for attempt in 1 2 3 4; do
  if git pull --rebase --autostash origin main && git push origin HEAD:main; then
    exit 0
  fi
  if test -d "$(git rev-parse --git-path rebase-merge)" ||
     test -d "$(git rev-parse --git-path rebase-apply)"; then
    if settle_brief; then
      if git push origin HEAD:main; then exit 0; fi
      continue   # main moved again: rebase once more
    fi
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
