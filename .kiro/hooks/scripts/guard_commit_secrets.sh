#!/usr/bin/env bash
# PreToolUse guard: block a git commit when the staged changes contain a secret.
input=$(cat)
echo "$input" | grep -q 'git commit' || exit 0
if git diff --cached | grep -qE 'sk-(proj-)?[A-Za-z0-9_-]{20,}|FlyV1 fm2_|^\+.*SITE_PASSWORD=[^ "]{6,}'; then
  echo "Blocked: the staged changes contain what looks like an API key, a Fly token or the site password. Remove it and keep secrets in .env or fly secrets." >&2
  exit 2
fi
exit 0
