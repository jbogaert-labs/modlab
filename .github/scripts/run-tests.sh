#!/usr/bin/env bash
# Runs all tests (tests/smoke_test.py and tests/test_*.py), each as its own script, JOBS at a time (default 4).
# Exit code 1 if any fails; the output of failed tests is shown.
#   .github/scripts/run-tests.sh                 all tests
#   .github/scripts/run-tests.sh tests/test_x.py only these
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
PY="${PYTHON:-python3}"
# the tests talk to the app without signing in; tests/test_auth.py switches the login on itself
export MODLAB_AUTH="${MODLAB_AUTH:-off}"
# proxy mode without a proxy secret is refused unless explicitly allowed; tests/test_auth.py checks that refusal itself
export MODLAB_AUTH_INSECURE="${MODLAB_AUTH_INSECURE:-1}"
# some tests start a second app on the data folder of the first; tests/test_failure_recovery.py checks the lock itself
export MODLAB_INSTANCE_LOCK="${MODLAB_INSTANCE_LOCK:-off}"
JOBS="${JOBS:-4}"
LOGS="$(mktemp -d)"
if [ "$#" -gt 0 ]; then files=("$@"); else files=(tests/smoke_test.py tests/test_*.py); fi
printf '%s\n' "${files[@]}" | xargs -P "$JOBS" -I{} sh -c \
  'timeout 1200 "$0" "$1" > "$2/$(basename "$1").log" 2>&1; echo "$? $1"' "$PY" {} "$LOGS" | sort > "$LOGS/result.txt"
failed=$(awk '$1 != 0 {print $2}' "$LOGS/result.txt")
echo "$(wc -l < "$LOGS/result.txt") test files, $(printf '%s' "$failed" | grep -c . || true) failed"
for f in $failed; do
  echo "::group::FAILED $f"; tail -40 "$LOGS/$(basename "$f").log"; echo "::endgroup::"
  echo "::error file=$f::$f failed"
done
[ -z "$failed" ]
