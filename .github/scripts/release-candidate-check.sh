#!/usr/bin/env bash
# Prepare a release candidate build (release-candidate.yml). Writes to $GITHUB_OUTPUT (stdout when unset):
#   version:      Meshroom version, read from meshroom/__init__.py (the release is tagged "v<version>");
#   build_label:  label of the archives, "<version>-YYYY.MM.DD-<short sha>";
#   short_sha:    short commit, as in the nightly;
#   av_linux, av_windows, qtav_linux, qtav_windows: the archives of the AliceVision and QtAliceVision
#                 releases the candidate bundles (AV_RELEASE, QTAV_RELEASE).
#
# Fails, with a GitHub error annotation, when:
#  - the version cannot be read, or __version_status__ is not VersionStatus.release;
#  - a dependency release cannot be read, or does not hold exactly one fully uploaded Linux and Windows
#    archive;
#  - the QtAliceVision release is not built against the AliceVision one (its notes list the AliceVision
#    archives it is built against): its plugins would not load with these AliceVision libraries.
#
# Environment: GITHUB_SHA, AV_RELEASE, QTAV_RELEASE (release tags, e.g. "v3.4.0", "v2026.1.0"),
#              VERSION_FILE (default "meshroom/__init__.py").
# Requires: gh and jq (both preinstalled on the GitHub-hosted runners).
set -uo pipefail

AV_REPO="aliceVision/AliceVision"
QTAV_REPO="aliceVision/QtAliceVision"
VERSION_FILE="${VERSION_FILE:-meshroom/__init__.py}"
LINUX_SUFFIX="-linux.tar.gz"
WINDOWS_SUFFIX="-windows.zip"

# fetchRelease, releaseNotes, findAsset, notesList
# shellcheck source=nightly-common.sh
source "$(dirname "${BASH_SOURCE[0]}")/nightly-common.sh" || exit 1

# Stop with a GitHub error annotation and a failed run.
# Arguments: $1 - message.
fail() {
  echo "::error title=Release candidate::$1"
  exit 1
}

# Read the Linux and Windows archives of a dependency release into the variables named by the caller.
# Arguments: $1 - repository, "owner/name",
#            $2 - release tag,
#            $3 - name of the variable receiving the Linux archive name,
#            $4 - name of the variable receiving the Windows archive name,
#            $5 - name of the variable receiving the release notes.
# Exits: fail when the release cannot be read or an archive is missing or malformed.
readDependencyRelease() {
  local release suffix
  release=$(fetchRelease "$1" "$2") || fail "Cannot read the $2 release of $1"
  for suffix in "$LINUX_SUFFIX" "$WINDOWS_SUFFIX"; do
    findAsset "$release" "$suffix" || fail "No single uploaded *${suffix} archive in the $2 release of $1"
    if [ "$suffix" = "$LINUX_SUFFIX" ]; then
      printf -v "$3" '%s' "$ASSET_NAME"
    else
      printf -v "$4" '%s' "$ASSET_NAME"
    fi
  done
  printf -v "$5" '%s' "$(releaseNotes "$release")"
}

main() {
  local version status label shortSha
  local avLinux="" avWindows="" avNotes="" qtavLinux="" qtavWindows="" qtavNotes=""

  [[ "${GITHUB_SHA:-}" =~ ^[0-9a-f]{40}$ ]] || fail "Invalid GITHUB_SHA '${GITHUB_SHA:-}'"
  [[ "${AV_RELEASE:-}" =~ ^[A-Za-z0-9._-]+$ ]] || fail "Invalid AV_RELEASE '${AV_RELEASE:-}'"
  [[ "${QTAV_RELEASE:-}" =~ ^[A-Za-z0-9._-]+$ ]] || fail "Invalid QTAV_RELEASE '${QTAV_RELEASE:-}'"

  # Read, not imported: importing meshroom sets up its environment
  version=$(sed -nE 's/^__version__ = "([0-9]+\.[0-9]+\.[0-9]+)"\s*$/\1/p' "$VERSION_FILE")
  status=$(sed -nE 's/^__version_status__ = VersionStatus\.([a-z]+)\s*$/\1/p' "$VERSION_FILE")
  [ -n "$version" ] || fail "Cannot read __version__ (MAJOR.MINOR.REVISION) from ${VERSION_FILE}"
  [ "$status" = "release" ] \
    || fail "__version_status__ is VersionStatus.${status:-?} in ${VERSION_FILE}: it must be VersionStatus.release on a release branch"

  readDependencyRelease "$AV_REPO" "$AV_RELEASE" avLinux avWindows avNotes
  readDependencyRelease "$QTAV_REPO" "$QTAV_RELEASE" qtavLinux qtavWindows qtavNotes
  if ! notesList "$qtavNotes" "$avLinux" || ! notesList "$qtavNotes" "$avWindows"; then
    fail "QtAliceVision ${QTAV_RELEASE} is not built against AliceVision ${AV_RELEASE} (${avLinux}, ${avWindows})"
  fi

  shortSha="${GITHUB_SHA::7}"
  label="${version}-$(date -u '+%Y.%m.%d')-${shortSha}"
  echo "Meshroom ${version} (${label})"
  echo "AliceVision ${AV_RELEASE}:   ${avLinux} ${avWindows}"
  echo "QtAliceVision ${QTAV_RELEASE}: ${qtavLinux} ${qtavWindows}"
  {
    echo "version=${version}"
    echo "build_label=${label}"
    echo "short_sha=${shortSha}"
    echo "av_linux=${avLinux}"
    echo "av_windows=${avWindows}"
    echo "qtav_linux=${qtavLinux}"
    echo "qtav_windows=${qtavWindows}"
  } >> "${GITHUB_OUTPUT:-/dev/stdout}"
}

main "$@"
