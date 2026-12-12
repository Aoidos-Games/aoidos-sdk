#!/usr/bin/env python3
"""aoidos-sdk-ggml-<target> 与可选 aoidos-sdk-ggml-cuda-<target> 动态后端构建入口。

用法：
  uv run python scripts/build-ggml.py --target <linux-x64|macos-arm64|win-x64> [--cuda] [--dry-run]

说明：
  - 始终开启 GGML_BACKEND_DL=ON 与 GGML_CPU_ALL_VARIANTS=ON，动态加载后端插件避免破损驱动启动期崩溃。
  - Linux/Windows 默认启用 Vulkan（GGML_VULKAN=ON），macOS arm64 默认启用 Metal（GGML_METAL=ON）。
  - 传入 --cuda 时仅提取 CUDA 后端插件至独立产物包 aoidos-sdk-ggml-cuda-<target>（仅支持 linux-x64）。
"""

from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from _sdk_common import (
    MACOS_DEPLOYMENT_TARGET,
    SUPPORTED_TARGETS,
    copy_third_party_licenses,
    cpu_count,
    ensure_source_checkout,
    linux_cuda_runtime_dependencies,
    load_upstream_manifest,
    macos_build_environment,
    macos_cmake_flags,
    make_libs_relocatable,
    package_directory,
    repo_root,
    run_cmd,
    run_compliance_gate,
    select_gpu_backend,
    verify_dynamic_libs,
    verify_gpu_backend_artifact,
    write_cuda_runtime_note,
)


def build_ggml_cmake_flags(
    target: str,
    prefix_dir: Path,
    *,
    cuda: bool,
    require_gpu_backend: str | None = None,
) -> list[str]:
    """生成开启 GGML_BACKEND_DL 的 CMake 配置参数。"""
    flags = [
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_INSTALL_PREFIX={prefix_dir.as_posix()}",
        "-DBUILD_SHARED_LIBS=ON",
        "-DGGML_BACKEND_DL=ON",
        "-DGGML_CPU=ON",
        "-DGGML_CPU_ALL_VARIANTS=ON",
        "-DGGML_NATIVE=OFF",
        "-DGGML_CCACHE=OFF",
        "-DGGML_BUILD_TESTS=OFF",
        "-DGGML_BUILD_EXAMPLES=OFF",
        "-DLLAMA_BUILD_COMMON=OFF",
        "-DLLAMA_BUILD_TESTS=OFF",
        "-DLLAMA_BUILD_EXAMPLES=OFF",
        "-DLLAMA_BUILD_TOOLS=OFF",
        "-DLLAMA_BUILD_SERVER=OFF",
        "-DLLAMA_BUILD_APP=OFF",
        "-DLLAMA_BUILD_MTMD=OFF",
        "-DLLAMA_CURL=OFF",
    ]

    if cuda:
        if require_gpu_backend is not None:
            raise ValueError("--cuda 与 --require-gpu-backend 不能同时使用")
        if target != "linux-x64":
            raise ValueError("CUDA 后端构建仅支持 linux-x64")
        flags.extend(
            [
                "-DGGML_CUDA=ON",
                "-DGGML_VULKAN=OFF",
                "-DGGML_METAL=OFF",
            ]
        )
    elif target == "macos-arm64":
        backend = select_gpu_backend(target, require_gpu_backend)
        flags.extend(
            [
                f"-DGGML_METAL={'ON' if backend == 'metal' else 'OFF'}",
                "-DGGML_VULKAN=OFF",
                "-DGGML_CUDA=OFF",
                "-DCMAKE_INSTALL_RPATH=@loader_path",
            ]
        )
        flags.extend(macos_cmake_flags(target, metal=backend == "metal"))
    else:
        backend = select_gpu_backend(target, require_gpu_backend)
        enable_vulkan = backend == "vulkan" or target == "linux-x64"
        flags.extend(
            [
                f"-DGGML_VULKAN={'ON' if enable_vulkan else 'OFF'}",
                "-DGGML_METAL=OFF",
                "-DGGML_CUDA=OFF",
            ]
        )
        if target == "linux-x64":
            flags.append("-DCMAKE_INSTALL_RPATH=$ORIGIN")
        elif target == "win-x64":
            # llama.cpp 的 GGML_CPU_ALL_VARIANTS 在 MSVC 分支仅传 /arch:AVX2 而不传 -mavxvnni，
            # clang-cl 会拒绝 alderlake 的 avxvnni 内联指令，因此 Windows ggml 显式使用原生 cl.exe（同为 MSVC ABI）
            flags.extend(["-DCMAKE_C_COMPILER=cl", "-DCMAKE_CXX_COMPILER=cl"])

    return flags


def stage_ggml_artifacts(prefix_dir: Path, stage_dir: Path, *, cuda: bool) -> None:
    """按包职责筛选动态库与头文件进入待打包目录。"""
    if stage_dir.exists():
        shutil.rmtree(stage_dir)
    lib_out = stage_dir / "lib"
    lib_out.mkdir(parents=True, exist_ok=True)

    # 收集 lib/ 与 bin/ 下的动态库
    candidates: list[Path] = []
    for sub in ("lib", "lib64", "bin"):
        sub_dir = prefix_dir / sub
        if sub_dir.is_dir():
            candidates.extend(
                path
                for path in sorted(sub_dir.rglob("*"))
                if path.is_file()
                and any(path.name.endswith(ext) or ".so." in path.name for ext in (".so", ".dylib", ".dll", ".lib"))
            )

    matched = 0
    for file_path in candidates:
        lower = file_path.name.lower()
        if "ggml" not in lower:
            continue
        is_cuda_lib = "ggml-cuda" in lower
        if cuda and not is_cuda_lib:
            continue
        if not cuda and is_cuda_lib:
            continue
        shutil.copy2(file_path, lib_out / file_path.name, follow_symlinks=False)
        matched += 1

    if not cuda and (prefix_dir / "include").is_dir():
        shutil.copytree(prefix_dir / "include", stage_dir / "include")

    if matched == 0:
        raise RuntimeError(f"在 {prefix_dir} 中未找到符合条件（cuda={cuda}）的 ggml 动态库")


def main() -> int:
    root = repo_root()
    parser = argparse.ArgumentParser(description="构建 aoidos-sdk-ggml[-cuda]-<target> 动态后端包")
    parser.add_argument(
        "--target",
        required=True,
        choices=SUPPORTED_TARGETS,
        help="目标平台（仅支持 linux-x64、macos-arm64、win-x64）",
    )
    parser.add_argument(
        "--cuda",
        action="store_true",
        help="在 linux-x64 构建独立可选的 CUDA 后端插件包",
    )
    parser.add_argument(
        "--require-gpu-backend",
        choices=("vulkan", "metal"),
        help="要求将指定 GPU 后端编译并包含在产物包中",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅打印锁定版本与 CMake 配置参数，不执行下载与编译",
    )
    args = parser.parse_args()
    if args.cuda and args.target != "linux-x64":
        parser.error("--cuda 仅支持 linux-x64")

    manifest = load_upstream_manifest(root)
    llama_info = manifest["components"]["llama.cpp"]
    package_name = "ggml-cuda" if args.cuda else "ggml"

    build_root = root / "build" / f"{package_name}-{args.target}"
    prefix_dir = build_root / "prefix"
    stage_dir = build_root / "stage"
    cache_dir = root / ".cache"
    dist_dir = root / "dist"

    cmake_flags = build_ggml_cmake_flags(
        args.target,
        prefix_dir,
        cuda=args.cuda,
        require_gpu_backend=args.require_gpu_backend,
    )
    print(f"[aoidos-sdk] package={package_name} target={args.target}")
    if args.target == "macos-arm64":
        print(f"[aoidos-sdk] macOS deployment baseline: {MACOS_DEPLOYMENT_TARGET}")
    print(f"[aoidos-sdk] pinned ref: llama.cpp(ggml)={llama_info['ref']}")
    print("[aoidos-sdk] cmake flags:")
    for flag in cmake_flags:
        print(f"  {flag}")

    if args.dry_run:
        print("[aoidos-sdk] --dry-run 完成（未执行下载与编译）。")
        return 0

    run_compliance_gate(root)
    llama_src = ensure_source_checkout("llama.cpp", llama_info, cache_dir)
    if not (llama_src / "CMakeLists.txt").is_file():
        raise FileNotFoundError(f"未在 llama.cpp 源码中找到 CMakeLists.txt: {llama_src}")

    cmake_build_dir = build_root / "cmake-build"
    if cmake_build_dir.exists():
        shutil.rmtree(cmake_build_dir)

    ggml_env = os.environ.copy()
    ggml_env = macos_build_environment(args.target, ggml_env)
    if args.target == "win-x64":
        ggml_env.pop("CC", None)
        ggml_env.pop("CXX", None)
        ggml_env.pop("CL", None)

    run_cmd(
        [
            "cmake",
            "-S",
            str(llama_src),
            "-B",
            str(cmake_build_dir),
            "-G",
            "Ninja",
            *cmake_flags,
        ],
        env=ggml_env,
    )
    run_cmd(
        ["cmake", "--build", str(cmake_build_dir), "--config", "Release", "--parallel", str(cpu_count())],
        env=ggml_env,
    )
    run_cmd(["cmake", "--install", str(cmake_build_dir), "--config", "Release"], env=ggml_env)

    stage_ggml_artifacts(prefix_dir, stage_dir, cuda=args.cuda)
    if args.require_gpu_backend is not None:
        verify_gpu_backend_artifact(stage_dir, args.target, args.require_gpu_backend)
    if args.cuda:
        plugins = sorted(stage_dir.rglob("*ggml-cuda*.so*"))
        if not plugins:
            raise RuntimeError(f"CUDA 构建产物中未找到 ggml-cuda 插件: {stage_dir}")
        dependencies = linux_cuda_runtime_dependencies(plugins[0])
        write_cuda_runtime_note(stage_dir, dependencies)
    make_libs_relocatable(stage_dir / "lib", args.target, build_root)
    verify_dynamic_libs(stage_dir / "lib", args.target, build_root)
    copy_third_party_licenses(stage_dir, {"llama.cpp": llama_src}, root)

    archive = package_directory(stage_dir, dist_dir, package_name, args.target)
    print(f"[aoidos-sdk] 已生成 ggml 产物包: {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
