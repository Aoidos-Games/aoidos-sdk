# 架构索引

`aoidos-sdk` 负责构建并分发跨平台原生多媒体与 AI 运行时产物包。架构契约按板块维护，不绑定具体任务编号。实现状态统一见[任务索引](../task-index.md)。

| 板块 | 内容 |
| --- | --- |
| [模块化产物与目录](artifacts/README.md) | 目标平台矩阵、产物包拆分、`manifest.json` / `SHA256SUMS` 与目录规划 |
| [许可边界](licensing/README.md) | Apache-2.0 定位、LGPL FFmpeg 动态库红线与 `THIRD_PARTY_LICENSES/` |
| [AI Worker Sidecar](ai-worker/README.md) | Silero VAD + `whisper.cpp` + `llama.cpp` 集成、`GGML_BACKEND_DL` 与降级契约 |
