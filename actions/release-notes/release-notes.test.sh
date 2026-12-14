#!/usr/bin/env bash
# Integration tests of release-notes.sh: each test builds a throwaway Git repository in a
# temporary directory, so they read real `git log` output. Run: bash release-notes.test.sh
set -euo pipefail

script="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/release-notes.sh"
failures=0
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

# Fixed identity and dates, so that the repository does not depend on the machine.
export GIT_AUTHOR_NAME=Test GIT_AUTHOR_EMAIL=test@example.com
export GIT_COMMITTER_NAME=Test GIT_COMMITTER_EMAIL=test@example.com
export GIT_AUTHOR_DATE='2026-01-01T00:00:00Z' GIT_COMMITTER_DATE='2026-01-01T00:00:00Z'
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

new_repository() {
  local directory="$work/$1"
  git init --quiet --initial-branch=main "$directory"
  cd "$directory"
}

commit() {
  git commit --quiet --allow-empty -m "$1"
}

expect_contains() {
  local name=$1 output=$2 expected=$3
  if [[ $output != *"$expected"* ]]; then
    printf 'FAIL %s\n  expected to contain: %s\n  output:\n%s\n' "$name" "$expected" "$output"
    failures=$((failures + 1))
  fi
}

expect_absent() {
  local name=$1 output=$2 unexpected=$3
  if [[ $output == *"$unexpected"* ]]; then
    printf 'FAIL %s\n  expected not to contain: %s\n  output:\n%s\n' "$name" "$unexpected" "$output"
    failures=$((failures + 1))
  fi
}

test_features_and_fixes_get_their_own_sections() {
  new_repository sections
  commit 'feat: first'
  git tag v0.1.0
  commit 'feat(api): add a route'
  commit 'fix: refuse an empty name'
  commit 'perf: cache the schema'
  commit 'docs: explain the route'

  local output
  output=$("$script" --repository Baseveo/example v0.2.0)

  expect_contains "${FUNCNAME[0]}" "$output" $'### Features\n\n- **api:** add a route'
  expect_contains "${FUNCNAME[0]}" "$output" $'### Bug fixes\n\n- refuse an empty name'
  expect_contains "${FUNCNAME[0]}" "$output" $'### Performance\n\n- cache the schema'
  expect_contains "${FUNCNAME[0]}" "$output" $'### Documentation\n\n- explain the route'
  expect_absent "${FUNCNAME[0]}" "$output" 'first'
}

test_maintenance_commits_are_folded() {
  new_repository maintenance
  commit 'feat: first'
  git tag v0.1.0
  commit 'ci: pin the actions'
  commit 'chore(deps): Bump golang.org/x/crypto'

  local output
  output=$("$script" --repository Baseveo/example v0.2.0)

  expect_contains "${FUNCNAME[0]}" "$output" '<summary>Maintenance (2)</summary>'
  expect_contains "${FUNCNAME[0]}" "$output" '- **deps:** Bump golang.org/x/crypto'
}

test_breaking_changes_come_first_with_their_footer() {
  new_repository breaking
  commit 'feat: first'
  git tag v0.1.0
  commit 'feat!: drop the old route'
  commit $'fix: escape wildcards\n\nBREAKING CHANGE: % is no longer a wildcard:\nuse * instead.\n\nRefs #1'

  local output
  output=$("$script" --repository Baseveo/example v0.2.0)

  expect_contains "${FUNCNAME[0]}" "$output" $'### Breaking changes\n\n- escape wildcards'
  expect_contains "${FUNCNAME[0]}" "$output" '  % is no longer a wildcard: use * instead.'
  expect_contains "${FUNCNAME[0]}" "$output" '- drop the old route'
  expect_absent "${FUNCNAME[0]}" "$output" '### Features'
  expect_absent "${FUNCNAME[0]}" "$output" 'Refs #1'
}

test_final_version_starts_from_the_previous_final_version() {
  new_repository final
  commit 'feat: in one'
  git tag v1.0.0
  commit 'feat: in the candidate'
  git tag v1.1.0-rc.1
  commit 'fix: after the candidate'

  local output
  output=$("$script" --repository Baseveo/example v1.1.0)

  expect_contains "${FUNCNAME[0]}" "$output" 'in the candidate'
  expect_contains "${FUNCNAME[0]}" "$output" 'after the candidate'
  expect_contains "${FUNCNAME[0]}" "$output" 'compare/v1.0.0...v1.1.0'
}

test_candidate_starts_from_the_previous_candidate() {
  new_repository candidate
  commit 'feat: in one'
  git tag v1.0.0
  commit 'feat: in the first candidate'
  git tag v1.1.0-rc.1
  commit 'fix: in the second candidate'

  local output
  output=$("$script" --repository Baseveo/example v1.1.0-rc.2)

  expect_contains "${FUNCNAME[0]}" "$output" 'in the second candidate'
  expect_absent "${FUNCNAME[0]}" "$output" 'in the first candidate'
  expect_contains "${FUNCNAME[0]}" "$output" 'compare/v1.1.0-rc.1...v1.1.0-rc.2'
}

test_existing_tag_is_described_up_to_its_own_commit() {
  new_repository existing
  commit 'feat: first'
  git tag v0.1.0
  commit 'feat: in the second version'
  git tag v0.2.0
  commit 'feat: after the second version'

  local output
  output=$("$script" --repository Baseveo/example v0.2.0)

  expect_contains "${FUNCNAME[0]}" "$output" 'in the second version'
  expect_absent "${FUNCNAME[0]}" "$output" 'after the second version'
}

test_first_release_lists_the_whole_history() {
  new_repository first
  commit 'feat: start'

  local output
  output=$("$script" --repository Baseveo/example v0.1.0)

  expect_contains "${FUNCNAME[0]}" "$output" '- start'
  expect_contains "${FUNCNAME[0]}" "$output" 'First release of this repository.'
}

test_unchanged_repository_says_so() {
  new_repository unchanged
  commit 'feat: first'
  git tag v0.1.0

  local output
  output=$("$script" --repository Baseveo/example v0.2.0)

  expect_contains "${FUNCNAME[0]}" "$output" 'No changes since v0.1.0'
}

test_header_comes_first() {
  new_repository header
  commit 'feat: first'

  local output
  output=$("$script" --repository Baseveo/example --header 'Part of Baseveo v0.1.0.' v0.1.0)

  expect_contains "${FUNCNAME[0]}" "$output" $'Part of Baseveo v0.1.0.\n\n### Features'
}

test_tag_that_is_not_a_version_is_refused() {
  new_repository refused
  commit 'feat: first'

  local status=0
  "$script" latest 2>/dev/null || status=$?

  if [ "$status" -ne 2 ]; then
    printf 'FAIL %s\n  expected exit status 2, got %s\n' "${FUNCNAME[0]}" "$status"
    failures=$((failures + 1))
  fi
}

for test in $(declare -F | awk '$3 ~ /^test_/ { print $3 }'); do
  "$test"
done

if [ "$failures" -gt 0 ]; then
  printf '%d check(s) failed\n' "$failures"
  exit 1
fi
echo 'release-notes: all tests passed'
