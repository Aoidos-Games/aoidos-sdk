#!/usr/bin/env python3
"""aoidos-asr-worker 与 aoidos-llm-worker 跨平台构建、IPC 冒烟测试与打包脚本。

用法：
  uv run python scripts/build-workers.py --target <linux-x64|macos-arm64|win-x64> \
      [--worker asr|llm|all] [--with-upstream] [--dry-run]

说明：
  - 默认以独立协议模式构建（不拉取 whisper.cpp/llama.cpp），便于快速验证 C++20 编译与二进制帧 IPC。
  - 传入 --with-upstream 时自动按 manifests/upstream.json 克隆 whisper.cpp / llama.cpp 并启用 GGML_BACKEND_DL。
  - 每次构建完成后自动运行 --version、--self-test 与真实子进程 stdin/stdout 二进制帧 IPC 往返验证。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from urllib.request import urlopen

from _sdk_common import (
    MACOS_DEPLOYMENT_TARGET,
    SUPPORTED_TARGETS,
    copy_third_party_licenses,
    cpu_count,
    ensure_source_checkout,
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
)

FRAME_CONTROL_HELLO = 0x01
FRAME_PING = 0x02
FRAME_PONG = 0x03
FRAME_SHUTDOWN = 0x05
FRAME_AUDIO_PCM_CHUNK = 0x10
FRAME_TRANSLATE_BATCH = 0x20
FRAME_ERROR = 0xFF


def encode_frame(frame_type: int, payload: bytes) -> bytes:
    """按 [u32_le payload_len][u8 frame_type][payload] 编码单个二进制帧。"""
    return struct.pack("<IB", len(payload), frame_type) + payload


def decode_frames(raw: bytes) -> list[tuple[int, bytes]]:
    """从连续字节流解码全部二进制帧。"""
    frames: list[tuple[int, bytes]] = []
    offset = 0
    while offset < len(raw):
        if offset + 5 > len(raw):
            raise ValueError("stdout 二进制帧头不完整")
        length, frame_type = struct.unpack_from("<IB", raw, offset)
        offset += 5
        if offset + length > len(raw):
            raise ValueError("stdout 二进制帧载荷被截断")
        frames.append((frame_type, raw[offset : offset + length]))
        offset += length
    return frames


def smoke_test_asr_vad_modes(binary_path: Path, *, with_upstream: bool) -> None:
    """验证 ASR VAD 环境变量默认值、显式开关与非法值错误。"""
    for mode, expected in ((None, True), ("on", True), ("off", False)):
        env = os.environ.copy()
        if mode is None:
            env.pop("AOIDOS_ASR_VAD_MODE", None)
            label = "default"
        else:
            env["AOIDOS_ASR_VAD_MODE"] = mode
            label = mode

        command = [str(binary_path)]
        # 打包 Silero 之前验证关闭 VAD 时仍可启动已配置模型的识别进程。
        model_configured = mode == "off" and with_upstream
        if model_configured:
            command.extend(("--model", "unused-model-for-handshake.bin", "--cpu"))
        proc = subprocess.run(
            command,
            input=encode_frame(FRAME_CONTROL_HELLO, b"") + encode_frame(FRAME_SHUTDOWN, b""),
            capture_output=True,
            check=True,
            env=env,
            timeout=10,
        )
        replies = decode_frames(proc.stdout)
        if len(replies) != 1 or replies[0][0] != FRAME_CONTROL_HELLO:
            raise RuntimeError(f"{binary_path.name} VAD={label} ControlHello 响应异常: {replies}")
        hello = json.loads(replies[0][1].decode("utf-8"))
        if hello.get("vad_enabled") is not expected:
            raise RuntimeError(f"{binary_path.name} VAD={label} 期望 vad_enabled={expected}: {hello}")
        if hello.get("inference") is not model_configured:
            raise RuntimeError(f"{binary_path.name} VAD={label} 期望 inference={model_configured}: {hello}")

    env = os.environ.copy()
    env["AOIDOS_ASR_VAD_MODE"] = "invalid"
    proc = subprocess.run(
        [str(binary_path)],
        input=b"",
        capture_output=True,
        env=env,
        timeout=10,
    )
    if proc.returncode != 2 or proc.stdout:
        raise RuntimeError(f"{binary_path.name} 非法 AOIDOS_ASR_VAD_MODE 应以状态码 2 退出且不输出 stdout")
    stderr_lines = [line for line in proc.stderr.decode("utf-8").splitlines() if line.strip()]
    try:
        events = [json.loads(line) for line in stderr_lines]
    except json.JSONDecodeError as error:
        raise RuntimeError(f"{binary_path.name} 非法 VAD 模式错误日志不是 JSONL") from error
    if not any(
        event.get("event") == "environment" and event.get("message") == "AOIDOS_ASR_VAD_MODE must be 'on' or 'off'"
        for event in events
    ):
        raise RuntimeError(f"{binary_path.name} 非法 VAD 模式缺少预期环境错误日志: {events}")

    print(f"[aoidos-sdk] {binary_path.name} AOIDOS_ASR_VAD_MODE 默认/on/off/非法值冒烟验证通过。")


def smoke_test_worker(
    binary_path: Path, worker_kind: str, sdk_version: str, abi_major: int, *, with_upstream: bool
) -> None:
    """对编译好的 Worker 可执行文件执行 --version、--self-test 与真实 IPC 帧往返验证。"""
    version_out = subprocess.check_output([str(binary_path), "--version"], text=True).strip()
    print(f"[aoidos-sdk] {binary_path.name} --version => {version_out}")
    expected_prefix = f"{binary_path.stem} {sdk_version} "
    if not version_out.startswith(expected_prefix):
        raise RuntimeError(f"{binary_path.name} --version 未声明 SDK 版本 {sdk_version}: {version_out}")
    if f"abi_major={abi_major}" not in version_out:
        raise RuntimeError(f"{binary_path.name} --version 未声明 abi_major={abi_major}")

    subprocess.run([str(binary_path), "--self-test"], check=True)

    # 构造 stdin 二进制帧序列：ControlHello + Ping + (业务帧) + Shutdown
    business_req = (
        encode_frame(FRAME_AUDIO_PCM_CHUNK, b"\x00\x00\x80\x3f" * 4)
        if worker_kind == "asr"
        else encode_frame(FRAME_TRANSLATE_BATCH, b'{"lines":["hello"]}')
    )
    stdin_bytes = (
        encode_frame(FRAME_CONTROL_HELLO, b"")
        + encode_frame(FRAME_PING, b"heartbeat")
        + business_req
        + encode_frame(FRAME_SHUTDOWN, b"")
    )

    env = os.environ.copy()
    env.pop("AOIDOS_ASR_VAD_MODE", None)
    proc = subprocess.run(
        [str(binary_path)],
        input=stdin_bytes,
        capture_output=True,
        check=True,
        env=env,
    )
    replies = decode_frames(proc.stdout)
    if len(replies) != 3:
        raise RuntimeError(f"{binary_path.name} 预期返回 3 帧，实际返回 {len(replies)} 帧")

    hello_type, hello_payload = replies[0]
    ping_type, ping_payload = replies[1]
    biz_type, biz_payload = replies[2]

    assert hello_type == FRAME_CONTROL_HELLO, f"ControlHello 响应类型异常: {hello_type}"
    hello_json = json.loads(hello_payload.decode("utf-8"))
    assert hello_json.get("version") == sdk_version, f"ControlHello SDK version 异常: {hello_json}"
    assert hello_json["abi_major"] == abi_major, f"ControlHello abi_major 异常: {hello_json}"
    assert type(hello_json.get("inference")) is bool, f"ControlHello inference 必须是布尔值: {hello_json}"
    assert hello_json["inference"] is False, f"未配置模型时 inference 必须为 false: {hello_json}"

    assert ping_type == FRAME_PONG and ping_payload == b"heartbeat", "Ping/Pong 往返校验失败"

    assert biz_type == FRAME_ERROR and biz_payload, f"缺少模型时应返回业务错误: {biz_type}"

    # 校验 stderr 每一行均为合法 JSON Lines
    stderr_lines = [line for line in proc.stderr.decode("utf-8").splitlines() if line.strip()]
    assert stderr_lines, f"{binary_path.name} stderr 未输出 JSONL 生命周期日志"
    for line in stderr_lines:
        parsed = json.loads(line)
        assert "worker" in parsed and "event" in parsed

    if worker_kind == "asr":
        smoke_test_asr_vad_modes(binary_path, with_upstream=with_upstream)

    if sys.platform == "win32" and with_upstream:
        # 通过 Unicode CRT 命令行参数传入不存在的模型，验证 Worker 收到并保留完整 UTF-8 路径。
        unicode_model = str(binary_path.parent / "模型路径回归" / "missing-model.gguf")
        args = [str(binary_path), "--model", unicode_model]
        if worker_kind == "asr":
            args.extend(("--cpu",))
            env = os.environ.copy()
            env["AOIDOS_ASR_VAD_MODE"] = "off"
            request = encode_frame(FRAME_AUDIO_PCM_CHUNK, b"\x00\x00\x80\x3f")
        else:
            args.extend(("--gpu-layers", "0"))
            env = os.environ.copy()
            request = encode_frame(FRAME_TRANSLATE_BATCH, b'{"lines":["hello"]}')
        proc = subprocess.run(
            args,
            input=request + encode_frame(FRAME_SHUTDOWN, b""),
            capture_output=True,
            env=env,
            timeout=30,
        )
        errors = []
        for kind, payload in decode_frames(proc.stdout):
            if kind != FRAME_ERROR:
                continue
            decoded = payload.decode("utf-8")
            errors.append(json.loads(decoded)["error"] if worker_kind == "llm" else decoded)
        if proc.returncode != 0 or not any(unicode_model in error for error in errors):
            raise RuntimeError(
                f"{binary_path.name} 未完整保留 Windows Unicode 模型路径: returncode={proc.returncode}, errors={errors}"
            )
        print(f"[aoidos-sdk] {binary_path.name} Windows Unicode 模型路径冒烟验证通过。")

    print(f"[aoidos-sdk] {binary_path.name} 二进制帧 IPC 与 stderr JSONL 冒烟验证通过。")


def compile_worker_binary(
    root: Path,
    worker_kind: str,
    target: str,
    stage_dir: Path,
    *,
    with_upstream: bool,
    upstream_src: Path | None,
    gpu_backend: str | None,
    sdk_version: str,
) -> Path:
    """优先使用 CMake+Ninja 构建；在无 CMake 的独立本地环境下支持 g++/clang++ 直接编译。"""
    worker_dir = root / "workers" / f"{worker_kind}-worker"
    bin_name = f"aoidos-{worker_kind}-worker" + (".exe" if target == "win-x64" else "")
    build_dir = root / "build" / f"{worker_kind}-worker-{target}"

    if build_dir.exists():
        shutil.rmtree(build_dir)
    if stage_dir.exists():
        shutil.rmtree(stage_dir)

    build_env = macos_build_environment(target, os.environ.copy())
    cmake = shutil.which("cmake")
    if cmake and (with_upstream or shutil.which("ninja") or target == "win-x64"):
        cmake_args = [
            cmake,
            "-S",
            str(worker_dir),
            "-B",
            str(build_dir),
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DCMAKE_INSTALL_PREFIX={stage_dir.as_posix()}",
            "-DCMAKE_INSTALL_LIBDIR=lib",
        ]
        cmake_args.extend(macos_cmake_flags(target, metal=with_upstream and gpu_backend == "metal"))
        # Windows 上仅当 cl.exe 已在 PATH 中时使用 Ninja，否则交由 Visual Studio 多配置生成器自动探测 MSVC
        if shutil.which("ninja") and (target != "win-x64" or shutil.which("cl")):
            cmake_args.extend(["-G", "Ninja"])
        if with_upstream and upstream_src is not None:
            cmake_args.extend(
                [
                    f"-DGGML_VULKAN={'ON' if gpu_backend == 'vulkan' else 'OFF'}",
                    f"-DGGML_METAL={'ON' if gpu_backend == 'metal' else 'OFF'}",
                ]
            )
            if target == "win-x64":
                cmake_args.extend(["-DCMAKE_C_COMPILER=cl", "-DCMAKE_CXX_COMPILER=cl"])
            if worker_kind == "asr":
                cmake_args.extend(["-DAOIDOS_ENABLE_WHISPER=ON", f"-DWHISPER_SRC_DIR={upstream_src.as_posix()}"])
            else:
                cmake_args.extend(["-DAOIDOS_ENABLE_LLAMA=ON", f"-DLLAMA_SRC_DIR={upstream_src.as_posix()}"])
        run_cmd(cmake_args, env=build_env)
        run_cmd(
            [
                cmake,
                "--build",
                str(build_dir),
                "--config",
                "Release",
                "--parallel",
                os.environ.get("CMAKE_BUILD_PARALLEL_LEVEL", str(cpu_count())),
            ],
            env=build_env,
        )
        run_cmd([cmake, "--install", str(build_dir), "--config", "Release"], env=build_env)
        return stage_dir / "bin" / bin_name

    if with_upstream:
        raise RuntimeError("启用 --with-upstream 时必须安装 cmake")

    # 轻量本地回退：直接用系统 C++20 编译器编译独立模式可执行文件
    cxx_candidates = ("clang++", "g++") if target == "macos-arm64" else ("g++", "clang++")
    cxx = next((shutil.which(candidate) for candidate in cxx_candidates if shutil.which(candidate)), None)
    if not cxx:
        raise RuntimeError("未找到 cmake、g++ 或 clang++，无法编译 Worker")

    out_bin = stage_dir / "bin" / bin_name
    out_bin.parent.mkdir(parents=True, exist_ok=True)
    compiler_args = [
        cxx,
        "-std=c++20",
        "-O2",
        "-Wall",
        "-Wextra",
        "-Werror",
        f"-I{(root / 'workers' / 'common').as_posix()}",
        f'-DAOIDOS_SDK_VERSION="{sdk_version}"',
        str(worker_dir / "src" / "main.cpp"),
    ]
    if target == "macos-arm64":
        compiler_args.extend(["-arch", "arm64", f"-mmacosx-version-min={MACOS_DEPLOYMENT_TARGET}"])
    compiler_args.extend(["-o", str(out_bin)])
    run_cmd(compiler_args, env=build_env)
    return out_bin


def stage_vad_model(stage_dir: Path, cache_dir: Path, component: dict) -> None:
    """校验锁定的 GGML Silero 权重并放入 Worker 模型目录。"""
    model_name = "ggml-silero-v6.2.0.bin"
    expected = component["asset_sha256"]
    path = cache_dir / model_name
    if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        with urlopen(component["asset_url"], timeout=60) as response:
            data = response.read(4 * 1024 * 1024)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError(f"{model_name} SHA-256 校验失败")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    model_dir = stage_dir / "models"
    model_dir.mkdir()
    shutil.copy2(path, model_dir / model_name)


def main() -> int:
    root = repo_root()
    parser = argparse.ArgumentParser(description="构建并验证 aoidos-asr-worker 与 aoidos-llm-worker")
    parser.add_argument("--target", required=True, choices=SUPPORTED_TARGETS, help="目标平台")
    parser.add_argument("--worker", default="all", choices=("asr", "llm", "all"), help="要构建的 Worker")
    parser.add_argument("--with-upstream", action="store_true", help="克隆并链接上游 whisper.cpp / llama.cpp")
    parser.add_argument(
        "--require-gpu-backend",
        choices=("vulkan", "metal"),
        help="要求将指定 GPU 后端编译并包含在 Worker 产物包中",
    )
    parser.add_argument("--dry-run", action="store_true", help="仅打印构建计划，不执行编译")
    args = parser.parse_args()

    if args.require_gpu_backend is not None and not args.with_upstream:
        parser.error("--require-gpu-backend 需要同时指定 --with-upstream")
    try:
        gpu_backend = select_gpu_backend(args.target, args.require_gpu_backend) if args.with_upstream else None
    except (RuntimeError, ValueError) as error:
        parser.error(str(error))

    manifest = load_upstream_manifest(root)
    sdk_version = manifest["sdk_version"]
    abi_major = manifest["abi_major"]
    components = manifest["components"]
    workers = ["asr", "llm"] if args.worker == "all" else [args.worker]

    for kind in workers:
        upstream_key = "whisper.cpp" if kind == "asr" else "llama.cpp"
        print(
            f"[aoidos-sdk] worker=aoidos-{kind}-worker target={args.target} "
            f"with_upstream={args.with_upstream} gpu_backend={gpu_backend or 'CPU-only'} "
            f"pinned_{upstream_key}={components[upstream_key]['ref']}"
        )

    if args.target == "macos-arm64":
        print(f"[aoidos-sdk] macOS deployment baseline: {MACOS_DEPLOYMENT_TARGET}")

    if args.dry_run:
        print("[aoidos-sdk] --dry-run 完成（未执行编译）。")
        return 0

    run_compliance_gate(root)
    cache_dir = root / ".cache"
    dist_dir = root / "dist"

    for kind in workers:
        upstream_key = "whisper.cpp" if kind == "asr" else "llama.cpp"
        upstream_src = (
            ensure_source_checkout(upstream_key, components[upstream_key], cache_dir) if args.with_upstream else None
        )
        stage_dir = root / "build" / f"{kind}-worker-stage-{args.target}"
        binary_path = compile_worker_binary(
            root,
            kind,
            args.target,
            stage_dir,
            with_upstream=args.with_upstream,
            upstream_src=upstream_src,
            gpu_backend=gpu_backend,
            sdk_version=sdk_version,
        )
        if gpu_backend is not None:
            verify_gpu_backend_artifact(stage_dir, args.target, gpu_backend)
        lib_dir = stage_dir / ("bin" if args.target == "win-x64" else "lib")
        make_libs_relocatable(lib_dir, args.target, root / "build")
        if args.target != "win-x64":
            make_libs_relocatable(stage_dir / "bin", args.target, root / "build", worker_modules=True)
            verify_dynamic_libs(stage_dir / "bin", args.target, root / "build")
        smoke_test_worker(binary_path, kind, sdk_version, abi_major, with_upstream=args.with_upstream)
        verify_dynamic_libs(lib_dir, args.target, root / "build")

        license_sources = {upstream_key: upstream_src} if upstream_src is not None else {}
        if kind == "asr" and args.with_upstream:
            stage_vad_model(stage_dir, cache_dir, components["silero-vad"])
            license_sources["silero-vad"] = ensure_source_checkout("silero-vad", components["silero-vad"], cache_dir)
        copy_third_party_licenses(stage_dir, license_sources, root)
        archive = package_directory(stage_dir, dist_dir, f"{kind}-worker", args.target)
        print(f"[aoidos-sdk] 已生成 Worker 产物包: {archive}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
