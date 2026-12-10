# aoidos-sdk

`aoidos-sdk` 是 Aoidos-Games 组织的跨平台原生多媒体与 AI 运行时预编译分发仓库（Apache-2.0），通过 GitHub Actions 矩阵构建并发布 `win-x64`、`linux-x64`、`macos-arm64` 模块化产物包（精简 LGPL FFmpeg + ISC `libass`、`ggml` 动态后端、`aoidos-asr-worker`、`aoidos-llm-worker`），供 `aoidos-echo` 及组织内其他应用通过 `sdk-lock.toml` 按需拉取消费。

> 当前仓库已完成 Stage 1 基础设施（`manifests/upstream.json`、许可与清单门禁脚本、三平台构建入口与 CI 工作流），正按[任务索引](ai-docs/task-index.md)推进三平台原生构建与双 Sidecar 落地。Python 构建与校验脚本统一由 `uv` 管理（`uv run python scripts/...`）。

| 入口 | 内容 |
| --- | --- |
| [架构设计](ai-docs/architecture/README.md) | 模块化产物包、LGPL 协议边界与双独立 AI Worker Sidecar 架构 |
| [工程规范](ai-docs/standards/README.md) | 跨平台构建打包、许可合规门禁、评审、提交与 CI |
| [任务索引](ai-docs/task-index.md) | 分阶段实施顺序与验收标准 |
| [仓库协作指南](AGENTS.md) | 在仓库中工作时的文档入口和变更约定 |
| [Apache License 2.0](LICENSE) | 仓库许可证（`Apache-2.0`） |
