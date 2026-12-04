#!/usr/bin/env bash
# Stop hook: if Python code changed, run the offline test suite before Kiro ends its turn.
# Exit 1 keeps Kiro working, with the failures as the reason.
git diff --quiet HEAD -- app tests scripts 2>/dev/null && \
  [ -z "$(git ls-files --others --exclude-standard app tests scripts | grep '\.py$')" ] && exit 0
out=$(.venv/bin/python -m pytest -q -p no:cacheprovider 2>&1)
status=$?
if [ $status -ne 0 ]; then
  echo "Tests are failing. Fix them before finishing:" >&2
  echo "$out" | tail -25 >&2
  exit 1
fi
exit 0
