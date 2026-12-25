#!/usr/bin/env bash
# Releases a Baseveo version: tags the ten repositories of releasing.md with the same version,
# in its order, and waits for each release workflow before going on.
#
#   scripts/release.sh [--dry-run] [--upgrade-notes FILE] [--root DIRECTORY] VERSION
#
# 1. Checks every repository: a clean checkout of main, equal to origin/main, with every CI
#    check of that commit passed, and no tag VERSION yet, locally or on GitHub.
# 2. Prints the commits to tag and the notes each release will get. --dry-run stops here.
# 3. Asks you to type the version, then tags and pushes the seven services and Studio, and waits
#    for their eight image workflows; then Infra; then waits for you to rehearse a server
#    install from the Infra tag; then the CLI last, since it runs the images of its own version.
# 4. With --upgrade-notes, puts that file (the hand-written sections of releasing.md, "Release
#    notes") on top of the CLI release.
#
# The repositories are the sibling checkouts of this one (--root to change it). It needs git,
# Bash 4 or later, gh signed in with access to the Baseveo repositories, jq and, from 1.0, the
# qualification setup documented in RELEASE-QUALIFICATION.md. A pushed tag never moves: if a
# workflow fails, fix it on main and release the next patch version.
set -euo pipefail

owner=baseveo
image_repositories=(baseveo-gateway baseveo-auth baseveo-rest baseveo-realtime baseveo-storage baseveo-meta baseveo-functions baseveo-studio)
all_repositories=("${image_repositories[@]}" baseveo-infra baseveo-cli)
notes_script="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/actions/release-notes/release-notes.sh"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

usage() {
  echo "usage: scripts/release.sh [--dry-run] [--upgrade-notes FILE] [--root DIRECTORY] VERSION" >&2
  exit 2
}

dry_run=false
upgrade_notes=
version=
while [ $# -gt 0 ]; do
  case "$1" in
    --dry-run) dry_run=true; shift ;;
    --upgrade-notes) [ $# -ge 2 ] || usage; upgrade_notes=$2; shift 2 ;;
    --root) [ $# -ge 2 ] || usage; root=$2; shift 2 ;;
    -*) usage ;;
    *) [ -z "$version" ] || usage; version=$1; shift ;;
  esac
done
[ -n "$version" ] || usage

if ! [[ $version =~ ^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$ ]]; then
  echo "release.sh: $version is not a version such as v1.2.3 or v1.2.3-rc.1" >&2
  exit 2
fi
if [ -n "$upgrade_notes" ] && [ ! -s "$upgrade_notes" ]; then
  echo "release.sh: $upgrade_notes is missing or empty" >&2
  exit 2
fi
for tool in git gh jq python3 ssh-keygen shasum; do
  command -v "$tool" > /dev/null || { echo "release.sh: $tool is required" >&2; exit 1; }
done

declare -A commits=()
qualification="$(dirname "$notes_script")/../../scripts/qualification.py"
policy_hash=$(shasum -a 256 "$qualification" | cut -d ' ' -f 1)

# Prints why a repository cannot be released, or nothing when it can.
check_repository() {
  local repository=$1 directory="$root/$1"
  if [ ! -d "$directory/.git" ]; then
    echo "no checkout at $directory"
    return
  fi
  if ! git -C "$directory" fetch --quiet --tags --prune origin; then
    echo "cannot fetch origin"
    return
  fi
  local branch
  branch=$(git -C "$directory" branch --show-current)
  [ "$branch" = main ] || echo "on branch $branch, not main"
  [ -z "$(git -C "$directory" status --porcelain)" ] || echo "uncommitted changes"
  local head remote_head
  head=$(git -C "$directory" rev-parse HEAD)
  remote_head=$(git -C "$directory" rev-parse origin/main)
  [ "$head" = "$remote_head" ] || echo "main is not origin/main: pull or push first"
  # A partially rolled-out verifier must never result in a partially tagged release.
  if ! grep -Fq "$policy_hash" "$directory/.github/workflows/release.yml"; then
    echo "release workflow does not pin the coordinator's qualification policy"
  fi
  local remote_tag
  if ! remote_tag=$(git -C "$directory" ls-remote --tags origin "refs/tags/$version"); then
    echo "cannot check remote tag $version"
  elif git -C "$directory" rev-parse --verify --quiet "refs/tags/$version" > /dev/null \
    || [ -n "$remote_tag" ]; then
    echo "tag $version already exists"
  fi
  # Every check run of the commit must be finished, and none may have failed.
  local checks
  if ! checks=$(gh api --paginate "repos/$owner/$repository/commits/$remote_head/check-runs?per_page=100" \
    --jq '.check_runs[] | "\(.name)\t\(.status)\t\(.conclusion)"'); then
    echo "cannot read the CI checks of $remote_head"
    return
  fi
  if [ -z "$checks" ]; then
    echo "no CI check on $remote_head"
  fi
  local name status conclusion
  while IFS=$'\t' read -r name status conclusion; do
    [ -n "$name" ] || continue
    if [ "$status" != completed ]; then
      echo "check '$name' is still $status"
    elif [[ $conclusion != success ]]; then
      echo "check '$name' ended in $conclusion"
    fi
  done <<< "$checks"
}

echo "Checking the ${#all_repositories[@]} repositories for $version..."
problems=0
for repository in "${all_repositories[@]}"; do
  report=$(check_repository "$repository")
  # check_repository runs in a subshell, which cannot set variables here: read the commit
  # that it checked, now fetched.
  commits[$repository]=$(git -C "$root/$repository" rev-parse origin/main 2> /dev/null || echo missing)
  if [ -n "$report" ]; then
    problems=$((problems + 1))
    printf '  %-18s NOT READY\n' "$repository"
    printf '%s\n' "$report" | sed 's/^/      /'
  else
    printf '  %-18s %s\n' "$repository" "${commits[$repository]}"
  fi
done
if [ "$problems" -gt 0 ]; then
  echo "release.sh: $problems repositories are not ready; nothing was tagged" >&2
  exit 1
fi

# Pin the same authorization throughout the sequence, including the operator pause.
qualification_args=(platform "$version")
for repository in "${all_repositories[@]}"; do
  qualification_args+=(--commit "$repository=${commits[$repository]}")
done
approval=$(python3 -I "$qualification" "${qualification_args[@]}")
echo "Verified release qualification $approval"

verify_qualification() {
  python3 -I "$qualification" "${qualification_args[@]}" --expected "$approval" > /dev/null
}

cli_release="https://github.com/$owner/baseveo-cli/releases/tag/$version"
header="Part of Baseveo $version. Upgrade notes for the whole version: [baseveo-cli $version]($cli_release)."
preview=$(mktemp -d)
for repository in "${all_repositories[@]}"; do
  repository_header=$header
  [ "$repository" != baseveo-cli ] || repository_header=
  (cd "$root/$repository" && "$notes_script" --to "${commits[$repository]}" \
    --repository "$owner/$repository" --header "$repository_header" "$version") \
    > "$preview/$repository.md"
done
echo
echo "The notes each release will get are in $preview/<repository>.md."
if [ -n "$upgrade_notes" ]; then
  echo "The CLI release gets $upgrade_notes on top of its own notes."
else
  echo "No --upgrade-notes: the CLI release gets only its generated notes."
fi

if $dry_run; then
  echo "Dry run: nothing was tagged."
  exit 0
fi

echo
echo "Tags are pushed to GitHub, start the release workflows, and never move."
read -r -p "Type $version to tag and release it: " answer
if [ "$answer" != "$version" ]; then
  echo "release.sh: cancelled; nothing was tagged" >&2
  exit 1
fi

tag_and_push() {
  local repository=$1 directory="$root/$1"
  verify_qualification
  git -C "$directory" tag --annotate --message "Baseveo $version" "$version" "${commits[$repository]}"
  git -C "$directory" push --quiet origin "refs/tags/$version"
  echo "  tagged $repository at ${commits[$repository]}"
}

# Waits for the release workflow run of the tag, which GitHub may list a few seconds after the
# push, and fails when it fails.
wait_for_release() {
  local repository=$1 run= attempt
  for attempt in $(seq 1 30); do
    run=$(gh run list --repo "$owner/$repository" --workflow release.yml --event push \
      --json databaseId,headBranch --limit 20 \
      --jq "map(select(.headBranch == \"$version\")) | first | .databaseId // empty")
    [ -z "$run" ] || break
    sleep 5
  done
  if [ -z "$run" ]; then
    echo "release.sh: no release workflow started for $repository $version after $attempt tries" >&2
    return 1
  fi
  if ! gh run watch "$run" --repo "$owner/$repository" --exit-status --interval 20 > /dev/null; then
    echo "release.sh: the release workflow of $repository failed: https://github.com/$owner/$repository/actions/runs/$run" >&2
    return 1
  fi
  echo "  released $repository: https://github.com/$owner/$repository/releases/tag/$version"
}

wait_for_all() {
  local repository failed=0
  for repository in "$@"; do
    wait_for_release "$repository" || failed=1
  done
  if [ "$failed" -ne 0 ]; then
    echo "release.sh: stopped before the next step. Fix the failure on main and release the next patch version." >&2
    exit 1
  fi
}

echo "Step 1/3: the seven services and Studio"
for repository in "${image_repositories[@]}"; do
  tag_and_push "$repository"
done
wait_for_all "${image_repositories[@]}"

echo "Image digests (record them in the release issue):"
for repository in "${image_repositories[@]}"; do
  digest=$(gh api "orgs/$owner/packages/container/$repository/versions" \
    --jq "map(select(.metadata.container.tags | index(\"$version\"))) | first | .name // empty" 2> /dev/null) \
    || digest=
  printf '  ghcr.io/baseveo/%s:%s %s\n' "$repository" "$version" "${digest:-(not readable: gh needs the read:packages scope)}"
done

echo "Step 2/3: Infra"
tag_and_push baseveo-infra
wait_for_all baseveo-infra

echo
echo "Before the CLI (releasing.md, step 3): rehearse a server install from the Infra tag"
echo "$version, with the published images and 'bash compose/check-release.sh'."
read -r -p "Type continue once it works, to tag the CLI: " answer
if [ "$answer" != continue ]; then
  echo "release.sh: stopped before the CLI. Keep existing tags immutable and follow the recovery procedure." >&2
  exit 1
fi

echo "Step 3/3: the CLI"
tag_and_push baseveo-cli
wait_for_all baseveo-cli

if [ -n "$upgrade_notes" ]; then
  verify_qualification
  generated=$(gh release view "$version" --repo "$owner/baseveo-cli" --json body --jq .body)
  combined=$(mktemp)
  { cat "$upgrade_notes"; printf '\n\n---\n\n%s\n' "$generated"; } > "$combined"
  gh release edit "$version" --repo "$owner/baseveo-cli" --notes-file "$combined" > /dev/null
  echo "  added $upgrade_notes on top of the CLI release"
fi

echo
echo "Baseveo $version is released: $cli_release"
echo "Still by hand (releasing.md, step 4): start a clean CLI project without --source, and record"
echo "the commits, digests, checksum and results in the release issue."
