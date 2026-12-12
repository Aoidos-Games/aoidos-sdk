# 构建与打包规范

## 上游版本锁定

- 所有上游依赖（FFmpeg、dav1d、`libass`、HarfBuzz、FreeType、FriBidi、`whisper.cpp`、`llama.cpp`、Silero VAD 及配套 CMake/工具链依赖）必须在 `manifests/upstream.json` 中锁定确切版本标签或完整 commit SHA，以及源码归档 SHA-256（若通过源码包拉取），禁止在 CI 中拉取浮动 `main` 分支。
- 升级任意上游版本时，须在对应任务或 PR 中记录版本变更、API/ABI 兼容性核对、许可变化与三平台实测结果。

## 构建脚本与 Python 工具链约定

- 仓库内 Python 构建与合规脚本统一由 **`uv`** 管理（根目录 `pyproject.toml` + `.python-version`，固定 Python `3.15`），本地与 CI 统一通过 `uv run` 执行，并以 `ruff format --check`、`ruff check` 与 `ty check` 作为格式化、Lint 与静态类型检查门禁。
- `scripts/` 下的构建脚本须保持幂等与可复现：构建中间产物输出至独立 `build/` 目录，最终归档输出至 `dist/`，不污染仓库跟踪文件。
- 动态库发布时须核对平台运行时搜索路径（Linux `RPATH`/`$ORIGIN`、macOS `@loader_path` / `@rpath`、Windows 同目录 DLL 查找），避免产物硬编码构建机绝对路径。
- `ggml` 构建开启 `GGML_BACKEND_DL`，确保后端动态库分离打包且 `aoidos-asr-worker`、`aoidos-llm-worker` 无硬编码 GPU 驱动强依赖。
- FFmpeg 与 `libass` 为纯 C 接口，可在发版 CI 中附带预生成 `bindgen` 绑定（`bindings.rs`），供下游 `aoidos-kit::aoidos-media` 消费而不强制开发者本机安装 `libclang` 或 C++ 编译器。

## 归档与校验和

- 产物命名严格遵循[模块化产物与目录规划](../architecture/artifacts/README.md)（`aoidos-sdk-media-<target>`、`aoidos-sdk-ggml-<target>`、`aoidos-sdk-ggml-cuda-<target>`、`aoidos-sdk-asr-worker-<target>`、`aoidos-sdk-llm-worker-<target>`）。
- 每次发布统一生成 `manifest.json`（记录 `abi_major`、SDK 版本、上游锁定 commit/tag、目标架构、产物文件名、字节大小与 SHA-256）及标准 `SHA256SUMS` 文件。
- 所有产物在打包完成后须执行最小冒烟检查：媒体包验证 `libavformat`/`libavcodec`/`libass` 符号与配置字符串，并从解包目录验证 8/10 位 AV1 解码至 EOF 和 Seek；`aoidos-asr-worker` 与 `aoidos-llm-worker` 验证 `--version` 与无 GPU 环境下的 `ggml-cpu` 回退启动。


## GPU 工具链

Windows 和 Linux 的标准归档需包含 Vulkan 插件，macOS arm64 的标准归档需包含 Metal 插件。三个包分别验收独立 `ggml` 后端、ASR Worker 和 LLM Worker。验证有无 GPU 插件与验证实机推理分开记录。

Windows PR 和发布构建使用同一 LunarG Vulkan SDK 1.4.363.1 安装步骤，并在启用环境前检查固定 SHA-256。Windows 媒体构建使用 `clang-cl`，GGML 和 Worker 使用 Runner 已安装的 x64 MSVC。Linux 媒体构建使用 Clang，Worker 使用 GCC 和独立的 ccache。macOS Worker 使用 Xcode 工具链。Linux 的可选 CUDA 构建使用 CUDA Toolkit 12.9.1。[LunarG Windows SDK](https://vulkan.lunarg.com/sdk/home/) · [NVIDIA CUDA 12.9.1](https://developer.nvidia.com/cuda-12-9-1-download-archive)

### macOS arm64 部署目标

媒体、GGML 和双 Worker 共用 macOS 14.0 构建目标。构建脚本显式设置 Clang 的 `MACOSX_DEPLOYMENT_TARGET`、CMake 的 `CMAKE_OSX_DEPLOYMENT_TARGET`，并向 GGML 的离线 Metal 编译路径传递 `GGML_METAL_MACOSX_VERSION_MIN`。锁定的 GGML 默认嵌入 Metal 源码，由 Metal 在运行时编译。归档前验证原生 arm64 动态库、后端及 Worker 自身的 Mach-O 部署版本，失败时停止打包。GitHub 使用 `macos-26` 构建与验收；在目标版本上的运行还需该版本的机器验证。[CMake 部署目标](https://cmake.org/cmake/help/latest/variable/CMAKE_OSX_DEPLOYMENT_TARGET.html)

### Linux Vulkan 头文件与已有标签复建

Ubuntu 24.04 自带的 Vulkan 1.3.275 声明低于 FFmpeg 7.1.5 要求的 1.3.277。发布工作流校验 Khronos Vulkan-Headers `v1.3.290` 的提交 `b379292b2ab6df5771ba9870d53cf8b2c9295daf`，并将其头文件目录加入编译器的搜索路径。运行时继续使用系统 Vulkan loader。[FFmpeg 7.1.5 配置探测](https://github.com/FFmpeg/FFmpeg/blob/n7.1.5/configure)

已推送标签的归档构建失败时，从修复后的工作流触发手动构建，设置 `source_tag` 为原 SDK 标签并关闭 `dry_run`。三平台产物从该标签重新编译，成功后获取 `sdk-release-dist` 中的归档与校验清单。发布使用已有标签。`include_cuda` 为 Linux 添加 CUDA 插件归档。
