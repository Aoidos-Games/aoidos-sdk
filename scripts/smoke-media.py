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


class AudioChunk(ctypes.Structure):
    _fields_ = [
        ("pts_us", ctypes.c_int64),
        ("sample_rate", ctypes.c_uint32),
        ("channels", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16),
        ("samples", ctypes.POINTER(ctypes.c_float)),
        ("sample_count", ctypes.c_size_t),
    ]


class MediaInfo(ctypes.Structure):
    _fields_ = [
        ("duration_us", ctypes.c_int64),
        ("video_width", ctypes.c_uint32),
        ("video_height", ctypes.c_uint32),
        ("video_stream_index", ctypes.c_int32),
        ("audio_sample_rate", ctypes.c_uint32),
        ("audio_channels", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16),
        ("audio_stream_index", ctypes.c_int32),
        ("video_codec", ctypes.c_char * 32),
        ("audio_codec", ctypes.c_char * 32),
    ]


def open_decoder(bridge: ctypes.CDLL, file: Path) -> ctypes.c_void_p:
    decoder = ctypes.c_void_p()
    rc = bridge.aoidos_decoder_open(os.fsencode(file), 0, ctypes.byref(decoder))
    if rc != 0 or not decoder:
        raise RuntimeError(f"{file.name} 打开失败: {rc}")
    return decoder


def verify_fixture(bridge: ctypes.CDLL, file: Path) -> None:
    decoder = open_decoder(bridge, file)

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


def verify_offset_timeline(bridge: ctypes.CDLL, file: Path) -> None:
    decoder = open_decoder(bridge, file)
    try:
        info = MediaInfo()
        rc = bridge.aoidos_decoder_get_info(decoder, ctypes.byref(info))
        if rc != 0 or not 3_000_000 <= info.duration_us <= 3_100_000:
            raise RuntimeError(f"{file.name} 容器时长 API 非预期: {rc}, {info.duration_us} µs")

        first_audio = AudioChunk()
        rc = bridge.aoidos_decoder_next_audio(decoder, ctypes.byref(first_audio))
        if rc != 1:
            raise RuntimeError(f"{file.name} 未解出首个音频块: {rc}")
        try:
            if abs(first_audio.pts_us) > 50_000:
                raise RuntimeError(f"{file.name} 音频时间线未从共同起点归零: {first_audio.pts_us} µs")
        finally:
            bridge.aoidos_audio_chunk_free(ctypes.byref(first_audio))

        first_video = VideoFrame()
        rc = bridge.aoidos_decoder_next_video(decoder, ctypes.byref(first_video))
        if rc != 1:
            raise RuntimeError(f"{file.name} 未解出首个视频帧: {rc}")
        try:
            if not 0 <= first_video.pts_us <= 50_000:
                raise RuntimeError(f"{file.name} 视频未使用音频共同起点: {first_video.pts_us} µs")
        finally:
            bridge.aoidos_video_frame_free(ctypes.byref(first_video))

        rc = bridge.aoidos_decoder_seek(decoder, 1_000_000)
        if rc != 0:
            raise RuntimeError(f"{file.name} Seek 1 秒失败: {rc}")
        frame = VideoFrame()
        rc = bridge.aoidos_decoder_next_video(decoder, ctypes.byref(frame))
        if rc != 1:
            raise RuntimeError(f"{file.name} Seek 后未解出视频帧: {rc}")
        try:
            if not 900_000 <= frame.pts_us <= 1_300_000:
                raise RuntimeError(f"{file.name} Seek 1 秒返回错误时间线帧: {frame.pts_us} µs")
        finally:
            bridge.aoidos_video_frame_free(ctypes.byref(frame))
    finally:
        bridge.aoidos_decoder_close(decoder)
    print(f"[aoidos-sdk] {file.name} A/V 共同起点、格式时长与偏移 PTS Seek 通过")


def verify_independent_cursors(bridge: ctypes.CDLL, file: Path) -> None:
    audio_only = open_decoder(bridge, file)
    try:
        expected_audio_chunks, expected_audio_samples = drain_audio_from(bridge, audio_only, file)
    finally:
        bridge.aoidos_decoder_close(audio_only)
    video_only = open_decoder(bridge, file)
    try:
        expected_video_frames = drain_video_from(bridge, video_only, file)
    finally:
        bridge.aoidos_decoder_close(video_only)
    if expected_video_frames != 800 or expected_audio_chunks != 1501:
        raise RuntimeError(
            f"{file.name} 单轨基准不符合合成片源: {expected_video_frames} 帧、{expected_audio_chunks} 个 AAC 帧"
        )

    video_first = open_decoder(bridge, file)
    try:
        video_frames = drain_video_from(bridge, video_first, file)
        audio_chunks, audio_samples = drain_audio_from(bridge, video_first, file)
    finally:
        bridge.aoidos_decoder_close(video_first)
    audio_first = open_decoder(bridge, file)
    try:
        audio_chunks_after_video, audio_samples_after_video = drain_audio_from(bridge, audio_first, file)
        video_frames_after_audio = drain_video_from(bridge, audio_first, file)
    finally:
        bridge.aoidos_decoder_close(audio_first)
    if (
        video_frames != expected_video_frames
        or audio_chunks != expected_audio_chunks
        or audio_samples != expected_audio_samples
        or audio_chunks_after_video != expected_audio_chunks
        or audio_samples_after_video != expected_audio_samples
        or video_frames_after_audio != expected_video_frames
    ):
        raise RuntimeError(
            f"{file.name} 交错拉取与单轨读取不一致: "
            f"视频优先 {video_frames} 帧、{audio_chunks}/{audio_samples}; "
            f"音频优先 {audio_chunks_after_video}/{audio_samples_after_video}、{video_frames_after_audio} 帧; "
            f"参考 {expected_video_frames} 帧、{expected_audio_chunks}/{expected_audio_samples}"
        )
    print(f"[aoidos-sdk] {file.name} 独立音视频游标及延迟帧尾部 drain 通过")


def drain_video_from(bridge: ctypes.CDLL, decoder: ctypes.c_void_p, file: Path) -> int:
    count = 0
    while True:
        frame = VideoFrame()
        rc = bridge.aoidos_decoder_next_video(decoder, ctypes.byref(frame))
        if rc == 0:
            return count
        if rc < 0:
            raise RuntimeError(f"{file.name} 视频解码失败: {rc}")
        count += 1
        bridge.aoidos_video_frame_free(ctypes.byref(frame))


def drain_audio_from(bridge: ctypes.CDLL, decoder: ctypes.c_void_p, file: Path) -> tuple[int, int]:
    chunks = 0
    sample_frames = 0
    while True:
        chunk = AudioChunk()
        rc = bridge.aoidos_decoder_next_audio(decoder, ctypes.byref(chunk))
        if rc == 0:
            return chunks, sample_frames
        if rc < 0:
            raise RuntimeError(f"{file.name} 音频解码失败: {rc}")
        chunks += 1
        sample_frames += chunk.sample_count // chunk.channels
        bridge.aoidos_audio_chunk_free(ctypes.byref(chunk))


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
        bridge.aoidos_decoder_get_info.argtypes = [ctypes.c_void_p, ctypes.POINTER(MediaInfo)]
        bridge.aoidos_decoder_get_info.restype = ctypes.c_int32
        bridge.aoidos_decoder_next_video.argtypes = [ctypes.c_void_p, ctypes.POINTER(VideoFrame)]
        bridge.aoidos_decoder_next_video.restype = ctypes.c_int32
        bridge.aoidos_decoder_next_audio.argtypes = [ctypes.c_void_p, ctypes.POINTER(AudioChunk)]
        bridge.aoidos_decoder_next_audio.restype = ctypes.c_int32
        bridge.aoidos_decoder_seek.argtypes = [ctypes.c_void_p, ctypes.c_int64]
        bridge.aoidos_decoder_seek.restype = ctypes.c_int32
        bridge.aoidos_video_frame_free.argtypes = [ctypes.POINTER(VideoFrame)]
        bridge.aoidos_video_frame_free.restype = None
        bridge.aoidos_audio_chunk_free.argtypes = [ctypes.POINTER(AudioChunk)]
        bridge.aoidos_audio_chunk_free.restype = None
        bridge.aoidos_decoder_close.argtypes = [ctypes.c_void_p]
        bridge.aoidos_decoder_close.restype = None

        if bridge.aoidos_ffmpeg_verify_lgpl() != 0:
            raise RuntimeError("归档内 FFmpeg 的 LGPL 自检失败")
        fixture_dir = repo_root() / "media-bridge" / "tests" / "fixtures"
        for name in ("av1-8bit.mp4", "av1-10bit.mkv"):
            verify_fixture(bridge, fixture_dir / name)
        verify_offset_timeline(bridge, fixture_dir / "offset-timeline.ts")
        verify_independent_cursors(bridge, fixture_dir / "independent-cursors.ts")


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
