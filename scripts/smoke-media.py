#!/usr/bin/env python3
"""从解包后的 SDK 载入稳定 C ABI，验证 8/10 位 AV1 解码和 Seek。"""

from __future__ import annotations

import argparse
import ctypes
import os
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from contextlib import nullcontext
from pathlib import Path

from _sdk_common import SUPPORTED_TARGETS, repo_root


class VideoFrame(ctypes.Structure):
    _fields_ = [
        ("pts_us", ctypes.c_int64),
        ("width", ctypes.c_uint32),
        ("height", ctypes.c_uint32),
        ("stride", ctypes.c_uint32),
        ("rgba_data", ctypes.POINTER(ctypes.c_uint8)),
        ("rgba_len", ctypes.c_size_t),
    ]


def verify_fixture(bridge: ctypes.CDLL, file: Path) -> None:
    decoder = ctypes.c_void_p()
    rc = bridge.aoidos_decoder_open(os.fsencode(file), 0, ctypes.byref(decoder))
    if rc != 0 or not decoder:
        raise RuntimeError(f"{file.name} 打开失败: {rc}")

    def decode(expected_pts: list[int]) -> None:
        for pts in expected_pts:
            frame = VideoFrame()
            rc = bridge.aoidos_decoder_next_video(decoder, ctypes.byref(frame))
            if rc != 1:
                raise RuntimeError(f"{file.name} 在 {pts} µs 未解出视频帧: {rc}")
            try:
                if (frame.width, frame.height, frame.stride, frame.rgba_len) != (64, 48, 256, 12288):
                    raise RuntimeError(f"{file.name} 的帧未按 64×48 RGBA8 ABI 输出")
                if not frame.rgba_data or not any(ctypes.string_at(frame.rgba_data, frame.rgba_len)[0::4]):
                    raise RuntimeError(f"{file.name} 的红色分量为空")
                if frame.pts_us != pts:
                    raise RuntimeError(f"{file.name} 期望 PTS {pts} µs，实际为 {frame.pts_us} µs")
            finally:
                bridge.aoidos_video_frame_free(ctypes.byref(frame))
        rc = bridge.aoidos_decoder_next_video(decoder, ctypes.byref(VideoFrame()))
        if rc != 0:
            raise RuntimeError(f"{file.name} 尾帧后应到达 EOF，实际返回 {rc}")

    try:
        decode(list(range(0, 2_000_000, 250_000)))
        rc = bridge.aoidos_decoder_seek(decoder, 1_000_000)
        if rc != 0:
            raise RuntimeError(f"{file.name} Seek 失败: {rc}")
        decode(list(range(1_000_000, 2_000_000, 250_000)))
    finally:
        bridge.aoidos_decoder_close(decoder)
    print(f"[aoidos-sdk] {file.name} AV1 软件解码、尾帧 EOF 与 Seek 通过")


def verify_media_runtime(prefix: Path, target: str) -> None:
    bridge_path = (
        prefix
        / {
            "linux-x64": "lib/libaoidos_ffmpeg_bridge.so",
            "macos-arm64": "lib/libaoidos_ffmpeg_bridge.dylib",
            "win-x64": "bin/aoidos_ffmpeg_bridge.dll",
        }[target]
    )
    with os.add_dll_directory(bridge_path.parent) if sys.platform == "win32" else nullcontext():
        bridge = ctypes.CDLL(str(bridge_path.resolve()))
        bridge.aoidos_ffmpeg_verify_lgpl.argtypes = []
        bridge.aoidos_ffmpeg_verify_lgpl.restype = ctypes.c_int32
        bridge.aoidos_decoder_open.argtypes = [ctypes.c_char_p, ctypes.c_int32, ctypes.POINTER(ctypes.c_void_p)]
        bridge.aoidos_decoder_open.restype = ctypes.c_int32
        bridge.aoidos_decoder_next_video.argtypes = [ctypes.c_void_p, ctypes.POINTER(VideoFrame)]
        bridge.aoidos_decoder_next_video.restype = ctypes.c_int32
        bridge.aoidos_decoder_seek.argtypes = [ctypes.c_void_p, ctypes.c_int64]
        bridge.aoidos_decoder_seek.restype = ctypes.c_int32
        bridge.aoidos_video_frame_free.argtypes = [ctypes.POINTER(VideoFrame)]
        bridge.aoidos_video_frame_free.restype = None
        bridge.aoidos_decoder_close.argtypes = [ctypes.c_void_p]
        bridge.aoidos_decoder_close.restype = None

        if bridge.aoidos_ffmpeg_verify_lgpl() != 0:
            raise RuntimeError("归档内 FFmpeg 的 LGPL 自检失败")
        fixture_dir = repo_root() / "media-bridge" / "tests" / "fixtures"
        for name in ("av1-8bit.mp4", "av1-10bit.mkv"):
            verify_fixture(bridge, fixture_dir / name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target", required=True, choices=SUPPORTED_TARGETS)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--archive", type=Path)
    source.add_argument("--prefix", type=Path)
    args = parser.parse_args()
    if args.prefix is not None:
        verify_media_runtime(args.prefix, args.target)
        return 0

    # 在子进程加载动态库，限制卡死时间并让 Windows 在清理归档前释放 DLL。
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        if args.target == "win-x64":
            with zipfile.ZipFile(args.archive) as archive:
                archive.extractall(root)
        else:
            with tarfile.open(args.archive, "r:*") as archive:
                archive.extractall(root, filter="data")
        prefix = root / f"aoidos-sdk-media-{args.target}"
        env = os.environ.copy()
        for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH", "DYLD_FALLBACK_LIBRARY_PATH"):
            env.pop(key, None)
        subprocess.run(
            [sys.executable, __file__, "--target", args.target, "--prefix", str(prefix)],
            check=True,
            env=env,
            timeout=30,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
