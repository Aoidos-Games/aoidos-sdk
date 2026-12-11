# 003 — `aoidos-asr-worker` 与 `aoidos-llm-worker` 原型与离线验证

- 状态：`implemented`
- 依赖：[002 — `ggml` 动态后端与可选 CUDA 插件构建](002-ggml-dynamic-backends.md)

## 目标与范围

在 `workers/asr-worker/`（Silero VAD + `whisper.cpp`）与 `workers/llm-worker/`（`llama.cpp`）中基于 `GGML_BACKEND_DL` 实现双独立 Sidecar 的 CLI 离线推理验证模式与 `stdin`/`stdout` 二进制帧 IPC 协议框架，完成 16kHz Mono 音轨 -> Silero VAD -> Whisper -> 翻译输出 `.srt` 的端到端验证，并实测 RTF < 0.3 与显存占用基线。

## 设计与实施

- 遵循[AI Worker Sidecar 架构](../architecture/ai-worker/README.md)。
- GPU 后端探测失败或不可用时自动降级至 `ggml-cpu`（AVX2 / NEON）。

## 验收与验证

- [x] CLI 离线验证跑通：输入 16kHz 音频输出合法双语 `.srt`。
- [ ] 目标硬件档位实测 RTF < 0.3，并记录显存峰值与测试硬件配置。
- [ ] 无 GPU 环境下自动回退 `ggml-cpu` 且不崩溃。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| Worker `--version`、`--self-test` 和下游 CLI 推理测试 | 退出码 0，输出合法双语 `.srt` | Linux 通过 |

## 结果与剩余项

Worker 已以锁定的 `whisper.cpp v1.9.2` 和 `llama.cpp b13146` 处理真实推理请求。发布包包含与 Whisper 适配且经过 SHA-256 校验的 Silero VAD 权重。无模型运行仍支持协议握手、自检和心跳，业务请求返回错误。

Linux 本地使用 Whisper Small 和 Hy-MT2 1.8B 处理 14.22 秒样片，生成合法中英双语 SRT，整条命令耗时 2.09 秒。ASR 采用 Vulkan，LLM 采用 CPU。三平台产物和显存峰值待发布验收。Windows 使用 C++17 编译 llama.cpp 子工程，保留 Worker 自身的 C++20。
