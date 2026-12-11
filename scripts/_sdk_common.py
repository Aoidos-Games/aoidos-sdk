"""aoidos-sdk 构建脚本公共工具模块。

提供上游清单读取、幂等源码缓存克隆、第三方许可证收集、
动态库依赖/RPATH 核验以及跨平台归档打包能力。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

SUPPORTED_TARGETS = ("linux-x64", "macos-arm64", "win-x64")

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


def ensure_source_checkout(component_name: str, component_info: dict, cache_dir: Path) -> Path:
    """按锁定 ref 幂等克隆上游组件源码到 .cache/src/。"""
    ref = component_info["ref"]
    repo_url = component_info["repo"]
    safe_ref = ref.replace("/", "_")
    dest = cache_dir / "src" / f"{component_name}-{safe_ref}"
    if (dest / ".git").exists():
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
    return dest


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
        libs = sorted(p for p in lib_dir.rglob("*.dylib") if p.is_file() and not p.is_symlink())
        for lib in libs:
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


def runtime_library_env(lib_dir: Path) -> dict[str, str]:
    """构造可在构建机直接运行冒烟程序的动态库搜索路径环境变量。"""
    env = os.environ.copy()
    for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        existing = env.get(key, "")
        env[key] = os.pathsep.join(filter(None, [str(lib_dir), existing]))
    return env


def verify_dynamic_libs(lib_dir: Path, target: str, build_root: Path) -> None:
    """核对产物动态库未引入禁止的 GPL 宿主库，且未泄漏构建机绝对路径 RPATH。"""
    if not lib_dir.is_dir():
        return

    build_marker = build_root.resolve().as_posix()
    if target == "linux-x64":
        libs = sorted(p for p in lib_dir.rglob("*.so*") if p.is_file() and not p.is_symlink())
        for lib in libs:
            out = subprocess.check_output(["ldd", str(lib)], text=True, stderr=subprocess.STDOUT)
            lower = out.lower()
            for forbidden in FORBIDDEN_RUNTIME_LIBS:
                if forbidden in lower:
                    raise RuntimeError(f"{lib.name} 检测到禁止的外部动态库依赖: {forbidden}")
            rpath_out = subprocess.check_output(["readelf", "-d", str(lib)], text=True, stderr=subprocess.STDOUT)
            if build_marker in rpath_out:
                raise RuntimeError(f"{lib.name} 检测到构建机绝对路径 RPATH 泄漏: {build_marker}")
    elif target == "macos-arm64":
        libs = sorted(p for p in lib_dir.rglob("*.dylib") if p.is_file() and not p.is_symlink())
        for lib in libs:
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


def package_directory(stage_dir: Path, dist_dir: Path, package: str, target: str) -> Path:
    """将 stage_dir 确定性打包到 dist/aoidos-sdk-<package>-<target>.(tar.gz|zip)。"""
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
