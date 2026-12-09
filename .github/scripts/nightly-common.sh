#!/usr/bin/env bash
# Helpers shared by nightly-check.sh, release-candidate-check.sh and publish-prerelease.sh (sourced, not run).
# Requires: gh and jq. No exit: every helper is safe to call in a subshell.

# Fetch a release of a repository as raw JSON (GitHub REST API), and check its structure once, so that
# the callers can rely on it. No exit and safe under "set -e": can be called in a subshell.
# Arguments: $1 - repository, "owner/name",
#            $2 - tag of the release ("nightly", "v3.4.0"...).
# Output: the release JSON on stdout (only on success); gh error messages on stderr.
# Returns: 0 on success,
#          2 if the release does not exist (HTTP 404),
#          1 on any other error (network, authentication, rate limit) or malformed answer (not JSON, not
#            an object, "assets" not an array, or an asset not an object with a string "name").
fetchRelease() {
  local errFile json rc
  errFile=$(mktemp)
  json=$(gh api "repos/$1/releases/tags/$2" 2> "$errFile") && rc=0 || rc=$?
  if [ $rc -ne 0 ]; then
    if grep -q "HTTP 404" "$errFile"; then
      rm -f "$errFile"
      return 2
    fi
    sed "s|^|  $1: |" "$errFile" >&2
    rm -f "$errFile"
    return 1
  fi
  rm -f "$errFile"
  if ! jq -e 'type == "object" and (.assets | type == "array")
              and (.assets | all(type == "object" and (.name | type == "string")))' > /dev/null 2>&1 <<< "$json"; then
    echo "  $1: unexpected answer for the $2 release" >&2
    return 1
  fi
  printf '%s\n' "$json"
}

# Extract the release notes from a release JSON.
# Arguments: $1 - release JSON (see fetchRelease).
# Output: the notes on stdout, empty when the release has none (null body).
releaseNotes() {
  jq -r 'if .body | type == "string" then .body else "" end' <<< "$1"
}

# Find the single fully uploaded asset whose name ends with a suffix, and validate its name and upload
# date. Assets still being uploaded (state other than "uploaded") are ignored.
# Arguments: $1 - release JSON (see fetchRelease),
#            $2 - name suffix, e.g. "-linux.tar.gz".
# Globals modified: ASSET_NAME, ASSET_DATE: the asset name and upload date (ISO 8601 UTC), both empty
#                   unless found and valid.
# Returns: 0 if found and valid,
#          1 if no asset has this suffix,
#          3 if the answer looks malformed: several matches, unexpected characters in the name (it ends
#            up in the release notes and the workflow outputs), or unexpected date format.
findAsset() {
  local asset count name created
  ASSET_NAME=""
  ASSET_DATE=""
  # The structure (assets are objects with a string name) is checked by fetchRelease
  asset=$(jq -c --arg suffix "$2" '[.assets[] | select(.state == "uploaded" and (.name | endswith($suffix)))]' <<< "$1") || return 3
  count=$(jq 'length' <<< "$asset")
  [ "$count" = "0" ] && return 1
  [ "$count" = "1" ] || return 3
  # "// empty": a missing or null field gives an empty string, rejected by the checks below
  name=$(jq -r '.[0].name // empty' <<< "$asset")
  created=$(jq -r '.[0].created_at // empty' <<< "$asset")
  [[ "$name" =~ ^[A-Za-z0-9._-]+$ ]] && [ "$name" != "$2" ] || return 3
  [[ "$created" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]] || return 3
  ASSET_NAME="$name"
  ASSET_DATE="$created"
}

# Check whether release notes list an archive, written as `name` (Markdown inline code, as in the
# notes of the Meshroom and QtAliceVision releases).
# Arguments: $1 - release notes,
#            $2 - archive name.
# Returns: 0 if listed, 1 otherwise.
notesList() {
  grep -qF "\`$2\`" <<< "$1"
}
