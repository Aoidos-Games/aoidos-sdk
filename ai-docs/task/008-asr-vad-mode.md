# 008 — ASR Worker 可选语音活动检测

- 状态：`implemented`
- 依赖：[003](003-ai-worker-sidecar.md)、[006](006-av1-software-decoding.md)

## 目标与范围

对于唱词等容易被 Silero 过滤的片段，调用方可为当前 ASR Worker 关闭语音活动检测，并从握手确认生效值。普通语音继续沿用现有的检测配置。IPC 帧结构和 ABI 主版本保持兼容。

## 设计与实施

在 ASR 进程启动时读取 `AOIDOS_ASR_VAD_MODE`。`on` 或未设置表示启用，`off` 表示直接将整段 PCM 交给识别器。`ControlHello` 的 `vad_enabled` 返回该进程的生效模式。操作和协议契约见[双独立 AI Worker](../architecture/ai-worker/README.md)。

## 验收与验证

- [x] `on` 使用既有 VAD，`off` 可识别原先被过滤的唱词。
- [x] 既有格式的请求可正常握手。模式无效时用 JSON Lines 报错并退出，关闭时允许缺少 VAD 权重。
- [ ] 在归档发版流程中完成三平台构建、兼容性检查和清单更新。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| Linux 本地 ASR Worker 与真实 Whisper Turbo 推理 | 识别同一段 PCM 时检查 ABI、VAD 配置与返回字幕 | ABI 为 1。开启 VAD 生成 0 段字幕，关闭后生成 3 段。非法模式返回 JSON Lines 错误并以状态码 2 退出 |
| `scripts/build-workers.py` 的 IPC 冒烟 | 验证旧格式握手、默认模式、显式开关及非法值 | Linux 候选 Worker 通过，纳入三平台 Worker 构建 |
| GitHub CI 与三平台 Release 归档 | 构建并验证 SDK v1.0.0，ABI 1 | 待执行 |

## 结果与剩余项

下游使用经过 SDK 发布验收且锁定摘要的归档。Linux 本地真实模型联调已确认开关效果；三平台构建、归档兼容检查和发布仍待 SDK CI 完成。临时测试 Worker 只用于 Linux 本地联调。
