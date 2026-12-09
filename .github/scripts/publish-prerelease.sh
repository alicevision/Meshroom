#!/usr/bin/env bash
# Publish the freshly built archives to a persistent pre-release, all-or-nothing as far as GitHub allows it:
# the previous archives stay published until the new ones are fully uploaded. Used for the "nightly" release
# (nightly.yml) and for the "v<version>" release of a release branch (release-candidate.yml).
# A release already published as final (not a pre-release) is never modified: the script fails instead.
#
# Steps (any error stops the script with a failure, see each function):
#   1. preflight:       validate the environment, check that the four local archives are present (their
#                       content is verified by build-binary.yml), create the pre-release if needed, read
#                       the current assets. Nothing existing is modified on GitHub before this succeeds.
#   2. uploadAssets:    upload the new archives next to the old ones; on failure, remove what was uploaded
#                       so that the previous release is left intact.
#   3. deleteOldAssets: remove the previous archives.
#   4. updateNotes:     rewrite the title and notes (commit, archives, AliceVision / QtAliceVision archives).
#   5. verifyRelease:   check the final state: exactly the four new archives, fully uploaded, with the local
#                       sizes, and notes listing them and the commit.
#
# The four archives, per platform (Linux, Windows): Meshroom only, and "full" (Meshroom with AliceVision and
# QtAliceVision).
#
# A failure after step 2 cannot be rolled back. For the nightly, it leaves a state that the hourly nightly
# check (.github/scripts/nightly-check.sh) detects: duplicate archives (error, run the workflow manually), or
# notes not matching the archives (rebuild). For a release candidate, the next push (or a manual run of the
# Release Candidate workflow) republishes it.
#
# Environment: GH_TOKEN, GITHUB_REPOSITORY, GITHUB_SHA, BUILD_LABEL, SHORT_SHA,
#              RELEASE_TAG ("nightly", "v<version>"), RELEASE_TITLE,
#              RELEASE_WARNING (Markdown, first line of the notes),
#              RELEASE_DEPENDENCIES ("nightlies", "releases": the kind of AliceVision / QtAliceVision archives),
#              AV_LINUX, AV_WINDOWS, QTAV_LINUX, QTAV_WINDOWS (may be empty: "unknown" in the notes),
#              DIST_DIR (folder of the downloaded build artifacts, default "dist").
# Requires: gh, jq (preinstalled on the GitHub-hosted Ubuntu runners).
set -euo pipefail

DIST_DIR="${DIST_DIR:-dist}"

# fetchRelease
# shellcheck source=nightly-common.sh
source "$(dirname "${BASH_SOURCE[0]}")/nightly-common.sh"

# Set by preflight
REPO=""
TAG=""
LINUX_NAME=""
WINDOWS_NAME=""
LINUX_FULL_NAME=""
WINDOWS_FULL_NAME=""
# Paths of the four local archives, and their names one per line
NEW_FILES=()
NEW_NAMES=""
# Names of the assets of the release before publication, one per line
OLD_ASSETS=""

# ──────────────────────────────────────────────────────────────────────────────
# Helpers
# ──────────────────────────────────────────────────────────────────────────────

# Stop the publication with a GitHub error annotation and a failed run.
# Arguments: $1 - message.
fail() {
  echo "::error title=Release publication::$1"
  exit 1
}

# Check whether a name is in a newline-separated list.
# Arguments: $1 - list, $2 - name.
# Returns: 0 if listed, 1 otherwise.
inList() {
  grep -qxF -- "$2" <<< "$1"
}

# ──────────────────────────────────────────────────────────────────────────────
# Steps
# ──────────────────────────────────────────────────────────────────────────────

# Validate the environment and the local archives, create the pre-release if it does not exist yet, check
# that it is still a pre-release, and record its current assets. Nothing existing is modified on GitHub by
# this step.
# Globals modified: REPO, TAG, LINUX_NAME, WINDOWS_NAME, LINUX_FULL_NAME, WINDOWS_FULL_NAME, NEW_FILES, NEW_NAMES,
#                   OLD_ASSETS.
# Exits: fail on any problem.
preflight() {
  local release rc linuxTop windowsTop file
  REPO="${GITHUB_REPOSITORY:-}"
  [ -n "$REPO" ] || fail "GITHUB_REPOSITORY is not set"
  TAG="${RELEASE_TAG:-}"
  [[ "$TAG" =~ ^[A-Za-z0-9._-]+$ ]] || fail "Invalid RELEASE_TAG '${TAG}'"
  [ -n "${RELEASE_TITLE:-}" ] || fail "RELEASE_TITLE is not set"
  [ -n "${RELEASE_WARNING:-}" ] || fail "RELEASE_WARNING is not set"
  [ -n "${RELEASE_DEPENDENCIES:-}" ] || fail "RELEASE_DEPENDENCIES is not set"
  [[ "${GITHUB_SHA:-}" =~ ^[0-9a-f]{40}$ ]] || fail "Invalid GITHUB_SHA '${GITHUB_SHA:-}'"
  [[ "${SHORT_SHA:-}" =~ ^[0-9a-f]{7,}$ && "$GITHUB_SHA" == "$SHORT_SHA"* ]] || fail "Invalid SHORT_SHA '${SHORT_SHA:-}'"
  # The label ends up in asset names: only allow safe characters
  [[ "${BUILD_LABEL:-}" =~ ^[A-Za-z0-9._-]+$ ]] || fail "Invalid BUILD_LABEL '${BUILD_LABEL:-}'"

  # Every archive of a platform holds the same top-level folder
  linuxTop="Meshroom-${BUILD_LABEL}-linux"
  windowsTop="Meshroom-${BUILD_LABEL}-windows"
  LINUX_NAME="${linuxTop}.tar.gz"
  WINDOWS_NAME="${windowsTop}.zip"
  LINUX_FULL_NAME="${linuxTop}-full.tar.gz"
  WINDOWS_FULL_NAME="${windowsTop}-full.zip"
  NEW_FILES=(
    "${DIST_DIR}/binary-linux/${LINUX_NAME}"
    "${DIST_DIR}/binary-windows/${WINDOWS_NAME}"
    "${DIST_DIR}/binary-linux/${LINUX_FULL_NAME}"
    "${DIST_DIR}/binary-windows/${WINDOWS_FULL_NAME}"
  )
  NEW_NAMES=$(for file in "${NEW_FILES[@]}"; do basename "$file"; done)

  # Content and integrity verified by build-binary.yml ("Verify archives"), and by the artifact transfer
  for file in "${NEW_FILES[@]}"; do
    [ -s "$file" ] || fail "Archive missing or empty: $file"
  done

  release=$(fetchRelease "$REPO" "$TAG") && rc=0 || rc=$?
  if [ $rc -eq 2 ]; then
    echo "Creating the ${TAG} pre-release"
    gh release create "$TAG" --repo "$REPO" --target "$GITHUB_SHA" --title "$RELEASE_TITLE" \
      --notes "_(first build)_" --prerelease || fail "Cannot create the ${TAG} release"
    release=$(fetchRelease "$REPO" "$TAG") || fail "Cannot read the ${TAG} release after creating it"
  elif [ $rc -ne 0 ]; then
    fail "Cannot read the ${TAG} release"
  fi
  # Unticking "pre-release" ships the release: its archives and tag are final from then on
  [ "$(jq -r '.prerelease' <<< "$release")" = "true" ] \
    || fail "The ${TAG} release is already published as final (not a pre-release): it is not updated"
  OLD_ASSETS=$(jq -r '.assets[].name' <<< "$release") || fail "Cannot list the assets of the ${TAG} release"
  echo "Current assets: ${OLD_ASSETS:-none}" | tr '\n' ' '
  echo
}

# Remove the new archives uploaded by a failed uploadAssets, unless they replaced assets of the same name
# (those cannot be restored: the nightly check then sees a missing archive and rebuilds; a release candidate is
# republished by the next push).
# Globals read: NEW_NAMES, OLD_ASSETS.
rollbackUpload() {
  local name
  while IFS= read -r name; do
    if ! inList "$OLD_ASSETS" "$name"; then
      echo "Rollback: removing ${name}"
      gh release delete-asset "$TAG" "$name" --repo "$REPO" --yes \
        || echo "::warning title=Release publication::Rollback: cannot remove ${name} (not uploaded?)"
    fi
  done <<< "$NEW_NAMES"
}

# Upload the four new archives next to the previous ones. An asset with the same name (rebuild of the same
# commit the same day, e.g. for a new AliceVision nightly or a manual rerun) is replaced (--clobber).
# Exits: fail after rollbackUpload if the upload fails.
uploadAssets() {
  echo "Uploading ${NEW_NAMES//$'\n'/, }"
  if ! gh release upload "$TAG" --repo "$REPO" --clobber "${NEW_FILES[@]}"; then
    rollbackUpload
    fail "Upload failed: the previous ${TAG} archives are left in place"
  fi
}

# Remove the previous archives: every recorded asset that is not one of the four new archives.
# Globals read: OLD_ASSETS, NEW_NAMES.
# Exits: fail if a removal fails (the nightly check then sees duplicate archives and reports an error).
deleteOldAssets() {
  local name
  while IFS= read -r name; do
    [ -n "$name" ] || continue
    if ! inList "$NEW_NAMES" "$name"; then
      echo "Removing previous asset: ${name}"
      gh release delete-asset "$TAG" "$name" --repo "$REPO" --yes || fail "Cannot remove the previous asset ${name}"
    fi
  done <<< "$OLD_ASSETS"
}

# Rewrite the release title and notes. The nightly check relies on the notes of the nightly: the commit link
# (/commit/<sha>) and the archive names in `backticks`.
# Exits: fail if the update fails (the nightly check then sees notes not matching the archives and rebuilds).
updateNotes() {
  local notesFile rebuildNote=""
  notesFile=$(mktemp)
  if [ "$TAG" = "nightly" ]; then
    rebuildNote=" A new AliceVision or QtAliceVision nightly triggers a rebuild."
  fi
  cat > "$notesFile" << EOF
> [!WARNING]
> ${RELEASE_WARNING}

| | |
|---|---|
| Date   | $(date -u '+%Y-%m-%d %H:%M UTC') |
| Commit | [${SHORT_SHA}](https://github.com/${REPO}/commit/${GITHUB_SHA}) |

| | Meshroom | Meshroom + AliceVision + QtAliceVision |
|---|---|---|
| **Windows** | \`${WINDOWS_NAME}\` | \`${WINDOWS_FULL_NAME}\` |
| **Linux** | \`${LINUX_NAME}\` | \`${LINUX_FULL_NAME}\` |

The full archives are ready to use: they bundle the AliceVision and QtAliceVision ${RELEASE_DEPENDENCIES} below in the \`aliceVision/\`, \`qtPlugins/\` and \`python/\` folders of Meshroom.

### Dependencies

The binaries embed the Python interpreter of the AliceVision archive below.${rebuildNote}

| | Linux | Windows |
|---|---|---|
| AliceVision | \`${AV_LINUX:-unknown}\` | \`${AV_WINDOWS:-unknown}\` |
| QtAliceVision | \`${QTAV_LINUX:-unknown}\` | \`${QTAV_WINDOWS:-unknown}\` |
EOF
  gh release edit "$TAG" --repo "$REPO" --title "$RELEASE_TITLE" --notes-file "$notesFile" \
    || fail "Cannot update the release notes"
  rm -f "$notesFile"
}

# Check the published state: still a pre-release, exactly the four new archives, fully uploaded, with the
# sizes of the local files, and notes listing the commit and all the archives.
# Exits: fail on any mismatch.
verifyRelease() {
  local release names name file expected actual notes
  release=$(fetchRelease "$REPO" "$TAG") || fail "Cannot read the ${TAG} release for verification"
  [ "$(jq -r '.prerelease' <<< "$release")" = "true" ] || fail "The ${TAG} release is not a pre-release anymore"
  names=$(jq -r '.assets[].name' <<< "$release" | sort)
  [ "$names" = "$(sort <<< "$NEW_NAMES")" ] \
    || fail "Unexpected assets after publication: ${names//$'\n'/ }"
  notes=$(jq -r '.body // ""' <<< "$release")
  grep -qF "/commit/${GITHUB_SHA}" <<< "$notes" || fail "The release notes do not contain the commit"
  for file in "${NEW_FILES[@]}"; do
    name=$(basename "$file")
    expected=$(stat -c %s "$file")
    actual=$(jq -r --arg n "$name" '.assets[] | select(.name == $n) | "\(.state) \(.size)"' <<< "$release")
    [ "$actual" = "uploaded ${expected}" ] || fail "${name}: expected 'uploaded ${expected}', got '${actual}'"
    grep -qF "\`${name}\`" <<< "$notes" || fail "The release notes do not list ${name}"
  done
  echo "${TAG} published: ${NEW_NAMES//$'\n'/, } (${GITHUB_SHA})"
}

main() {
  preflight
  uploadAssets
  deleteOldAssets
  updateNotes
  verifyRelease
}

main "$@"
