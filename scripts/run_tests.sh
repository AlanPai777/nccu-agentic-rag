#!/usr/bin/env bash
# Run the offline tests with the settings that keep them offline and keep the real key out of the test process.
#
#   scripts/run_tests.sh fast                    rag/tests, the recent tests and the baseline systems     (about 1.5 minutes)
#   scripts/run_tests.sh all                     fast plus the evaluation live cache and systems tests     (about 5 minutes)
#   scripts/run_tests.sh rag.tests.test_settings run only the named unittest modules                       (seconds)
#
# Every run uses a made up OLLAMA_API_KEY (load_dotenv does not override a variable that is already set, so the key in .env never enters the
# process), LIVE_BROWSER=off, a proxy that points at a closed port so that nothing can reach a real site, and a cache folder in a temporary place.
# None of the tests calls a model or sends a request to nccu.edu.tw.
set -u
cd "$(dirname "$0")/.."

export PYTHONDONTWRITEBYTECODE=1 LIVE_BROWSER=off LANGFUSE_TRACING_ENABLED=false \
       OLLAMA_API_KEY=dummy-key OPENROUTER_API_KEY= ANSWER_CACHE=off ANSWER_CACHE_SEMANTIC=off \
       HTTP_PROXY=http://127.0.0.1:9 HTTPS_PROXY=http://127.0.0.1:9 NO_PROXY=
LIVE_CACHE_DIR="$(mktemp -d)"; export LIVE_CACHE_DIR
trap 'rm -rf "$LIVE_CACHE_DIR"' EXIT

mode="${1:-fast}"
failed=0
declare -a summary

run_group() {   # name, then the unittest arguments
  local name="$1"; shift
  local start=$SECONDS out rc
  out="$(python -W ignore -m unittest "$@" 2>&1)"; rc=$?
  local line; line="$(printf '%s\n' "$out" | grep -E '^(Ran |OK|FAILED)' | tr '\n' ' ')"
  summary+=("$(printf '%-34s %-34s %4ss' "$name" "${line:-no result line}" "$((SECONDS - start))")")
  if [ $rc -ne 0 ]; then failed=1; printf '%s\n' "$out" | grep -E -A12 '^(ERROR|FAIL):' | head -40; fi
}

case "$mode" in
  fast|all)
    run_group "rag/tests"            discover -s rag/tests -t .
    run_group "recent"               discover -s rag/capabilities/recent/tests -t .
    run_group "baseline systems"     discover -s evaluation/tests -p 'test_baselines_*.py'
    if [ "$mode" = all ]; then
      run_group "evaluation live cache" discover -s evaluation/tests -p 'test_live_cache_dir.py'
      run_group "evaluation systems"    discover -s evaluation/tests -p 'test_systems_in_batch.py'
    fi ;;
  *) run_group "modules: $*" "$@" ;;
esac

echo; echo "== summary ($mode)"; printf '%s\n' "${summary[@]}"
[ $failed -eq 0 ] && echo "RESULT: all passed" || echo "RESULT: FAILED"
exit $failed
