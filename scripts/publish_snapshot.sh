#!/usr/bin/env bash
# Retry the non-fast-forward race between independent snapshot publishers.
set -euo pipefail

# Two jobs write data/ai-brief.json, and a conflict there must not discard everything else a job collected.
# AI_BRIEF_CONFLICT=main keeps the published brief (the headline job only corrects its odds, and does so again on
# its next run); =mine keeps this job's newer brief.
# data/scenario-shadow.json and the call counts in data/ai-usage/ have two writers too, and main's copy is always kept.
settle_brief() {
  local conflicts file
  conflicts="$(git diff --name-only --diff-filter=U)"
  test -n "$conflicts" || return 1
  for file in $conflicts; do
    case "$file" in
      data/ai-brief.json) test -n "${AI_BRIEF_CONFLICT:-}" || return 1 ;;
      data/scenario-shadow.json|data/ai-usage/*.json) ;;
      *) return 1 ;;
    esac
  done
  # During a rebase "ours" is main and "theirs" is the commit being replayed.
  for file in $conflicts; do
    if test "$file" = data/ai-brief.json && test "$AI_BRIEF_CONFLICT" != main; then git checkout --theirs "$file"
    else git checkout --ours "$file"; fi
    git add "$file"
  done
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
