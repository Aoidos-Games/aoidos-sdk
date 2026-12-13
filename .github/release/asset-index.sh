#!/usr/bin/env bash
set -euo pipefail

release_id="$1"
gh api --paginate --slurp "repos/$GITHUB_REPOSITORY/releases/$release_id/assets?per_page=100" |
  jq -e '
    [ .[][] | select(.state == "uploaded" and (.name | startswith("aoidos-sdk-")))
      | { name, size, sha256: (.digest // "" | sub("^sha256:"; "")) }
    ] | sort_by(.name)'
