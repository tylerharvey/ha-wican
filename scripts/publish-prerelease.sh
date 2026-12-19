#!/usr/bin/env bash
# Publish an already-pushed tag as a GitHub pre-release.
#
# Usage: ./scripts/publish-prerelease.sh [TAG] [OWNER/REPO]
# Auth: an authenticated `gh` CLI, or GITHUB_TOKEN with repo scope.

set -euo pipefail

tag="${1:-v3.0.0.1-alpha}"
repo="${2:-${GITHUB_REPOSITORY:-tylerharvey/ha-wican}}"
title="WiCAN EB ${tag} alpha"

if ! git ls-remote --exit-code --tags origin "refs/tags/${tag}" >/dev/null 2>&1; then
  echo "error: tag ${tag} is not on origin" >&2
  exit 1
fi

if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
  if gh release view "$tag" --repo "$repo" >/dev/null 2>&1; then
    echo "release already exists: https://github.com/${repo}/releases/tag/${tag}"
    exit 0
  fi
  gh release create "$tag" --repo "$repo" --title "$title" \
    --prerelease --latest=false --generate-notes
  gh release view "$tag" --repo "$repo" --json url -q .url
  exit 0
fi

: "${GITHUB_TOKEN:?Set GITHUB_TOKEN (repo scope) or authenticate gh}"
api="https://api.github.com/repos/${repo}/releases"

if curl -fsS -o /dev/null \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  "${api}/tags/${tag}"; then
  echo "release already exists: https://github.com/${repo}/releases/tag/${tag}"
  exit 0
fi

curl --fail-with-body -sS -X POST "${api}" \
  -H "Accept: application/vnd.github+json" \
  -H "Authorization: Bearer ${GITHUB_TOKEN}" \
  -H "X-GitHub-Api-Version: 2022-11-28" \
  -d "{\"tag_name\":\"${tag}\",\"name\":\"${title}\",\"prerelease\":true,\"generate_release_notes\":true}"
