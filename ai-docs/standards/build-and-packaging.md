# 构建与打包规范

## 上游版本锁定

- 所有上游依赖（FFmpeg、dav1d、`libass`、HarfBuzz、FreeType、FriBidi、`whisper.cpp`、`llama.cpp`、Silero VAD 及配套 CMake/工具链依赖）必须在 `manifests/upstream.json` 中锁定确切版本标签或完整 commit SHA，以及源码归档 SHA-256（若通过源码包拉取），禁止在 CI 中拉取浮动 `main` 分支。
- 升级任意上游版本时，须在对应任务或 PR 中记录版本变更、API/ABI 兼容性核对、许可变化与三平台实测结果。

## 构建与格式化工具链

- 顶层 CMake 工程管理各组件的构建依赖、安装树和归档。FFmpeg 使用上游 `configure` 与 Make，其余组件继续使用各自的 CMake 或 Meson 构建入口。
- CMake 构建目录内的 `out/` 保存安装树，`dist/` 保存归档。`sdk-check` 运行上游锁定、许可和发布清单自检。
- `uv` 仅用于开发工具 `cmake-format`。CI 通过 `uv run --locked cmake-format --check` 检查 CMake 文件。
- 动态库发布时须核对平台运行时搜索路径（Linux `RPATH`/`$ORIGIN`、macOS `@loader_path` / `@rpath`、Windows 同目录 DLL 查找），避免产物硬编码构建机绝对路径。
- `ggml` 构建开启 `GGML_BACKEND_DL`，确保后端动态库分离打包且 `aoidos-asr-worker`、`aoidos-llm-worker` 无硬编码 GPU 驱动强依赖。
- FFmpeg 与 `libass` 为纯 C 接口，可在发版 CI 中附带预生成 `bindgen` 绑定（`bindings.rs`），供下游 `aoidos-kit::aoidos-media` 消费而不强制开发者本机安装 `libclang` 或 C++ 编译器。

## 归档与校验和

- 独立组件命名和运行时依赖以[模块化产物与目录规划](../architecture/artifacts/README.md)为准。
- 每次发布统一生成 `manifest.json`（记录 `abi_major`、SDK 版本、上游锁定 commit/tag、目标架构、产物文件名、字节大小与 SHA-256）及标准 `SHA256SUMS` 文件。
- 所有产物在打包完成后须执行最小冒烟检查：媒体包验证 `libavformat`/`libavcodec`/`libass` 符号与配置字符串，并从解包目录验证 8/10 位 AV1 解码至 EOF 和 Seek；`aoidos-asr-worker` 与 `aoidos-llm-worker` 验证 `--version` 与无 GPU 环境下的 `ggml-cpu` 回退启动。


## GPU 工具链

Windows 和 Linux 的标准归档需包含 Vulkan 插件，macOS arm64 的标准归档需包含 Metal 插件。三个包分别验收独立 `ggml` 后端、ASR Worker 和 LLM Worker。验证有无 GPU 插件与验证实机推理分开记录。

Windows PR 和发布构建使用同一 LunarG Vulkan SDK 1.4.363.1 安装步骤，并在启用环境前检查固定 SHA-256。Windows 媒体构建使用 `clang-cl`，GGML 和 Worker 使用 Runner 已安装的 x64 MSVC。Linux 媒体构建使用 Clang，Worker 使用 GCC 和独立的 ccache。macOS Worker 使用 Xcode 工具链。Linux 的可选 CUDA 构建使用 CUDA Toolkit 12.9.1。[LunarG Windows SDK](https://vulkan.lunarg.com/sdk/home/) · [NVIDIA CUDA 12.9.1](https://developer.nvidia.com/cuda-12-9-1-download-archive)

### macOS arm64 部署目标

媒体、GGML 和双 Worker 共用 macOS 14.0 构建目标。构建脚本显式设置 Clang 的 `MACOSX_DEPLOYMENT_TARGET`、CMake 的 `CMAKE_OSX_DEPLOYMENT_TARGET`，并向 GGML 的离线 Metal 编译路径传递 `GGML_METAL_MACOSX_VERSION_MIN`。锁定的 GGML 默认嵌入 Metal 源码，由 Metal 在运行时编译。归档前验证原生 arm64 动态库、后端及 Worker 自身的 Mach-O 部署版本，失败时停止打包。GitHub 使用 `macos-26` 构建与验收；在目标版本上的运行还需该版本的机器验证。[CMake 部署目标](https://cmake.org/cmake/help/latest/variable/CMAKE_OSX_DEPLOYMENT_TARGET.html)

### Linux Vulkan 头文件与已有标签复建

Ubuntu 24.04 自带的 Vulkan 1.3.275 声明低于 FFmpeg 7.1.5 要求的 1.3.277。发布工作流校验 Khronos Vulkan-Headers `v1.3.290` 的提交 `b379292b2ab6df5771ba9870d53cf8b2c9295daf`，并将其头文件目录加入编译器的搜索路径。运行时继续使用系统 Vulkan loader。[FFmpeg 7.1.5 配置探测](https://github.com/FFmpeg/FFmpeg/blob/n7.1.5/configure)

已推送的 v1.0.0 及更新标签可通过 `source_tag` 复建，通过 `component` 选择单个组件。`include_cuda` 为 `all` 增加 Linux CUDA 插件。发布写入该标签对应的已有 Release。
