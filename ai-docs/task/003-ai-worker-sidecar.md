# 003 — `aoidos-asr-worker` 与 `aoidos-llm-worker` 原型与离线验证

- 状态：`planned`
- 依赖：[002 — `ggml` 动态后端与可选 CUDA 插件构建](002-ggml-dynamic-backends.md)

## 目标与范围

在 `workers/asr-worker/`（Silero VAD + `whisper.cpp`）与 `workers/llm-worker/`（`llama.cpp`）中基于 `GGML_BACKEND_DL` 实现双独立 Sidecar 的 CLI 离线推理验证模式与 `stdin`/`stdout` 二进制帧 IPC 协议框架，完成 16kHz Mono 音轨 -> Silero VAD -> Whisper -> 翻译输出 `.srt` 的端到端验证，并实测 RTF < 0.3 与显存占用基线。

## 设计与实施

- 遵循[AI Worker Sidecar 架构](../architecture/ai-worker/README.md)。
- GPU 后端探测失败或不可用时自动降级至 `ggml-cpu`（AVX2 / NEON）。

## 验收与验证

- [ ] CLI 离线验证跑通：输入 16kHz 音频输出合法双语 `.srt`。
- [ ] 目标硬件档位实测 RTF < 0.3，并记录显存峰值与测试硬件配置。
- [ ] 无 GPU 环境下自动回退 `ggml-cpu` 且不崩溃。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| `aoidos-asr-worker --version`、`aoidos-llm-worker --version` 与 CLI 推理测试 | 退出码 0，输出合法 `.srt` | 未执行 |

## 结果与剩余项

待 002 完成后启动。
