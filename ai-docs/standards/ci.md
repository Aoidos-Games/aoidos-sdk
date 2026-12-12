# 持续集成与发布流

| 工作流 / 触发 | 目标矩阵与职责 |
| --- | --- |
| `ci.yml`（PR、主分支推送） | 顶层 `paths-ignore` 跳过纯 Markdown 与根目录 `LICENSE`。通过 `uv` 运行脚本静态检查、上游清单与 LGPL 许可合规门禁、`generate-manifest.py --self-test` 清单生成自测，以及后续受变更模块的构建与冒烟验证。 |
| `release.yml`（版本标签或手动受控触发） | 在 `win-x64`、`linux-x64`、`macos-arm64` 矩阵并行构建 `media`（LGPL FFmpeg + ISC `libass`）、`ggml`、`asr-worker`、`llm-worker` 与按需启用的 `ggml-cuda`。汇总作业验收全部基础归档，再生成 `manifest.json`（含 `abi_major`）与 `SHA256SUMS`，附带 `THIRD_PARTY_LICENSES/` 后发布至 GitHub Release。 |

- 矩阵作业关闭 `fail-fast`，以便单次运行暴露全部平台问题。
- 所有构建作业在上传前必须通过[许可合规规范](licensing-compliance.md)中的 LGPL 与动态库依赖检查。
- Workflow 默认最小权限，仅发布汇总作业在打标签发布时授予写入 Release 权限。安全问题报告见 [SECURITY.md](../../SECURITY.md)。

Linux Worker 的 PR 和发布构建共用同一 GCC/ccache 命名空间。构建配置变化时先尝试恢复同平台对象缓存，再由 ccache 根据实际输入判定命中。Windows 使用 uv 依赖缓存，Worker 的编译走直接 MSVC 路径。

PR 与发布复用 Ubuntu APT 和 Windows/macOS 媒体工具链。Ubuntu 依赖按媒体和 Worker 清单加载，仅解析发行版签名源。缓存键含清单与实际解析的归档文件名、大小和摘要。发布合并两组依赖，并用同一安装入口。Windows 与 macOS 已满足构建要求的工具可直接使用。

PR 按改动选择媒体或 Worker 矩阵。公共配置或无法确认变更范围时执行两组检查。独立 GGML 构建逻辑变更时，与 Worker 复用工具链，在其矩阵编译 GGML 归档。手动 CI 可选媒体、Worker、GGML 或静态检查。main 与正式发布保留各自的完整验收。
