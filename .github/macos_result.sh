#!/usr/bin/env bash
# Waits for the macOS tests of this commit and decides what their result means:
#   passed                     -> fine
#   failed                     -> fails
#   GitHub had no free Mac     -> warning only, no test ran
#   anything unclear           -> fails
# Needs GH_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA and GITHUB_REF_NAME.
set -u
tries=${TRIES:-90}   # 90 * 20 seconds = 30 minutes. GitHub itself gives up after about 15
pause=${PAUSE:-20}

no_mac() {
  echo "::warning title=Not tested on macOS::GitHub had no free Mac. Run the tests on a Mac before releasing."
  exit 0
}

state=""
for ((i = 0; i < tries; i++)); do
  ((i > 0)) && sleep "$pause"
  run=$(gh run list --repo "$GITHUB_REPOSITORY" --workflow tests-macos.yml --event push --commit "$GITHUB_SHA" \
        --json databaseId,headBranch --jq "[.[] | select(.headBranch == \"$GITHUB_REF_NAME\")][0].databaseId // empty") || continue
  [[ -n "$run" ]] || continue
  # The runner is 0 until a machine takes the job
  state=$(gh api "repos/$GITHUB_REPOSITORY/actions/runs/$run/jobs" \
          --jq '.jobs[0] | "\(.status) \(.runner_id // 0) \(.conclusion)"') || { state=""; continue; }
  echo "macOS: $state"
  case "$state" in
    "completed "*" success") echo "The macOS tests passed"; exit 0 ;;
    "completed 0 "*) no_mac ;;
    "completed "*) echo "::error title=macOS::The macOS tests failed, see the run $run"; exit 1 ;;
  esac
done

[[ "$state" == "queued 0 "* ]] && no_mac
echo "::error title=macOS::No result of the macOS tests (last state: ${state:-none})"
exit 1
