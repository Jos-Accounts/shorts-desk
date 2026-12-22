#!/bin/bash
# save.sh "message" path...   commit these paths and push, also when something else was pushed meanwhile
msg="$1"; shift
for p in "$@"; do [ -e "$p" ] && git add "$p"; done
git diff --cached --quiet && { echo "nothing new to save"; exit 0; }
git config user.name "quran-shorts poster"
git config user.email "41898282+github-actions[bot]@users.noreply.github.com"
git commit -q -m "$msg"
for i in 1 2 3 4 5; do
  git pull --rebase --autostash -q && git push -q && exit 0
  sleep $((i * 5))
done
echo "::error::The new videos could not be saved on GitHub. Try again."
exit 1
