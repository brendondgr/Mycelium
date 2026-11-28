#!/usr/bin/env bash
# Runs the approval-gate scenarios and writes logs/junit.xml and data/metrics.*.
# Needs DATABASE_URL pointing at a Postgres the tests may create a database on.
set -euo pipefail
HERE=$(cd "$(dirname "$0")/.." && pwd)
ROOT=$(cd "$HERE/../../../.." && pwd)
cd "$ROOT/web/backend"
uv run --no-sync pytest -c pyproject.toml -q -p no:cacheprovider --create-db \
  --junitxml="$HERE/logs/junit.xml" \
  ../../tools/agent/tests/test_approvals.py \
  ../../tools/agent/tests/test_discord_approvals.py \
  | tail -3 | tee "$HERE/logs/pytest-tail.txt"
cd "$ROOT"
env -u UV_PROJECT_ENVIRONMENT uv run --no-sync python -m unittest \
  mylo.tests.test_chat_cog.ApprovalTests 2>&1 | tail -3 | tee "$HERE/logs/bot-tail.txt"
python3 "$HERE/code/analyse.py"
