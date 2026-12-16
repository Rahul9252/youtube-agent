#!/usr/bin/env bash
# Commits topics.csv and state/ (jobs, stories) back to the repo, retrying if the bot
# and a video run push at the same time.
set -e
git config user.name "youtube-agent"
git config user.email "youtube-agent@users.noreply.github.com"
git add -A topics.csv state
if git diff --cached --quiet; then
  exit 0
fi
git commit -q -m "${1:-Update state}"
for i in 1 2 3 4 5; do
  if git pull -q --rebase -X theirs origin main && git push -q origin HEAD:main; then
    exit 0
  fi
  sleep $((i * 3))
done
echo "Could not save state after 5 tries" >&2
exit 1
