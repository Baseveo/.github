#!/usr/bin/env bash
# Prints the release notes of a version tag in Markdown, built from the Conventional Commits
# (https://www.conventionalcommits.org) made since the previous version.
#
#   release-notes.sh [--to REVISION] [--repository OWNER/NAME] [--header TEXT] TAG
#
# Run it inside the repository, with its whole history and tags (a shallow clone is refused,
# since it would silently drop commits). TAG need not exist yet: --to, by default TAG when it
# exists and HEAD otherwise, is the last commit of the version, so the notes can be read before
# tagging. The previous version is the closest final tag (vX.Y.Z) below it; for a pre-release
# (vX.Y.Z-rc.1) the closest tag of any kind, so that each candidate lists what changed since the
# last one.
set -euo pipefail

usage() {
  echo "usage: release-notes.sh [--to REVISION] [--repository OWNER/NAME] [--header TEXT] TAG" >&2
  exit 2
}

tag=
to=
repository=${GITHUB_REPOSITORY:-}
header=
while [ $# -gt 0 ]; do
  case "$1" in
    --to) [ $# -ge 2 ] || usage; to=$2; shift 2 ;;
    --repository) [ $# -ge 2 ] || usage; repository=$2; shift 2 ;;
    --header) [ $# -ge 2 ] || usage; header=$2; shift 2 ;;
    -*) usage ;;
    *) [ -z "$tag" ] || usage; tag=$1; shift ;;
  esac
done
[ -n "$tag" ] || usage

version_pattern='^v[0-9]+\.[0-9]+\.[0-9]+(-[0-9A-Za-z.-]+)?$'
if ! [[ $tag =~ $version_pattern ]]; then
  echo "release-notes.sh: $tag is not a version tag such as v1.2.3 or v1.2.3-rc.1" >&2
  exit 2
fi

if [ "$(git rev-parse --is-shallow-repository)" = true ]; then
  echo "release-notes.sh: the clone is shallow; check out with fetch-depth: 0" >&2
  exit 1
fi

if [ -z "$to" ]; then
  if git rev-parse --verify --quiet "refs/tags/$tag" >/dev/null; then
    to=$tag
  else
    to=HEAD
  fi
fi
to_commit=$(git rev-parse --verify "$to^{commit}")

# Without --repository, the owner and name come from the origin remote, for the commit links.
if [ -z "$repository" ]; then
  origin_url=$(git remote get-url origin 2>/dev/null || true)
  repository=$(printf '%s' "$origin_url" | sed -E -n 's#^(https://github\.com/|git@github\.com:)([^/]+/[^/]+)$#\2#p' | sed 's/\.git$//')
fi

# With versionsort.suffix, v1.0.0-rc.1 sorts before v1.0.0, as semantic versioning wants.
previous=
while IFS= read -r candidate; do
  [ "$candidate" != "$tag" ] || continue
  [[ $candidate =~ $version_pattern ]] || continue
  if [[ $tag != *-* && $candidate == *-* ]]; then
    continue
  fi
  previous=$candidate
  break
done < <(git -c versionsort.suffix=- tag --merged "$to_commit" --sort=-version:refname)

if [ -n "$previous" ]; then
  range="$previous..$to_commit"
else
  range=$to_commit
fi

breaking=()
features=()
fixes=()
performance=()
documentation=()
maintenance=()
other=()

commit_link() {
  local sha=$1
  if [ -n "$repository" ]; then
    printf '[%s](https://github.com/%s/commit/%s)' "${sha:0:7}" "$repository" "$sha"
  else
    printf '%s' "${sha:0:7}"
  fi
}

# The text of a BREAKING CHANGE footer: the paragraph that starts with it, joined on one line.
breaking_footer() {
  printf '%s\n' "$1" | awk '
    /^BREAKING[ -]CHANGE: / { found = 1; sub(/^BREAKING[ -]CHANGE: /, ""); text = $0; next }
    found && /^[[:space:]]*$/ { exit }
    found { text = text " " $0 }
    END { print text }
  '
}

subject_pattern='^([a-z]+)(\(([^)]+)\))?(!)?: (.+)$'
# Commits are separated by a record separator and their fields by a unit separator, since a
# body may hold any other character.
while IFS=$'\x1f' read -r -d $'\x1e' sha subject body; do
  sha=${sha#$'\n'}
  [ -n "$sha" ] || continue
  link=$(commit_link "$sha")
  if [[ $subject =~ $subject_pattern ]]; then
    type=${BASH_REMATCH[1]}
    scope=${BASH_REMATCH[3]}
    bang=${BASH_REMATCH[4]}
    description=${BASH_REMATCH[5]}
  else
    type=
    scope=
    bang=
    description=$subject
  fi
  line="$description ($link)"
  [ -z "$scope" ] || line="**$scope:** $line"

  footer=$(breaking_footer "$body")
  if [ -n "$bang" ] || [ -n "$footer" ]; then
    [ -z "$footer" ] || line="$line"$'\n'"  $footer"
    breaking+=("$line")
    continue
  fi
  case "$type" in
    feat) features+=("$line") ;;
    fix) fixes+=("$line") ;;
    perf) performance+=("$line") ;;
    docs) documentation+=("$line") ;;
    build | chore | ci | refactor | style | test) maintenance+=("$line") ;;
    *) other+=("$line") ;;
  esac
done < <(git log --no-merges --format='%H%x1f%s%x1f%b%x1e' "$range")

print_section() {
  local title=$1
  shift
  [ $# -gt 0 ] || return 0
  printf '### %s\n\n' "$title"
  printf -- '- %s\n' "$@"
  printf '\n'
}

if [ -n "$header" ]; then
  printf '%s\n\n' "$header"
fi

total=$((${#breaking[@]} + ${#features[@]} + ${#fixes[@]} + ${#performance[@]} + ${#documentation[@]} + ${#maintenance[@]} + ${#other[@]}))
if [ "$total" -eq 0 ]; then
  printf 'No changes since %s: this repository is tagged with the rest of the version.\n\n' "${previous:-the first commit}"
fi

print_section 'Breaking changes' ${breaking[@]+"${breaking[@]}"}
print_section 'Features' ${features[@]+"${features[@]}"}
print_section 'Bug fixes' ${fixes[@]+"${fixes[@]}"}
print_section 'Performance' ${performance[@]+"${performance[@]}"}
print_section 'Documentation' ${documentation[@]+"${documentation[@]}"}
print_section 'Other changes' ${other[@]+"${other[@]}"}

# Build, CI, tests and dependency updates matter to contributors more than to users: folded.
if [ ${#maintenance[@]} -gt 0 ]; then
  printf '<details>\n<summary>Maintenance (%d)</summary>\n\n' "${#maintenance[@]}"
  printf -- '- %s\n' "${maintenance[@]}"
  printf '\n</details>\n\n'
fi

if [ -n "$previous" ] && [ -n "$repository" ]; then
  printf '**Full changelog**: https://github.com/%s/compare/%s...%s\n' "$repository" "$previous" "$tag"
elif [ -z "$previous" ]; then
  printf 'First release of this repository.\n'
fi
