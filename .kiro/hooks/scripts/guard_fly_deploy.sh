#!/usr/bin/env bash
# PreToolUse guard: SoulMatch must run on exactly one Fly machine (in-memory chat and timers).
input=$(cat)
echo "$input" | grep -q 'fly deploy' || exit 0
if ! echo "$input" | grep -q -- '--ha=false'; then
  echo "Blocked: deploy with 'fly deploy --ha=false'. The app keeps chat connections and reply timers in memory, so it must run on one machine." >&2
  exit 2
fi
exit 0
