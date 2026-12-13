# 仓库协作指南

`aoidos-sdk` 是 Aoidos-Games 组织的跨平台原生多媒体与 AI 运行时预编译分发仓库（Apache-2.0），通过 GitHub Actions 矩阵为 `win-x64`、`linux-x64`、`macos-arm64` 构建并发布精简 LGPL FFmpeg + ISC `libass`、`ggml` 动态后端与双独立 AI Worker（`aoidos-asr-worker`、`aoidos-llm-worker`）产物包。当前实现状态见[任务索引](ai-docs/task-index.md)。

| 工作 | 入口 |
| --- | --- |
| 产物包拆分、许可边界与 `ai-worker` 契约 | [架构总览](ai-docs/architecture/README.md) |
| 构建脚本、版本锁定、许可合规与 CI | [工程规范](ai-docs/standards/README.md) |
| LGPL / 第三方许可证合规红线 | [许可边界](ai-docs/architecture/licensing/README.md)、[许可合规规范](ai-docs/standards/licensing-compliance.md) |
| 实施、验证与独立评审 | [验证与评审](ai-docs/standards/validation-and-review.md) |
| 注释、公共接口与上游溯源 | [注释与源码署名](ai-docs/standards/comments.md) |
| 提交、PR 与合并 | [提交规范](ai-docs/standards/commits.md) |
| 新任务与验收记录 | [任务索引](ai-docs/task-index.md)、[任务模板](ai-docs/task/_template.md) |

- 补充或扩展文档前，先查索引和相关篇目，找到该主题的权威文档。架构维护产物与运行时契约，规范维护构建、合规和 CI 约定，任务记录进度和验证。技术事实优先引用与锁定版本匹配的官方资料。
- 发现重复内容时，先核对并合并到权威文档，删掉重复段落，其他位置保留必要的摘要并链接到原处。遇到相互冲突的描述，先依据实现、已记录的决策或上游文档核实，再同步受影响的引用。
- 文档长到难以定位或维护时，按主题或契约拆成专题页。原入口保留简短总览和索引，同时更新所有受影响的相对链接。
- 新任务使用 `ai-docs/task/NNN-kebab-case.md` 并登记在索引，采用下一个未使用的编号。任务记录受影响的契约、成功与失败路径、已运行的检查和结果。
- 主代理先确定接口、产物格式、许可边界和验收标准，再按互不重叠的文件范围委派批量迁移或独立修复。按[独立评审流程](ai-docs/standards/validation-and-review.md#独立评审流程)选择相关领域并执行只读检查和独立终审。豁免须在任务中记录适用条件和验证结果。
- 第一方源码与脚本的解释性注释、文档注释用中文，命令、编译标志、API 和路径保留原标识符。具体写法见[注释规范](ai-docs/standards/comments.md)。
- **严守协议合规红线**：本仓库采用 [Apache License 2.0](LICENSE)，必须可供组织内宽松协议或闭源项目安全复用。FFmpeg 构建严禁开启 `--enable-gpl` 或 `--enable-nonfree`，必须以 LGPL 动态链接库形式分发，并在产物包内附带完整 `THIRD_PARTY_LICENSES/`；禁止从 `aoidos-echo` 等 GPLv3 仓库反向合入代码。
- 上游依赖（FFmpeg、`libass`/HarfBuzz/FreeType/FriBidi、`whisper.cpp`、`llama.cpp`、Silero VAD）的版本与 commit 统一锁定在 `manifests/`，每次发布必须附带含 ABI 主版本号的 `manifest.json` 与 `SHA256SUMS`，供下游 `sdk-lock.toml` 锁定校验。
