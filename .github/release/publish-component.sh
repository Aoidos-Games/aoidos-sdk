#!/usr/bin/env bash
set -euo pipefail

tag="$SDK_TAG"
component="$SDK_COMPONENT"
source_sha="$SDK_SOURCE_SHA"
manifest=manifests/upstream.json
test "$tag" = "v$(jq -er .sdk_version "$manifest")"
test "$source_sha" = "$(git rev-parse HEAD)"

# 每次写入一个组件的全部适用平台，再从 Release 资产重新生成全局清单。
packages=("dist/aoidos-sdk-$component-linux-x64.tar.gz")
if [[ "$component" != ggml-cuda ]]; then
  packages+=("dist/aoidos-sdk-$component-macos-arm64.tar.gz" "dist/aoidos-sdk-$component-win-x64.zip")
fi
for package in "${packages[@]}"; do
  test -s "$package"
done

reference="$(git -c credential.helper= -c 'credential.helper=!gh auth git-credential' \
  ls-remote origin "refs/tags/$tag" "refs/tags/$tag^{}")"
if [[ -n "$reference" ]]; then
  # 带注释标签以解引用后的提交为准。
  target_sha="$(awk 'END { print $1 }' <<< "$reference")"
  if [[ "$target_sha" != "$source_sha" ]]; then
    echo "Tag $tag points to $target_sha, expected $source_sha."
    exit 1
  fi
  tag_option=(--verify-tag)
else
  tag_option=(--target "$source_sha")
fi

metadata="$(mktemp -d)"
trap 'rm -rf -- "$metadata"' EXIT
cp THIRD_PARTY_LICENSES/README.md "$metadata/THIRD_PARTY_LICENSES.md"
files=("$metadata/manifest.json" "$metadata/SHA256SUMS" "$metadata/THIRD_PARTY_LICENSES.md")

upload_assets() {
  for attempt in 1 2 3; do
    if gh release upload "$tag" "$@" --clobber; then
      return 0
    fi
    if [[ "$attempt" != 3 ]]; then sleep 2; fi
  done
  return 1
}

refresh_index() {
  for attempt in 1 2 3; do
    bash .github/release/asset-index.sh "$release_id" > "$metadata/assets.json"
    if [[ "$upload_status" != 0 ]]; then
      return 0
    fi

    current=true
    for archive in "${packages[@]}"; do
      digest="$(sha256sum "$archive" | cut -d ' ' -f 1)"
      if ! jq -e --arg name "${archive##*/}" --arg sha "$digest" \
        'any(.[]; .name == $name and .sha256 == $sha)' "$metadata/assets.json" >/dev/null; then
        current=false
        break
      fi
    done
    if [[ "$current" == true ]]; then return 0; fi
    if [[ "$attempt" != 3 ]]; then sleep 2; fi
  done
  echo "Release $tag does not report the new $component archive digests."
  return 1
}

if release="$(gh api "repos/$GITHUB_REPOSITORY/releases/tags/$tag")"; then
  if [[ "$(jq -r '.immutable // false' <<< "$release")" == true ]]; then
    echo "Release $tag is immutable. This workflow requires replaceable assets."
    exit 1
  fi
  test "${tag_option[0]}" = --verify-tag
  release_id="$(jq -er .id <<< "$release")"
  upload_status=0
  upload_assets "${packages[@]}" || upload_status=$?
  # 如果某个平台上传失败，仍将校验清单同步到当前可下载的资产。
  refresh_index
  cmake -DASSET_INDEX="$metadata/assets.json" -DOUTPUT="$metadata" -P cmake/sdk/manifest.cmake
  upload_assets "${files[@]}"
  exit "$upload_status"
else
  if [[ "$component" == ggml-cuda ]]; then
    echo "CUDA requires the existing base SDK Release $tag."
    exit 1
  fi
  cmake -DDIST="$PWD/dist" -DOUTPUT="$metadata" -P cmake/sdk/manifest.cmake
  gh release create "$tag" "${packages[@]}" "${files[@]}" "${tag_option[@]}" \
    --title "aoidos-sdk $tag" --generate-notes
fi
