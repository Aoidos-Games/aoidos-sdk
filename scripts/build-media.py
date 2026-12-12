#!/usr/bin/env python3
"""aoidos-sdk-media-<target> 跨平台构建入口（LGPL FFmpeg 动态库 + ISC libass）。

用法：
  uv run python scripts/build-media.py --target <linux-x64|macos-arm64|win-x64> [--dry-run]

说明：
  - 严禁启用任何 GPL 或 nonfree 选项，仅构建精简解码器、解复用器与通用硬件解码加速。
  - 所有中间文件输出至 build/，源码缓存输出至 .cache/src/，最终归档输出至 dist/。
"""

from __future__ import annotations

import argparse
import ctypes
import os
import shutil
import subprocess
import sys
from pathlib import Path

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
    runtime_library_env,
    verify_dynamic_libs,
)

MEDIA_COMPONENTS = ("ffmpeg", "dav1d", "libass", "harfbuzz", "freetype", "fribidi")
FFMPEG_PKG_CONFIG_LIBRARIES = {"libavcodec", "libavfilter", "libavformat", "libavutil", "libswresample", "libswscale"}


def build_ffmpeg_configure_flags(target: str, prefix_dir: Path) -> list[str]:
    """生成严格精简的 LGPL FFmpeg 动态库 configure 参数。"""
    flags = [
        f"--prefix={prefix_dir.as_posix()}",
        "--disable-static",
        "--enable-shared",
        "--enable-libdav1d",
        "--pkg-config-flags=--static",
        "--disable-programs",
        "--disable-doc",
        "--disable-debug",
        "--disable-avdevice",
        "--disable-postproc",
        "--disable-encoders",
        "--disable-muxers",
        "--disable-devices",
        "--disable-network",
        "--disable-bzlib",
        "--enable-protocol=file",
        "--enable-demuxer=matroska,mov,mp4,m4a,mpegts,flv,avi,ogg,wav,flac,mp3,aac,srt,ass,webvtt",
        "--enable-decoder=h264,hevc,av1,libdav1d,vp9,vp8,mpeg2video,aac,ac3,eac3,mp3,opus,vorbis,flac,"
        "pcm_s16le,pcm_f32le,subrip,ass,webvtt",
        "--enable-parser=h264,hevc,av1,vp9,aac,ac3,opus,flac,mpegaudio",
        "--enable-bsf=h264_mp4toannexb,hevc_mp4toannexb,aac_adtstoasc",
        "--enable-swscale",
        "--enable-swresample",
        "--enable-avfilter",
        "--enable-filter=aresample,aformat,scale,format",
    ]

    if target == "linux-x64":
        flags.extend(
            [
                "--enable-vaapi",
                "--enable-vulkan",
                "--extra-ldflags=-Wl,-rpath,$$ORIGIN",
            ]
        )
    elif target == "macos-arm64":
        flags.extend(
            [
                "--arch=arm64",
                "--enable-videotoolbox",
                "--extra-ldflags=-Wl,-rpath,@loader_path",
            ]
        )
    elif target == "win-x64":
        flags.extend(
            [
                "--toolchain=msvc",
                "--enable-d3d11va",
                "--enable-dxva2",
            ]
        )
    else:
        raise ValueError(f"不支持的 target: {target}")

    return flags


def build_pkg_config_env(*prefix_dirs: Path) -> dict[str, str]:
    """让 pkg-config 优先解析构建脚本安装的依赖。"""
    env = os.environ.copy()
    pc_dirs = [
        (prefix_dir / libdir / "pkgconfig").as_posix() for prefix_dir in prefix_dirs for libdir in ("lib", "lib64")
    ]
    existing = env.get("PKG_CONFIG_PATH", "")
    if existing:
        pc_dirs.append(existing)
    env["PKG_CONFIG_PATH"] = os.pathsep.join(pc_dirs)
    return env


def build_meson_project(
    name: str,
    src_dir: Path,
    build_dir: Path,
    prefix_dir: Path,
    env: dict[str, str],
    extra_args: list[str],
    *,
    default_library: str = "shared",
) -> None:
    """使用 Meson + Ninja 构建并安装上游库。"""
    if build_dir.exists():
        shutil.rmtree(build_dir)
    cmd = [
        "meson",
        "setup",
        str(build_dir),
        str(src_dir),
        f"--prefix={prefix_dir.as_posix()}",
        "--buildtype=release",
        f"--default-library={default_library}",
        "--libdir=lib",
        *extra_args,
    ]
    run_cmd(cmd, env=env)
    run_cmd(["meson", "compile", "-C", str(build_dir), "-j", str(cpu_count())], env=env)
    run_cmd(["meson", "install", "-C", str(build_dir)], env=env)
    print(f"[aoidos-sdk] 完成构建并安装 {name}")


def build_dav1d(src_dir: Path, build_dir: Path, prefix_dir: Path, target: str, env: dict[str, str]) -> None:
    """为 FFmpeg 构建带 SIMD 与高位深支持的私有 dav1d 静态库。"""
    if prefix_dir.exists():
        shutil.rmtree(prefix_dir)
    options = ["-Dbitdepths=8,16", "-Denable_asm=true", "-Denable_tools=false", "-Denable_tests=false"]
    if target == "win-x64":
        # 静态 dav1d 与 FFmpeg 的 cl.exe 使用同一种 CRT（未指定 /MD 时默认 /MT）。
        options.append("-Db_vscrt=mt")
    build_meson_project(
        "dav1d",
        src_dir,
        build_dir,
        prefix_dir,
        env,
        options,
        default_library="static",
    )
    lib_dir = prefix_dir / "lib"
    library = lib_dir / "libdav1d.a"
    if target == "win-x64":
        msvc_library = lib_dir / "dav1d.lib"
        if library.is_file():
            # Meson 用 .a 扩展名保存的静态归档仍是 COFF。FFmpeg MSVC 将 -ldav1d 转译为 dav1d.lib。
            shutil.copyfile(library, msvc_library)
        library = msvc_library
    pkg_config = lib_dir / "pkgconfig" / "dav1d.pc"
    for path in (library, pkg_config):
        if not path.is_file():
            raise FileNotFoundError(f"缺少私有 dav1d 构建产物：{path}")


def build_freetype(src_dir: Path, build_dir: Path, prefix_dir: Path, target: str, env: dict[str, str]) -> None:
    """使用 CMake + Ninja 构建 FreeType 动态库。"""
    if build_dir.exists():
        shutil.rmtree(build_dir)
    run_cmd(
        [
            "cmake",
            "-S",
            str(src_dir),
            "-B",
            str(build_dir),
            "-G",
            "Ninja",
            "-DCMAKE_BUILD_TYPE=Release",
            f"-DCMAKE_INSTALL_PREFIX={prefix_dir.as_posix()}",
            "-DCMAKE_INSTALL_LIBDIR=lib",
            "-DBUILD_SHARED_LIBS=ON",
            "-DFT_DISABLE_HARFBUZZ=ON",
            "-DFT_DISABLE_BZIP2=ON",
            "-DFT_DISABLE_BROTLI=ON",
            *macos_cmake_flags(target),
        ],
        env=env,
    )
    run_cmd(["cmake", "--build", str(build_dir), "--parallel", str(cpu_count())], env=env)
    run_cmd(["cmake", "--install", str(build_dir)], env=env)
    print("[aoidos-sdk] 完成构建并安装 freetype")


def build_ffmpeg(
    src_dir: Path,
    build_dir: Path,
    prefix_dir: Path,
    target: str,
    env: dict[str, str],
) -> None:
    """在独立构建目录中编译并安装精简 LGPL FFmpeg 动态库。"""
    if build_dir.exists():
        shutil.rmtree(build_dir)
    build_dir.mkdir(parents=True, exist_ok=True)
    flags = build_ffmpeg_configure_flags(target, prefix_dir)

    if target == "win-x64":
        msys_bin = Path("C:/msys64/usr/bin")
        msys_bash = msys_bin / "bash.exe"
        msys_make = msys_bin / "make.exe"
        bash = str(msys_bash) if msys_bash.is_file() else (shutil.which("bash") or "bash")
        make = str(msys_make) if msys_make.is_file() else "make"
        # FFmpeg --toolchain=msvc 依赖 cl.exe 版本横幅探测，移除外部 CC/CXX/CL 避免冲突；
        # 同时移除 Git\usr\bin 避免两个不同 MSYS2 运行时混用导致 awk/sed 反斜杠转义破坏，
        # 并将 C:\msys64\usr\bin 追加到 MSVC 之后（绝不遮蔽 MSVC link.exe）
        ff_env = env.copy()
        ff_env.pop("CC", None)
        ff_env.pop("CXX", None)
        ff_env.pop("CL", None)
        if msys_bin.is_dir():
            raw_paths = [p for p in ff_env.get("PATH", "").split(os.pathsep) if p]
            filtered = [p for p in raw_paths if "git\\usr\\bin" not in p.lower() and "git/usr/bin" not in p.lower()]
            filtered.append(str(msys_bin))
            ff_env["PATH"] = os.pathsep.join(filtered)
        # MSYS Bash 只负责 FFmpeg 的 configure，pkg-config 与 MSVC 都使用 Windows 原生路径。
        pkg_config = shutil.which("pkg-config", path=ff_env["PATH"])
        if pkg_config is None:
            raise FileNotFoundError("未找到 Windows 原生 pkg-config")
        if existing := ff_env.get("MSYS2_ENV_CONV_EXCL"):
            ff_env["MSYS2_ENV_CONV_EXCL"] = f"{existing};PKG_CONFIG_PATH;PKG_CONFIG_LIBDIR"
        else:
            ff_env["MSYS2_ENV_CONV_EXCL"] = "PKG_CONFIG_PATH;PKG_CONFIG_LIBDIR"
        ff_env["PATH"] = os.pathsep.join((str(Path(pkg_config).parent), ff_env["PATH"]))
        run_cmd([pkg_config, "--modversion", "dav1d"], env=ff_env)
        run_cmd([pkg_config, "--static", "--cflags", "--libs", "dav1d"], env=ff_env)
        configure_path = (src_dir / "configure").as_posix()
        try:
            run_cmd(
                [bash, configure_path, "--pkg-config=pkg-config.exe", *flags],
                cwd=build_dir,
                env=ff_env,
            )
        except subprocess.CalledProcessError:
            config_log = build_dir / "ffbuild" / "config.log"
            if config_log.is_file():
                print("\n".join(config_log.read_text(encoding="utf-8", errors="replace").splitlines()[-60:]))
            raise
        run_cmd([make, f"-j{cpu_count()}"], cwd=build_dir, env=ff_env)
        run_cmd([make, "install"], cwd=build_dir, env=ff_env)
    else:
        configure_path = (src_dir / "configure").as_posix()
        run_cmd([configure_path, *flags], cwd=build_dir, env=env)
        run_cmd(["make", f"-j{cpu_count()}"], cwd=build_dir, env=env)
        run_cmd(["make", "install"], cwd=build_dir, env=env)
    print("[aoidos-sdk] 完成构建并安装 ffmpeg (LGPL)")


def build_media_bridge(
    root: Path,
    build_dir: Path,
    prefix_dir: Path,
    target: str,
    env: dict[str, str],
) -> None:
    """编译安装稳定纯 C99 FFmpeg 桥接动态库 aoidos_ffmpeg_bridge。"""
    bridge_src = root / "media-bridge"
    if not bridge_src.is_dir():
        raise FileNotFoundError(f"缺少 media-bridge 目录: {bridge_src}")
    if build_dir.exists():
        shutil.rmtree(build_dir)

    cmake_args = [
        "cmake",
        "-S",
        str(bridge_src),
        "-B",
        str(build_dir),
        "-DCMAKE_BUILD_TYPE=Release",
        f"-DCMAKE_INSTALL_PREFIX={prefix_dir.as_posix()}",
        f"-DAOIDOS_MEDIA_PREFIX={prefix_dir.as_posix()}",
    ]
    if shutil.which("ninja") and (target != "win-x64" or shutil.which("cl")):
        cmake_args.extend(["-G", "Ninja"])
    cmake_args.extend(macos_cmake_flags(target))

    run_cmd(cmake_args, env=env)
    run_cmd(
        ["cmake", "--build", str(build_dir), "--config", "Release", "--parallel", str(cpu_count())],
        env=env,
    )
    run_cmd(["cmake", "--install", str(build_dir), "--config", "Release"], env=env)
    print("[aoidos-sdk] 完成构建并安装 aoidos_ffmpeg_bridge (C99 ABI v1)")


def verify_windows_media_runtime(prefix_dir: Path) -> None:
    """从分发目录加载 Windows 媒体 DLL 并检查桥接 ABI 的 LGPL 自检。"""
    if sys.platform != "win32":
        raise RuntimeError("Windows DLL 检查必须在 Windows 构建机上运行")

    runtime_dir = prefix_dir / "bin"
    with os.add_dll_directory(runtime_dir):
        bridge = ctypes.CDLL(str(runtime_dir / "aoidos_ffmpeg_bridge.dll"))
        verify_lgpl = bridge.aoidos_ffmpeg_verify_lgpl
        verify_lgpl.argtypes = []
        verify_lgpl.restype = ctypes.c_int32
        if verify_lgpl() != 0:
            raise RuntimeError("Windows FFmpeg 桥接运行时 LGPL 自检失败")

        ass_libraries = sorted(runtime_dir.glob("ass-*.dll"))
        if len(ass_libraries) != 1:
            raise RuntimeError(f"预期恰好一个 libass 运行时 DLL，实际找到 {ass_libraries}")
        ass = ctypes.CDLL(str(ass_libraries[0]))
        library_version = ass.ass_library_version
        library_version.argtypes = []
        library_version.restype = ctypes.c_int
        if library_version() <= 0:
            raise RuntimeError("Windows libass 运行时版本不合法")
        print("[aoidos-sdk] Windows 媒体 DLL 加载与 LGPL 运行时校验通过")


def make_media_pkg_config_relocatable(prefix_dir: Path) -> None:
    """发布共享库的 pkg-config 描述，移除 FFmpeg 静态链接所用的私有依赖。"""
    pkg_config_dir = prefix_dir / "lib" / "pkgconfig"
    for pc_file in pkg_config_dir.glob("*.pc"):
        lines = []
        ffmpeg_library = pc_file.stem in FFMPEG_PKG_CONFIG_LIBRARIES
        for line in pc_file.read_text(encoding="utf-8").splitlines():
            if line.startswith("prefix="):
                line = "prefix=${pcfiledir}/../.."
            else:
                line = line.replace(prefix_dir.as_posix(), "${prefix}").replace(str(prefix_dir), "${prefix}")
            if ffmpeg_library and line.startswith("Libs.private:"):
                # FFmpeg 只发布动态库，消费端不应链接构建时的 dav1d 静态库。
                continue
            lines.append(line)
        pc_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def verify_ffmpeg_lgpl_metadata(prefix_dir: Path) -> None:
    """核对安装后的 FFmpeg 头文件/配置元数据不含 GPL 或 nonfree 标记。"""
    avconfig = prefix_dir / "include" / "libavutil" / "avconfig.h"
    if not avconfig.is_file():
        raise FileNotFoundError(f"缺少 FFmpeg 头文件: {avconfig}")

    pc_file = prefix_dir / "lib" / "pkgconfig" / "libavcodec.pc"
    if not pc_file.is_file():
        raise FileNotFoundError(f"缺少 pkg-config 文件: {pc_file}")

    pc_text = pc_file.read_text(encoding="utf-8", errors="replace").lower()
    for bad in ("libx264", "libx265", "fdk-aac"):
        if bad in pc_text:
            raise RuntimeError(f"libavcodec.pc 检测到禁止的非 LGPL 依赖: {bad}")

    if sys.platform == "win32":
        verify_windows_media_runtime(prefix_dir)
        return

    # 使用最小 C 程序验证 avutil_license() / avcodec_configuration()。
    cc = shutil.which("cc") or shutil.which("clang") or shutil.which("gcc")
    if cc:
        probe_c = prefix_dir.parent / "lgpl_probe.c"
        probe_bin = prefix_dir.parent / "lgpl_probe"
        probe_c.write_text(
            "#include <stdio.h>\n"
            "#include <libavutil/avutil.h>\n"
            "#include <libavcodec/avcodec.h>\n"
            "#include <ass/ass.h>\n"
            "int main(void) {\n"
            '  printf("LICENSE=%s\\n", avutil_license());\n'
            '  printf("CONFIG=%s\\n", avcodec_configuration());\n'
            '  printf("LIBASS=%d\\n", ass_library_version());\n'
            "  return 0;\n"
            "}\n",
            encoding="utf-8",
        )
        run_cmd(
            [
                cc,
                str(probe_c),
                f"-I{prefix_dir / 'include'}",
                f"-L{prefix_dir / 'lib'}",
                "-lavutil",
                "-lavcodec",
                "-lass",
                f"-Wl,-rpath,{prefix_dir / 'lib'}",
                "-o",
                str(probe_bin),
            ]
        )
        probe = subprocess.run(
            [str(probe_bin)],
            text=True,
            capture_output=True,
            check=False,
            env=runtime_library_env(prefix_dir / "lib"),
        )
        if probe.returncode != 0:
            raise RuntimeError(f"LGPL 冒烟程序运行失败（退出码 {probe.returncode}）：{probe.stderr.strip()}")
        out = probe.stdout
        print(out.strip())
        run_cmd(
            [
                sys.executable,
                str(repo_root() / "scripts" / "check-compliance.py"),
                "--verify-ffmpeg-config",
                out,
            ]
        )


def main() -> int:
    root = repo_root()
    parser = argparse.ArgumentParser(description="构建 aoidos-sdk-media-<target>（LGPL FFmpeg + ISC libass）")
    parser.add_argument(
        "--target",
        required=True,
        choices=SUPPORTED_TARGETS,
        help="目标平台（仅支持 linux-x64、macos-arm64、win-x64）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="仅打印读取到的锁定版本与 FFmpeg LGPL configure 参数，不执行下载与编译",
    )
    args = parser.parse_args()

    manifest = load_upstream_manifest(root)
    components = manifest["components"]
    pinned = {name: components[name]["ref"] for name in MEDIA_COMPONENTS}

    build_root = root / "build" / f"media-{args.target}"
    prefix_dir = build_root / "prefix"
    cache_dir = root / ".cache"
    dist_dir = root / "dist"
    flags = build_ffmpeg_configure_flags(args.target, prefix_dir)
    cmake_flags = macos_cmake_flags(args.target)

    pinned_summary = " ".join(f"{name}={ref}" for name, ref in pinned.items())
    print(f"[aoidos-sdk] target={args.target}")
    print(f"[aoidos-sdk] pinned refs: {pinned_summary}")
    print("[aoidos-sdk] ffmpeg configure flags:")
    for flag in flags:
        print(f"  {flag}")
    if args.target == "macos-arm64":
        print(f"[aoidos-sdk] build environment: MACOSX_DEPLOYMENT_TARGET={MACOS_DEPLOYMENT_TARGET}")
        print("[aoidos-sdk] CMake target flags:")
        for flag in cmake_flags:
            print(f"  {flag}")

    if args.dry_run:
        print("[aoidos-sdk] --dry-run 完成（未执行下载与编译）。")
        return 0

    run_compliance_gate(root)
    build_root.mkdir(parents=True, exist_ok=True)
    prefix_dir.mkdir(parents=True, exist_ok=True)

    sources = {name: ensure_source_checkout(name, components[name], cache_dir) for name in MEDIA_COMPONENTS}
    env = macos_build_environment(args.target, build_pkg_config_env(prefix_dir))

    # 1. 将 dav1d 静态并入动态 libavcodec，开发文件只用于本次构建。
    dav1d_prefix = build_root / "dav1d-prefix"
    build_dav1d(sources["dav1d"], build_root / "dav1d-build", dav1d_prefix, args.target, env)
    ffmpeg_env = macos_build_environment(args.target, build_pkg_config_env(dav1d_prefix, prefix_dir))
    build_ffmpeg(sources["ffmpeg"], build_root / "ffmpeg-build", prefix_dir, args.target, ffmpeg_env)

    # 2. 构建 libass 依赖链（fribidi -> freetype -> harfbuzz -> libass）
    build_meson_project(
        "fribidi",
        sources["fribidi"],
        build_root / "fribidi-build",
        prefix_dir,
        env,
        ["-Ddocs=false", "-Dbin=false", "-Dtests=false"],
    )
    build_freetype(sources["freetype"], build_root / "freetype-build", prefix_dir, args.target, env)
    build_meson_project(
        "harfbuzz",
        sources["harfbuzz"],
        build_root / "harfbuzz-build",
        prefix_dir,
        env,
        ["-Dcpp_std=c++14", "-Dtests=disabled", "-Ddocs=disabled", "-Dbenchmark=disabled", "-Dutilities=disabled"],
    )

    # libass 0.17.5 的测试和开发工具使用 Meson feature 选项。
    libass_opts = [
        "-Dtest=disabled",
        "-Dcompare=disabled",
        "-Dprofile=disabled",
        "-Dfuzz=disabled",
        "-Dcheckasm=disabled",
        "-Dlibunibreak=disabled",
    ]
    if args.target == "macos-arm64":
        libass_opts.extend(["-Dfontconfig=disabled", "-Dcoretext=enabled"])
    elif args.target == "win-x64":
        libass_opts.extend(["-Dfontconfig=disabled", "-Ddirectwrite=enabled"])
    else:
        libass_opts.append("-Dfontconfig=enabled")

    build_meson_project(
        "libass",
        sources["libass"],
        build_root / "libass-build",
        prefix_dir,
        env,
        libass_opts,
    )

    # 3. 组装 C99 媒体桥。
    build_media_bridge(root, build_root / "bridge-build", prefix_dir, args.target, env)

    # 4. 改写为可重定位动态库，再执行运行时 LGPL 符号与动态库依赖核验
    make_libs_relocatable(prefix_dir / "lib", args.target, build_root)
    make_media_pkg_config_relocatable(prefix_dir)
    verify_ffmpeg_lgpl_metadata(prefix_dir)
    verify_dynamic_libs(prefix_dir / "lib", args.target, build_root)
    if (prefix_dir / "bin").is_dir():
        verify_dynamic_libs(prefix_dir / "bin", args.target, build_root)

    # 5. 收集许可证并打包
    copy_third_party_licenses(prefix_dir, sources, root)
    archive = package_directory(prefix_dir, dist_dir, "media", args.target)
    print(f"[aoidos-sdk] 已生成媒体产物包: {archive}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
