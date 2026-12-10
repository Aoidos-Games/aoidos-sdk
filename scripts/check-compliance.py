#!/usr/bin/env python3
"""aoidos-sdk 许可合规与上游清单门禁脚本。

检查内容：
1. 校验 manifests/upstream.json 的结构、目标平台矩阵、版本锁定与允许的 SPDX 许可证。
2. 校验 THIRD_PARTY_LICENSES/README.md 覆盖清单中的全部上游组件。
3. 静态扫描 scripts/ 与 workers/ 下的构建脚本，拒绝任何 FFmpeg GPL/nonfree 编译开关。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

EXPECTED_TARGETS = ["win-x64", "linux-x64", "macos-arm64"]
EXPECTED_PACKAGES = ["media", "ggml", "ggml-cuda", "asr-worker", "llm-worker"]
ALLOWED_LICENSES = {
    "Apache-2.0",
    "BSD-2-Clause",
    "BSD-3-Clause",
    "FTL",
    "ISC",
    "LGPL-2.1-only",
    "LGPL-2.1-or-later",
    "LGPL-3.0-only",
    "LGPL-3.0-or-later",
    "MIT",
    "Zlib",
}
FLOATING_REFS = {"", "main", "master", "head", "latest", "nightly", "trunk"}

# 禁止在构建脚本中以真实编译开关形式出现的非 LGPL / nonfree 标记
FORBIDDEN_FFMPEG_FLAGS = [
    "--enable-gpl",
    "--enable-nonfree",
    "--enable-libx264",
    "--enable-libx265",
    "--enable-libfdk-aac",
    "--enable-libxvid",
    "--enable-frei0r",
    "--enable-avisynth",
]

SCAN_EXTENSIONS = {".sh", ".bash", ".ps1", ".py", ".cmake", ".txt", ".mk"}


def check_upstream_manifest(repo_root: Path) -> list[str]:
    """校验 manifests/upstream.json 的字段完整性与许可合规。"""
    errors: list[str] = []
    manifest_path = repo_root / "manifests" / "upstream.json"
    if not manifest_path.is_file():
        return [f"缺少上游清单文件: {manifest_path}"]

    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        return [f"upstream.json JSON 解析失败: {exc}"]

    if data.get("schema_version") != 1:
        errors.append(f"schema_version 必须为 1，当前为: {data.get('schema_version')!r}")

    sdk_version = data.get("sdk_version")
    if not isinstance(sdk_version, str) or not re.fullmatch(r"\d+\.\d+\.\d+(-[0-9A-Za-z.-]+)?", sdk_version):
        errors.append(f"sdk_version 必须为合法 SemVer，当前为: {sdk_version!r}")

    abi_major = data.get("abi_major")
    if not isinstance(abi_major, int) or isinstance(abi_major, bool) or abi_major < 1:
        errors.append(f"abi_major 必须为正整数，当前为: {abi_major!r}")

    targets = data.get("targets")
    if targets != EXPECTED_TARGETS:
        errors.append(f"targets 必须严格为 {EXPECTED_TARGETS}，当前为: {targets!r}")

    packages = data.get("packages")
    if packages != EXPECTED_PACKAGES:
        errors.append(f"packages 必须严格为 {EXPECTED_PACKAGES}，当前为: {packages!r}")

    components = data.get("components")
    if not isinstance(components, dict) or not components:
        errors.append("components 必须为非空对象")
        return errors

    third_party_readme = repo_root / "THIRD_PARTY_LICENSES" / "README.md"
    readme_text = third_party_readme.read_text(encoding="utf-8") if third_party_readme.is_file() else ""
    if not readme_text:
        errors.append(f"缺少第三方许可总览文件: {third_party_readme}")

    for name, info in components.items():
        if not isinstance(info, dict):
            errors.append(f"组件 {name} 配置必须为对象")
            continue

        ref = str(info.get("ref", "")).strip()
        if ref.lower() in FLOATING_REFS:
            errors.append(f"组件 {name} 使用了浮动或空引用 ref={ref!r}，必须锁定确切 tag 或 commit SHA")

        pkg = info.get("package")
        if pkg not in EXPECTED_PACKAGES:
            errors.append(f"组件 {name} 的 package={pkg!r} 不在允许列表 {EXPECTED_PACKAGES} 中")

        lic = info.get("license")
        if lic not in ALLOWED_LICENSES:
            errors.append(f"组件 {name} 的许可证 {lic!r} 未在允许的 Apache/MIT/ISC/LGPL 白名单内")

        repo_url = str(info.get("repo", ""))
        if not repo_url.startswith("https://"):
            errors.append(f"组件 {name} 的 repo 必须为 https:// URL，当前为: {repo_url!r}")

        if readme_text and f"`{name}`" not in readme_text:
            errors.append(f"THIRD_PARTY_LICENSES/README.md 未登记上游组件 `{name}`")

    return errors


def strip_comment_line(line: str, file_path: Path) -> str:
    """移除脚本中的纯注释内容，避免注释里的禁用说明触发误报。"""
    stripped = line.lstrip()
    if (
        file_path.suffix in {".sh", ".bash", ".ps1", ".py", ".cmake", ".mk"} or file_path.name == "CMakeLists.txt"
    ) and stripped.startswith("#"):
        return ""
    return line


def check_build_scripts(repo_root: Path) -> list[str]:
    """扫描构建脚本目录，拒绝任何 FFmpeg GPL/nonfree 编译开关。"""
    errors: list[str] = []
    self_path = Path(__file__).resolve()

    for subdir_name in ("scripts", "workers"):
        subdir = repo_root / subdir_name
        if not subdir.is_dir():
            continue

        for file_path in sorted(subdir.rglob("*")):
            if not file_path.is_file() or file_path.resolve() == self_path:
                continue
            if file_path.suffix not in SCAN_EXTENSIONS and file_path.name != "CMakeLists.txt":
                continue

            text = file_path.read_text(encoding="utf-8", errors="replace")
            for lineno, raw_line in enumerate(text.splitlines(), start=1):
                code_line = strip_comment_line(raw_line, file_path)
                if not code_line:
                    continue
                for flag in FORBIDDEN_FFMPEG_FLAGS:
                    if flag in code_line:
                        rel = file_path.relative_to(repo_root)
                        errors.append(f"{rel}:{lineno} 检测到禁止的 FFmpeg 非 LGPL 选项: {flag}")

    return errors


def check_ffmpeg_config_output(text: str) -> list[str]:
    """校验运行期 avutil_license()/avcodec_configuration() 输出严格为 LGPL 且不含禁止开关。"""
    errors: list[str] = []
    if "LGPL" not in text:
        errors.append("avutil_license() 输出未包含 LGPL 声明")
    errors.extend(
        f"avcodec_configuration() 输出包含禁止的非 LGPL 选项: {flag}" for flag in FORBIDDEN_FFMPEG_FLAGS if flag in text
    )
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description="检查 aoidos-sdk 上游清单与 LGPL 许可合规性")
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="仓库根目录路径（默认自动推断）",
    )
    parser.add_argument(
        "--verify-ffmpeg-config",
        type=str,
        default=None,
        help="校验运行期 avutil_license()/avcodec_configuration() 输出文本",
    )
    args = parser.parse_args()
    repo_root = args.repo_root.resolve()

    if args.verify_ffmpeg_config is not None:
        config_errors = check_ffmpeg_config_output(args.verify_ffmpeg_config)
        if config_errors:
            for err in config_errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print("FFmpeg 运行期 LGPL 配置校验通过。")
        return 0

    errors: list[str] = []
    errors.extend(check_upstream_manifest(repo_root))
    errors.extend(check_build_scripts(repo_root))

    if errors:
        print("许可与清单合规检查失败：", file=sys.stderr)
        for err in errors:
            print(f"  - {err}", file=sys.stderr)
        return 1

    print("aoidos-sdk 合规门禁检查通过。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
