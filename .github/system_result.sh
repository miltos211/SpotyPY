#!/usr/bin/env bash
# Waits for the tests on another system and decides what their result means.
# Usage: system_result.sh macos-latest
#   passed                     -> fine
#   failed                     -> fails
#   GitHub had no free machine -> warning only, no test ran
#   anything unclear           -> fails
# Needs GH_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA and GITHUB_REF_NAME.
set -u
system=$1
tries=${TRIES:-90}   # 90 * 20 seconds = 30 minutes. GitHub itself gives up after about 15
pause=${PAUSE:-20}

no_machine() {
  echo "::warning title=Not tested on $system::GitHub had no free machine. Run the tests on your own before releasing."
  exit 0
}

state=""
for ((i = 0; i < tries; i++)); do
  ((i > 0)) && sleep "$pause"
  run=$(gh run list --repo "$GITHUB_REPOSITORY" --workflow tests-systems.yml --event push --commit "$GITHUB_SHA" \
        --json databaseId,headBranch --jq "[.[] | select(.headBranch == \"$GITHUB_REF_NAME\")][0].databaseId // empty") || continue
  [[ -n "$run" ]] || continue
  # The runner is 0 until a machine takes the job
  state=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run/jobs" \
          --jq ".jobs[] | select(.name == \"test ($system)\") | \"\(.status) \(.runner_id // 0) \(.conclusion)\"") || { state=""; continue; }
  echo "$system: ${state:-not there yet}"
  case "$state" in
    "completed "*" success") echo "The tests passed"; exit 0 ;;
    "completed 0 "*) no_machine ;;
    "completed "*) echo "::error title=$system::The tests failed, see the run $run"; exit 1 ;;
  esac
done

[[ "$state" == "queued 0 "* ]] && no_machine
echo "::error title=$system::No result (last state: ${state:-none})"
exit 1
