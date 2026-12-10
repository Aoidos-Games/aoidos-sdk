# 构建与打包规范

## 上游版本锁定

- 所有上游依赖（FFmpeg、`libass`、HarfBuzz、FreeType、FriBidi、`whisper.cpp`、`llama.cpp`、Silero VAD 及配套 CMake/工具链依赖）必须在 `manifests/upstream.json` 中锁定确切版本标签或完整 commit SHA，以及源码归档 SHA-256（若通过源码包拉取），禁止在 CI 中拉取浮动 `main` 分支。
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
- 所有产物在打包完成后须执行最小冒烟检查：媒体包验证 `libavformat`/`libavcodec`/`libass` 符号与配置字符串；`aoidos-asr-worker` 与 `aoidos-llm-worker` 验证 `--version` 与无 GPU 环境下的 `ggml-cpu` 回退启动。
