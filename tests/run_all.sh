#!/usr/bin/env bash
# Run every tests/nights/*.json against a server.  Usage: bash tests/run_all.sh <base_url>
# Start the server with COMPILE_FIXTURES=tests/fixtures/test_rules.json for the test nights.
set -u
URL="${1:-http://localhost:8000}"
DIR="$(cd "$(dirname "$0")" && pwd)"
PY="${PYTHON:-python}"
pass=0; fail=0; failed=()
for night in "$DIR"/nights/*.json; do
  if "$PY" "$DIR/run_night.py" "$URL" "$night" --quiet; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1)); failed+=("$(basename "$night")")
  fi
done
echo "nights: $pass passed, $fail failed"
for f in "${failed[@]+"${failed[@]}"}"; do echo "  FAILED: $f"; done
[ "$fail" -eq 0 ]
