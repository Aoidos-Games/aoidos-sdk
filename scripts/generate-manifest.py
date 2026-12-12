#!/usr/bin/env python3
"""aoidos-sdk Release 清单（manifest.json）与 SHA256SUMS 确定性生成器。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import tempfile
from pathlib import Path

CUDA_TARGET = "linux-x64"

ARTIFACT_PATTERN = re.compile(
    r"^aoidos-sdk-(?P<package>media|ggml-cuda|ggml|asr-worker|llm-worker)"
    r"-(?P<target>win-x64|linux-x64|macos-arm64)"
    r"(?P<ext>\.tar\.gz|\.tar\.xz|\.zip)$"
)


def sha256_file(path: Path) -> str:
    """计算单个文件的 SHA-256 十六进制摘要。"""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(upstream_path: Path, dist_dir: Path) -> tuple[dict, list[tuple[str, str]]]:
    """扫描 dist_dir 中的产物归档，生成确定性 manifest 数据结构与校验和列表。"""
    upstream = json.loads(upstream_path.read_text(encoding="utf-8"))
    allowed_targets = set(upstream["targets"])
    allowed_packages = set(upstream["packages"])

    artifacts: list[dict] = []
    checksums: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()

    if not dist_dir.is_dir():
        raise FileNotFoundError(f"产物目录不存在: {dist_dir}")

    for path in sorted(dist_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file():
            continue
        if path.name in {"manifest.json", "SHA256SUMS"}:
            continue

        match = ARTIFACT_PATTERN.match(path.name)
        if not match:
            raise ValueError(f"产物文件名不符合模块化命名规范: {path.name}")

        package = match.group("package")
        target = match.group("target")
        if package not in allowed_packages or target not in allowed_targets:
            raise ValueError(f"产物 {path.name} 的 package={package} 或 target={target} 未在 upstream.json 中声明")

        if package == "ggml-cuda" and target != CUDA_TARGET:
            raise ValueError(f"CUDA 归档仅支持 {CUDA_TARGET}: {path.name}")

        pair = (package, target)
        if pair in seen:
            raise ValueError(f"重复的 SDK 包与平台: {package}/{target}")
        seen.add(pair)
        size_bytes = path.stat().st_size
        if size_bytes == 0:
            raise ValueError(f"SDK 归档为空: {path.name}")
        digest = sha256_file(path)

        artifacts.append(
            {
                "package": package,
                "target": target,
                "filename": path.name,
                "size_bytes": size_bytes,
                "sha256": digest,
            }
        )
        checksums.append((digest, path.name))

    if not artifacts:
        raise ValueError(f"产物目录 {dist_dir} 中未找到任何符合规范的归档文件")

    manifest = {
        "schema_version": 1,
        "sdk_version": upstream["sdk_version"],
        "abi_major": upstream["abi_major"],
        "targets": upstream["targets"],
        "upstream": {
            name: {
                "ref": info["ref"],
                "license": info["license"],
                "repo": info["repo"],
                **({"commit": info["commit"]} if "commit" in info else {}),
            }
            for name, info in sorted(upstream["components"].items())
        },
        "artifacts": artifacts,
    }
    return manifest, checksums


def expected_release_pairs(targets: list[str]) -> set[tuple[str, str]]:
    """返回正式发布的每个平台必须提供的基础包。"""
    packages = ("media", "ggml", "asr-worker", "llm-worker")
    return {(package, target) for package in packages for target in targets}


def validate_complete_release(manifest: dict, *, require_cuda: bool = False) -> None:
    """将部分平台的构建验证与完整发布的归档验收区分开。"""
    expected = expected_release_pairs(manifest["targets"])
    actual = {(item["package"], item["target"]) for item in manifest["artifacts"]}
    optional = {("ggml-cuda", target) for target in manifest["targets"] if target == CUDA_TARGET}
    if require_cuda:
        expected.update(optional)
    missing = expected - actual
    unexpected = actual - expected - optional
    if missing or unexpected:
        raise ValueError(f"正式发布归档不符合矩阵，缺少 {sorted(missing)}，多出 {sorted(unexpected)}")
    for item in manifest["artifacts"]:
        extension = ".zip" if item["target"] == "win-x64" else ".tar.gz"
        if not item["filename"].endswith(extension):
            raise ValueError(f"正式发布的 {item['target']} 必须使用 {extension}: {item['filename']}")


def write_outputs(out_dir: Path, manifest: dict, checksums: list[tuple[str, str]]) -> None:
    """将 manifest.json 与 SHA256SUMS 确定性写入输出目录。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = out_dir / "manifest.json"
    checksums_path = out_dir / "SHA256SUMS"

    manifest_text = json.dumps(manifest, indent=2, ensure_ascii=False) + "\n"
    manifest_path.write_text(manifest_text, encoding="utf-8", newline="\n")

    # SHA256SUMS 使用 GNU coreutils 标准的双空格分隔与 LF 换行格式
    lines = [f"{digest}  {filename}" for digest, filename in checksums]
    checksums_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def run_self_test(upstream_path: Path) -> None:
    """使用临时产物夹具验证清单生成、校验和与确定性输出。"""
    with tempfile.TemporaryDirectory(prefix="aoidos-sdk-manifest-test-") as tmp:
        tmp_path = Path(tmp)
        dist_dir = tmp_path / "dist"
        dist_dir.mkdir()

        samples = {
            "aoidos-sdk-media-linux-x64.tar.gz": b"fake-media-archive",
            "aoidos-sdk-ggml-macos-arm64.tar.gz": b"fake-ggml-archive",
            "aoidos-sdk-asr-worker-win-x64.zip": b"fake-asr-worker",
            "aoidos-sdk-llm-worker-win-x64.zip": b"fake-llm-worker",
        }
        for name, content in samples.items():
            (dist_dir / name).write_bytes(content)

        manifest_a, checksums_a = build_manifest(upstream_path, dist_dir)
        manifest_b, checksums_b = build_manifest(upstream_path, dist_dir)
        assert manifest_a == manifest_b, "manifest 生成结果不具备确定性"
        assert checksums_a == checksums_b, "SHA256SUMS 生成结果不具备确定性"
        assert manifest_a["abi_major"] >= 1, "abi_major 必须为正整数"
        assert len(manifest_a["artifacts"]) == len(samples), "产物数量不匹配"

        out_dir = tmp_path / "out"
        write_outputs(out_dir, manifest_a, checksums_a)

        parsed = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        assert parsed["sdk_version"] == manifest_a["sdk_version"]

        sum_lines = (out_dir / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        assert len(sum_lines) == len(samples)
        for line in sum_lines:
            digest, filename = line.split("  ", 1)
            expected = hashlib.sha256(samples[filename]).hexdigest()
            assert digest == expected, f"{filename} 的 SHA-256 摘要不匹配"

        try:
            validate_complete_release(manifest_a)
        except ValueError:
            pass
        else:
            raise AssertionError("正式发布应拒绝部分归档")

        for package, target in expected_release_pairs(manifest_a["targets"]):
            extension = "zip" if target == "win-x64" else "tar.gz"
            (dist_dir / f"aoidos-sdk-{package}-{target}.{extension}").write_bytes(b"fake-archive")
        complete, _ = build_manifest(upstream_path, dist_dir)
        validate_complete_release(complete)
        try:
            validate_complete_release(complete, require_cuda=True)
        except ValueError:
            pass
        else:
            raise AssertionError("已请求 CUDA 的完整发布应拒绝缺少 CUDA 归档")
        (dist_dir / "aoidos-sdk-ggml-cuda-linux-x64.tar.gz").write_bytes(b"optional-cuda-archive")
        complete_with_cuda, _ = build_manifest(upstream_path, dist_dir)
        validate_complete_release(complete_with_cuda, require_cuda=True)

        win_cuda = dist_dir / "aoidos-sdk-ggml-cuda-win-x64.zip"
        win_cuda.write_bytes(b"unsupported-cuda-archive")
        try:
            build_manifest(upstream_path, dist_dir)
        except ValueError as exc:
            assert "CUDA 归档仅支持 linux-x64" in str(exc)
        else:
            raise AssertionError("未拒绝 Windows CUDA 归档")
        win_cuda.unlink()

        # 同一平台的同一个包不得使用不同后缀重复入册。
        duplicate = dist_dir / "aoidos-sdk-media-linux-x64.tar.xz"
        duplicate.write_bytes(b"duplicate-media")
        try:
            build_manifest(upstream_path, dist_dir)
        except ValueError as exc:
            assert "重复的 SDK 包与平台" in str(exc)
        else:
            raise AssertionError("未拒绝重复的归档")
        duplicate.unlink()

        win_media = dist_dir / "aoidos-sdk-media-win-x64.zip"
        wrong_extension = win_media.with_suffix(".tar.gz")
        win_media.rename(wrong_extension)
        wrong_format, _ = build_manifest(upstream_path, dist_dir)
        try:
            validate_complete_release(wrong_format)
        except ValueError as exc:
            assert "必须使用 .zip" in str(exc)
        else:
            raise AssertionError("正式发布未拒绝 Windows tar.gz 归档")
        wrong_extension.rename(win_media)

        # 确认非法文件名会被拒绝
        (dist_dir / "aoidos-sdk-media-macos-x64.tar.gz").write_bytes(b"unsupported-target")
        try:
            build_manifest(upstream_path, dist_dir)
        except ValueError:
            pass
        else:
            raise AssertionError("未拒绝不支持的 macos-x64 产物文件名")

    print("generate-manifest.py 自测通过。")


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="生成 aoidos-sdk Release manifest.json 与 SHA256SUMS")
    parser.add_argument(
        "--upstream",
        type=Path,
        default=repo_root / "manifests" / "upstream.json",
        help="上游锁定清单路径",
    )
    parser.add_argument("--dist-dir", type=Path, help="包含产物归档的目录")
    parser.add_argument("--out-dir", type=Path, help="输出目录（默认与 --dist-dir 相同）")
    parser.add_argument("--self-test", action="store_true", help="运行内置确定性与校验和自测")
    parser.add_argument("--complete-release", action="store_true", help="校验正式发布包含目标矩阵的全部基础归档")
    parser.add_argument("--require-cuda", action="store_true", help="完整发布同时要求 Linux CUDA 插件")
    args = parser.parse_args()

    if args.self_test:
        run_self_test(args.upstream)
        return 0

    if not args.dist_dir:
        parser.error("未指定 --self-test 时必须提供 --dist-dir")

    if args.require_cuda and not args.complete_release:
        parser.error("--require-cuda 仅用于 --complete-release")

    out_dir = args.out_dir or args.dist_dir
    manifest, checksums = build_manifest(args.upstream, args.dist_dir)
    if args.complete_release:
        validate_complete_release(manifest, require_cuda=args.require_cuda)
    write_outputs(out_dir, manifest, checksums)
    print(f"已生成 {out_dir / 'manifest.json'} 与 {out_dir / 'SHA256SUMS'}（共 {len(checksums)} 项产物）。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
