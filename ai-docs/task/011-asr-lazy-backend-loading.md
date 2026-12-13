# 011 — ASR 握手延迟加载动态后端

- 状态：`implemented`
- 依赖：[008](008-asr-vad-mode.md)

## 目标与范围

SDK v1.0.0 的 macOS arm64 构建在 ASR Worker 的 VAD 冒烟验证中超时。该用例配置了模型路径并关闭 VAD，只发送 `ControlHello` 与 `Shutdown`。Worker 此时仍会在进入 IPC 循环前探测动态后端。[失败作业](https://github.com/Aoidos-Games/aoidos-sdk/actions/runs/49013806021/job/150759154944)

## 设计与实施

在首条有效音频请求时探测 ASR 动态后端。模型加载失败后可再次提交请求，进程会复用已注册的后端。握手仍返回配置的推理与 VAD 状态，启用 VAD 且缺少 Silero 权重时仍在启动阶段报错。IPC 行为见 [Worker 架构](../architecture/ai-worker/README.md#推理请求)。

## 验收与验证

- 保留默认、`on`、`off` 和非法 VAD 模式校验。
- 打包 Silero 之前，已配置模型且关闭 VAD 的 Worker 应完成握手和退出，日志只包含对应的启动和退出事件。
- PR 通过三平台 Worker 验收后合并，从合并后的 `main` 构建并发布 SDK v1.0.0。
