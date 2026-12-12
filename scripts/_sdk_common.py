"""aoidos-sdk 构建脚本公共工具模块。

提供上游清单读取、幂等源码缓存克隆、第三方许可证收集、
动态库依赖/RPATH 核验以及跨平台归档打包能力。
"""

from __future__ import annotations

import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

SUPPORTED_TARGETS = ("linux-x64", "macos-arm64", "win-x64")
SUPPORTED_GPU_BACKENDS = ("vulkan", "metal")
MACOS_DEPLOYMENT_TARGET = "14.0"

FORBIDDEN_RUNTIME_LIBS = (
    "libx264",
    "libx265",
    "libfdk-aac",
    "libxvidcore",
    "libpostproc",
)

LICENSE_CANDIDATE_NAMES = (
    "LICENSE",
    "LICENSE.md",
    "LICENSE.txt",
    "COPYING",
    "COPYING.LGPLv2.1",
    "COPYING.LGPLv3",
    "FTL.TXT",
)


def repo_root() -> Path:
    """返回 aoidos-sdk 仓库根目录。"""
    return Path(__file__).resolve().parent.parent


def load_upstream_manifest(root: Path | None = None) -> dict:
    """读取 manifests/upstream.json。"""
    base = root or repo_root()
    return json.loads((base / "manifests" / "upstream.json").read_text(encoding="utf-8"))


def run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    """执行外部命令并在失败时抛出异常。"""
    display = " ".join(cmd)
    print(f"[aoidos-sdk] $ {display}")
    return subprocess.run(cmd, cwd=cwd, env=env, check=True, text=True)


def run_compliance_gate(root: Path | None = None) -> None:
    """在实际构建前强制执行合规与清单门禁。"""
    base = root or repo_root()
    run_cmd([sys.executable, str(base / "scripts" / "check-compliance.py"), "--repo-root", str(base)])


def macos_build_environment(target: str, env: dict[str, str]) -> dict[str, str]:
    """向 Clang、Meson、FFmpeg configure 及其子进程传递统一部署目标。"""
    if target == "macos-arm64":
        return {**env, "MACOSX_DEPLOYMENT_TARGET": MACOS_DEPLOYMENT_TARGET}
    return env


def macos_cmake_flags(target: str, *, metal: bool = False) -> list[str]:
    """显式配置 CMake 目标架构和部署版本，避免复用宿主默认值。"""
    if target != "macos-arm64":
        return []
    flags = [
        "-DCMAKE_OSX_ARCHITECTURES=arm64",
        f"-DCMAKE_OSX_DEPLOYMENT_TARGET={MACOS_DEPLOYMENT_TARGET}",
    ]
    if metal:
        flags.append(f"-DGGML_METAL_MACOSX_VERSION_MIN={MACOS_DEPLOYMENT_TARGET}")
    return flags


def ensure_source_checkout(component_name: str, component_info: dict, cache_dir: Path) -> Path:
    """按锁定 ref 幂等克隆上游组件源码到 .cache/src/。"""
    ref = component_info["ref"]
    repo_url = component_info["repo"]
    safe_ref = ref.replace("/", "_")
    dest = cache_dir / "src" / f"{component_name}-{safe_ref}"
    if (dest / ".git").exists():
        _verify_source_checkout(dest, component_name, component_info)
        print(f"[aoidos-sdk] 复用已缓存源码: {dest}")
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        shutil.rmtree(dest)

    # 先尝试按 tag/branch 浅克隆；若 ref 为完整 commit SHA 则回退 fetch checkout
    try:
        run_cmd(["git", "clone", "--depth", "1", "--branch", ref, repo_url, str(dest)])
    except subprocess.CalledProcessError:
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)
        run_cmd(["git", "init"], cwd=dest)
        run_cmd(["git", "remote", "add", "origin", repo_url], cwd=dest)
        run_cmd(["git", "fetch", "--depth", "1", "origin", ref], cwd=dest)
        run_cmd(["git", "checkout", "--detach", "FETCH_HEAD"], cwd=dest)
    _verify_source_checkout(dest, component_name, component_info)
    return dest


def _verify_source_checkout(dest: Path, component_name: str, component_info: dict) -> None:
    """按可选完整 commit 锁校验缓存源码，拒绝静默覆盖本地改动。"""
    status = subprocess.check_output(["git", "status", "--porcelain"], cwd=dest, text=True)
    if status.strip():
        raise RuntimeError(f"上游源码缓存 {dest} 存在本地修改；请人工检查后处理，不会自动清理")
    expected = component_info.get("commit")
    if expected is None:
        return
    actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=dest, text=True).strip()
    if actual != expected:
        raise RuntimeError(f"上游源码 {component_name} 锁定 commit 不匹配：manifest={expected}，缓存={actual} ({dest})")


def copy_third_party_licenses(
    stage_dir: Path,
    component_sources: dict[str, Path],
    root: Path | None = None,
) -> None:
    """将仓库总览及上游组件原始许可证文本复制到产物包内 THIRD_PARTY_LICENSES/。"""
    base = root or repo_root()
    lic_dir = stage_dir / "THIRD_PARTY_LICENSES"
    lic_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(base / "LICENSE", stage_dir / "LICENSE")
    shutil.copy2(base / "THIRD_PARTY_LICENSES" / "README.md", lic_dir / "README.md")
    manifest_copy = stage_dir / "manifests" / "upstream.json"
    manifest_copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(base / "manifests" / "upstream.json", manifest_copy)

    for name, src_dir in sorted(component_sources.items()):
        copied = False
        for candidate in LICENSE_CANDIDATE_NAMES:
            src_file = src_dir / candidate
            if src_file.is_file():
                shutil.copy2(src_file, lic_dir / f"{name}-{candidate}")
                copied = True
                break
        if not copied:
            # 某些组件（如 FreeType）将许可证放在 docs/ 目录
            for subdir in ("docs", "doc"):
                for candidate in LICENSE_CANDIDATE_NAMES:
                    src_file = src_dir / subdir / candidate
                    if src_file.is_file():
                        shutil.copy2(src_file, lic_dir / f"{name}-{candidate}")
                        copied = True
                        break
                if copied:
                    break
        if not copied:
            raise FileNotFoundError(f"未在组件 {name} 源码目录 {src_dir} 中找到许可证文件")
        if name == "ffmpeg":
            lgpl_text = src_dir / "COPYING.LGPLv2.1"
            if not lgpl_text.is_file():
                raise FileNotFoundError(f"FFmpeg 源码缺少 LGPL 原文 COPYING.LGPLv2.1: {src_dir}")
            shutil.copy2(lgpl_text, lic_dir / "ffmpeg-COPYING.LGPLv2.1")


def make_libs_relocatable(lib_dir: Path, target: str, build_root: Path, *, worker_modules: bool = False) -> None:
    """将产物动态库改写为可重定位形式，消除构建机绝对路径。

    - linux-x64：使用 `patchelf` 将所有共享库 RUNPATH 统一设为 `$ORIGIN`，
      保证同目录依赖链（libass -> harfbuzz/freetype/fribidi）可在任意位置解析；
    - macos-arm64：使用 `install_name_tool` 将自身 install_name 改为 `@rpath/<name>`、
      将指向构建目录的依赖改写为 `@rpath/<name>` 并追加 `@loader_path` rpath，最后 ad-hoc 重签名；
    - win-x64：DLL 按同目录搜索，无需处理。
    """
    if not lib_dir.is_dir() or target == "win-x64":
        return

    build_marker = build_root.resolve().as_posix()
    if target == "linux-x64":
        patchelf = shutil.which("patchelf")
        if not patchelf:
            raise FileNotFoundError("linux-x64 构建需要 patchelf 以生成可重定位 RUNPATH")
        libs = sorted(p for p in lib_dir.rglob("*.so*") if p.is_file() and not p.is_symlink())
        rpath = "$ORIGIN:$ORIGIN/../lib" if worker_modules else "$ORIGIN"
        for lib in libs:
            run_cmd([patchelf, "--set-rpath", rpath, str(lib)])
        return

    if target == "macos-arm64":
        for lib in macos_dynamic_files(lib_dir):
            if lib.suffix == ".dylib":
                run_cmd(["install_name_tool", "-id", f"@rpath/{lib.name}", str(lib)])
            deps = subprocess.check_output(["otool", "-L", str(lib)], text=True)
            for line in deps.splitlines()[1:]:
                dep = line.strip().split(" (", 1)[0]
                if dep.startswith(build_marker):
                    run_cmd(["install_name_tool", "-change", dep, f"@rpath/{Path(dep).name}", str(lib)])
            rpaths = subprocess.check_output(["otool", "-l", str(lib)], text=True)
            for raw in rpaths.split("cmd LC_RPATH")[1:]:
                for entry in raw.splitlines():
                    entry = entry.strip()
                    if entry.startswith("path ") and build_marker in entry:
                        stale = entry[len("path ") :].split(" (offset", 1)[0]
                        run_cmd(["install_name_tool", "-delete_rpath", stale, str(lib)])
            install_rpath = "@loader_path/../lib" if worker_modules else "@loader_path"
            if f"path {install_rpath} (" not in rpaths:
                run_cmd(["install_name_tool", "-add_rpath", install_rpath, str(lib)])
            run_cmd(["codesign", "--force", "--sign", "-", str(lib)])


def macos_dynamic_files(lib_dir: Path) -> list[Path]:
    """识别 macOS 的共享库与 CMake MODULE 后端。"""
    return sorted(
        path
        for path in lib_dir.rglob("*")
        if path.suffix in {".so", ".dylib"} and path.is_file() and not path.is_symlink()
    )


def runtime_library_env(lib_dir: Path) -> dict[str, str]:
    """构造可在构建机直接运行冒烟程序的动态库搜索路径环境变量。"""
    env = os.environ.copy()
    for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        existing = env.get(key, "")
        env[key] = os.pathsep.join(filter(None, [str(lib_dir), existing]))
    return env


def verify_dynamic_libs(lib_dir: Path, target: str, build_root: Path) -> None:
    """核对依赖闭包、禁止的 GPL 宿主库及构建机绝对路径泄漏。"""
    if not lib_dir.is_dir():
        return

    build_marker = build_root.resolve().as_posix()
    if target == "linux-x64":
        libs = sorted(p for p in lib_dir.rglob("*.so*") if p.is_file() and not p.is_symlink())
        for lib in libs:
            out = subprocess.check_output(["ldd", str(lib)], text=True, stderr=subprocess.STDOUT)
            lower = out.lower()
            missing = missing_linux_dependencies(out)
            if lib.name.lower().startswith(("libggml-cuda", "ggml-cuda")):
                # 独立 CUDA 包只带 ggml 插件；Toolkit 与驱动库由消费端运行环境提供。
                missing = [
                    name
                    for name in missing
                    if not CUDA_RUNTIME_LIB_RE.match(name) and not GGML_RUNTIME_LIB_RE.match(name)
                ]
            if missing:
                raise RuntimeError(f"{lib.name} 存在未解析的动态库依赖: {', '.join(missing)}")
            for forbidden in FORBIDDEN_RUNTIME_LIBS:
                if forbidden in lower:
                    raise RuntimeError(f"{lib.name} 检测到禁止的外部动态库依赖: {forbidden}")
            rpath_out = subprocess.check_output(["readelf", "-d", str(lib)], text=True, stderr=subprocess.STDOUT)
            if build_marker in rpath_out:
                raise RuntimeError(f"{lib.name} 检测到构建机绝对路径 RPATH 泄漏: {build_marker}")
    elif target == "macos-arm64":
        for lib in macos_dynamic_files(lib_dir):
            out = subprocess.check_output(["otool", "-L", str(lib)], text=True, stderr=subprocess.STDOUT)
            # 跳过首行输入文件路径本身，仅扫描 install_name 与依赖条目
            dep_lines = "\n".join(out.splitlines()[1:])
            lower = dep_lines.lower()
            for forbidden in FORBIDDEN_RUNTIME_LIBS:
                if forbidden in lower:
                    raise RuntimeError(f"{lib.name} 检测到禁止的外部动态库依赖: {forbidden}")
            if build_marker in dep_lines:
                raise RuntimeError(f"{lib.name} 检测到构建机绝对路径 install_name 泄漏: {build_marker}")
    elif target == "win-x64":
        dumpbin = shutil.which("dumpbin")
        if not dumpbin:
            print("[aoidos-sdk] 提示：未找到 dumpbin，跳过 Windows DLL 导入表扫描。")
            return
        libs = sorted(lib_dir.rglob("*.dll"))
        for lib in libs:
            out = subprocess.check_output([dumpbin, "/dependents", str(lib)], text=True, stderr=subprocess.STDOUT)
            lower = out.lower()
            for forbidden in FORBIDDEN_RUNTIME_LIBS:
                if forbidden in lower:
                    raise RuntimeError(f"{lib.name} 检测到禁止的外部 DLL 依赖: {forbidden}")


def macos_binary_deployment(path: Path) -> tuple[int, int, int]:
    """读取原生 arm64 Mach-O 的平台版本命令。"""
    magic_64 = 0xFEEDFACF
    cpu_arm64 = 0x0100000C
    lc_build_version = 0x32
    lc_version_min_macosx = 0x24
    with path.open("rb") as binary:
        header = binary.read(32)
        if len(header) != 32:
            raise RuntimeError(f"{path.name} 缺少完整的 Mach-O 头")
        magic, cpu, _, _, commands, command_bytes, _, _ = struct.unpack("<8I", header)
        if magic != magic_64 or cpu != cpu_arm64:
            raise RuntimeError(f"{path.name} 不是单架构 macOS arm64 Mach-O")
        if command_bytes > path.stat().st_size - len(header) or commands > command_bytes // 8:
            raise RuntimeError(f"{path.name} 的 Mach-O 加载命令越界")
        remaining = command_bytes
        for _ in range(commands):
            if remaining < 8:
                break
            command, size = struct.unpack("<2I", binary.read(8))
            if not 8 <= size <= remaining:
                break
            if command == lc_build_version and size >= 24:
                platform, version = struct.unpack("<2I", binary.read(8))
                if platform != 1:  # PLATFORM_MACOS
                    raise RuntimeError(f"{path.name} 的 Mach-O 平台不是 macOS")
                return version >> 16, (version >> 8) & 0xFF, version & 0xFF
            if command == lc_version_min_macosx and size == 16:
                (version,) = struct.unpack("<I", binary.read(4))
                return version >> 16, (version >> 8) & 0xFF, version & 0xFF
            binary.seek(size - 8, os.SEEK_CUR)
            remaining -= size
    raise RuntimeError(f"{path.name} 缺少有效的 macOS 部署版本")


def verify_macos_deployment(stage_dir: Path, package: str) -> None:
    """核对归档内的动态库、后端插件与 Worker 可执行文件。"""
    binaries = macos_dynamic_files(stage_dir)
    if package in {"asr-worker", "llm-worker"}:
        binaries.append(stage_dir / "bin" / f"aoidos-{package}")
    if not binaries:
        raise RuntimeError(f"{package} 暂存目录缺少 macOS 运行时产物")
    major, minor = (int(part) for part in MACOS_DEPLOYMENT_TARGET.split("."))
    baseline = (major, minor, 0)
    for path in binaries:
        minimum = macos_binary_deployment(path)
        if minimum > baseline:
            version = ".".join(str(part) for part in minimum)
            raise RuntimeError(f"{path.name} 需要 macOS {version}，高于部署目标 {MACOS_DEPLOYMENT_TARGET}")
    print(f"[aoidos-sdk] {package}: 已验证 {len(binaries)} 个 arm64 Mach-O，最低版本均不高于 {MACOS_DEPLOYMENT_TARGET}")


def package_directory(stage_dir: Path, dist_dir: Path, package: str, target: str) -> Path:
    """将 stage_dir 确定性打包到 dist/aoidos-sdk-<package>-<target>.(tar.gz|zip)。"""
    if target == "macos-arm64":
        verify_macos_deployment(stage_dir, package)
    dist_dir.mkdir(parents=True, exist_ok=True)
    archive_base = f"aoidos-sdk-{package}-{target}"

    if target == "win-x64":
        archive_path = dist_dir / f"{archive_base}.zip"
        with zipfile.ZipFile(archive_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for file_path in sorted(stage_dir.rglob("*")):
                if file_path.is_file():
                    arcname = Path(archive_base) / file_path.relative_to(stage_dir)
                    zf.write(file_path, arcname=arcname.as_posix())
        return archive_path

    archive_path = dist_dir / f"{archive_base}.tar.gz"
    with tarfile.open(archive_path, "w:gz") as tf:
        for file_path in sorted(stage_dir.rglob("*")):
            arcname = Path(archive_base) / file_path.relative_to(stage_dir)
            tf.add(file_path, arcname=arcname.as_posix(), recursive=False)
    return archive_path


def cpu_count() -> int:
    """返回并发编译线程数。"""
    return max(1, os.cpu_count() or 2)


def available_gpu_backend(target: str) -> str | None:
    """返回本机构建环境可配置的目标 GPU 后端。"""
    if target == "macos-arm64":
        return "metal"
    if target not in SUPPORTED_TARGETS:
        raise ValueError(f"未知目标平台：{target}")
    if shutil.which("glslc"):
        return "vulkan"
    vulkan_sdk = os.environ.get("VULKAN_SDK")
    if vulkan_sdk:
        shader_compiler = Path(vulkan_sdk) / "Bin" / ("glslc.exe" if target == "win-x64" else "glslc")
        if shader_compiler.is_file():
            return "vulkan"
    return None


def select_gpu_backend(target: str, required: str | None) -> str | None:
    """选择平台默认后端，并在显式要求时检查构建工具链和平台匹配。"""
    if required is not None and required not in SUPPORTED_GPU_BACKENDS:
        raise ValueError(f"不支持的 GPU 后端：{required}")
    expected = "metal" if target == "macos-arm64" else "vulkan"
    if required is not None and required != expected:
        raise ValueError(f"{target} 的 SDK Worker 需要 {expected} 后端，不能要求 {required}")

    available = available_gpu_backend(target)
    if required is not None and available != required:
        if required == "vulkan":
            raise RuntimeError("要求 Vulkan 后端，但未找到 glslc，请先配置 Vulkan SDK 和 VULKAN_SDK")
        raise RuntimeError("要求 Metal 后端，但当前目标不是已配置的 macOS SDK 环境")
    return available


def verify_gpu_backend_artifact(stage_dir: Path, target: str, backend: str) -> None:
    """确认 stage 中含有目标平台可动态加载的指定 GPU 后端插件。"""
    # 两套锁定的 GGML 在类 Unix 平台都按 .so 发现 MODULE，包括 Darwin。
    extension = ".dll" if target == "win-x64" else ".so"
    expected = f"ggml-{backend}"
    plugins = [
        path
        for path in stage_dir.rglob("*")
        if path.is_file()
        and path.suffix.lower() == extension
        and path.stem.lower().removeprefix("lib").startswith(expected)
    ]
    if not plugins:
        raise RuntimeError(f"{stage_dir} 未包含 {target} 的 {expected} 动态后端（预期扩展名 {extension}）")
    if target == "win-x64" and backend == "vulkan":
        verify_windows_plugin_load(plugins[0], stage_dir)


def verify_windows_plugin_load(plugin: Path, stage_dir: Path) -> None:
    """使用 Windows loader 验证 Vulkan 插件及其依赖可解析，不枚举 GPU 设备。"""
    if os.name != "nt":
        raise RuntimeError("Windows Vulkan 插件只能在 Windows Runner 上执行 DLL 装载验证")

    search_dirs = {plugin.parent.resolve()}
    search_dirs.update(path.parent.resolve() for path in stage_dir.rglob("*.dll"))
    vulkan_sdk = os.environ.get("VULKAN_SDK")
    if vulkan_sdk:
        sdk_bin = Path(vulkan_sdk) / "Bin"
        if sdk_bin.is_dir():
            search_dirs.add(sdk_bin.resolve())

    # Windows 会先匹配当前进程已加载的同名依赖。ASR 与 LLM 的 GGML ABI 分开，
    # 因此每次从干净的进程验证一个归档，避免错误复用另一个 Worker 的 ggml-base.dll。
    probe = """import ctypes
import os
import sys
from contextlib import ExitStack

with ExitStack() as stack:
    for directory in sys.argv[2:]:
        stack.enter_context(os.add_dll_directory(directory))
    ctypes.WinDLL(sys.argv[1])
"""
    try:
        subprocess.run(
            [sys.executable, "-I", "-c", probe, str(plugin.resolve()), *map(str, sorted(search_dirs))],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
    except subprocess.CalledProcessError as error:
        raise RuntimeError(f"无法装载 Vulkan 后端插件 {plugin} 或其 DLL 依赖：{error.stderr.strip()}") from error


def write_cuda_runtime_note(stage_dir: Path, dependencies: list[str]) -> None:
    """在可选 CUDA 插件包中记录由系统提供的运行时依赖。"""
    toolkit = [
        name
        for name in dependencies
        if re.match(r"^(?:lib)?(?:cudart|cublas|nvrtc|nvjitlink|nvfatbin|nvtoolsext)", name, re.IGNORECASE)
    ]
    lines = [
        "# CUDA 后端运行时依赖",
        "",
        "此可选归档仅包含与对应 Worker GGML ABI 配套的 `ggml-cuda` 插件，不包含 NVIDIA 驱动或 Toolkit 动态库。",
        "运行 CUDA 后端需要兼容的 NVIDIA 驱动，并确保驱动库 `libcuda.so.1` 可由系统动态加载器找到。",
        "安装与构建版本匹配的 CUDA Toolkit runtime，将下列库放入系统 DLL 搜索路径或动态库搜索路径：",
        "",
    ]
    lines.extend(f"- `{name}`" for name in toolkit)
    if not toolkit:
        lines.append(
            "- 本构建未发现直接导入的 CUDA Toolkit runtime DLL；请按上游 GGML CUDA 运行时要求安装配套 Toolkit runtime。"
        )
    lines.extend(["", "SDK 不重新分发 NVIDIA 驱动或 Toolkit 库。", ""])
    (stage_dir / "CUDA_RUNTIME.md").write_text("\n".join(lines), encoding="utf-8")


CUDA_RUNTIME_LIB_RE = re.compile(
    r"^(?:lib)?(?:cuda|cudart|cublas(?:Lt)?|nvrtc|nvJitLink|nvfatbin|nvToolsExt)(?:[._-]|\d|$)",
    re.IGNORECASE,
)
GGML_RUNTIME_LIB_RE = re.compile(r"^(?:lib)?ggml-(?:base|cpu)(?:[.-]|$)", re.IGNORECASE)


def missing_linux_dependencies(ldd_output: str) -> list[str]:
    """解析 ldd 的未解析依赖名。"""
    missing: list[str] = []
    for line in ldd_output.splitlines():
        match = re.match(r"\s*(\S+)\s+=>\s+not found\s*$", line)
        if match:
            missing.append(match.group(1))
    return missing


def linux_cuda_runtime_dependencies(plugin: Path) -> list[str]:
    """读取 CUDA 插件直接导入的 NVIDIA Toolkit 与驱动库名称。"""
    output = subprocess.check_output(["ldd", str(plugin)], text=True, stderr=subprocess.STDOUT)
    dependencies = []
    for line in output.splitlines():
        name = line.strip().split(" => ", 1)[0]
        if (CUDA_RUNTIME_LIB_RE.match(name) or name.startswith("libcuda")) and name not in dependencies:
            dependencies.append(name)
    return sorted(dependencies)
