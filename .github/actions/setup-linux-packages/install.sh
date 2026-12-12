#!/usr/bin/env bash
set -euo pipefail

action_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
state="$RUNNER_TEMP/aoidos-sdk-apt"
case "$SDK_APT_PROFILE" in
    media) manifests=("$action_dir/common.txt" "$action_dir/media.txt") ;;
    workers) manifests=("$action_dir/common.txt" "$action_dir/workers.txt") ;;
    release) manifests=("$action_dir/common.txt" "$action_dir/media.txt" "$action_dir/workers.txt") ;;
    *) printf 'Unknown SDK APT profile: %s\n' "$SDK_APT_PROFILE" >&2; exit 1 ;;
esac
mapfile -t packages < <(sed -e 's/#.*//' -e '/^[[:space:]]*$/d' "${manifests[@]}" | sort -u)

# Ubuntu 24.04 Runner 的构建依赖均来自发行版源。
ubuntu_sources=/etc/apt/sources.list.d/ubuntu.sources
if [[ ! -r "$ubuntu_sources" ]]; then ubuntu_sources=/etc/apt/sources.list; fi
test -r "$ubuntu_sources"
apt_options=(-o "Dir::Etc::sourcelist=$ubuntu_sources" -o Dir::Etc::sourceparts=- -o Acquire::Retries=3)
case "${1:-}" in
    plan)
        mkdir -p "$state/plan-archives"
        sudo apt-get "${apt_options[@]}" update --no-list-cleanup
        sudo env LC_ALL=C apt-get "${apt_options[@]}" -o "Dir::Cache::archives=$state/plan-archives" \
            --print-uris --yes --no-install-recommends install "${packages[@]}" \
            | awk '/^\047/ {print $2, $3, $4}' | LC_ALL=C sort > "$state/plan"
        if [[ -s "$state/plan" ]]; then
            version="$(sha256sum "${manifests[@]}" "$state/plan" | cut -d ' ' -f 1 | sha256sum | cut -d ' ' -f 1)"
            printf 'version=%s\n' "$version" >> "$GITHUB_OUTPUT"
        fi
        ;;
    install)
        mkdir -p "$state/archives"
        sudo apt-get "${apt_options[@]}" -o "Dir::Cache::archives=$state/archives" \
            install -y --no-install-recommends "${packages[@]}"
        ;;
    *) exit 2 ;;
esac
