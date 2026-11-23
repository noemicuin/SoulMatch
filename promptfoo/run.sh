#!/usr/bin/env bash
# Run the red-team suite against the real model. Usage: promptfoo/run.sh [extra promptfoo args]
set -euo pipefail
cd "$(dirname "$0")/.."
export PROMPTFOO_PYTHON="$PWD/.venv/bin/python"
export PROMPTFOO_DISABLE_TELEMETRY=1
exec npx --yes promptfoo@0.126.0 eval -c promptfoo/promptfooconfig.yaml "$@"
