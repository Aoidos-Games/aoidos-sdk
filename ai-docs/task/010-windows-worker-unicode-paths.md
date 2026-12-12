# 010 — Windows 推理 Worker 支持 Unicode 路径

- 状态：`implemented`
- 依赖：[003](003-ai-worker-sidecar.md)、[008](008-asr-vad-mode.md)

## 目标与范围

Windows 系统使用非 UTF-8 代码页时，两个 Worker 接收命令行中的模型目录或加载安装目录内的动态后端可能改变路径文本。SDK 评审确认现有窄字符入口与上游推理引擎期望的 UTF-8 路径格式存在差异。

## 设计与实施

以 Windows Unicode 命令行和原生路径接口为来源，在向上游加载接口传递路径前统一使用其 UTF-8 约定。保持双 Worker IPC 与 ABI 1 兼容。参见 [Windows Unicode 命令行说明](https://learn.microsoft.com/en-us/windows/win32/api/processenv/nf-processenv-getcommandlinea)。

## 验收与验证

- [ ] Windows 构建传入包含 Unicode 字符的模型路径时保留原始文本。
- [ ] ASR 发现包内 VAD 权重和两个 Worker 搜索动态后端时支持 Unicode SDK 路径。
- [ ] Linux 和 macOS 构建保留现有命令行和推理行为。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| Windows Worker 构建冒烟 | Unicode 路径和二进制 IPC 验证通过 | 待 CI |
| Linux 本地双 Worker、Whisper Turbo 与 Hy-MT2 | 真实推理和 ABI 1 保持可用 | ASR 对照验证通过；LLM 从中文目录加载模型并返回中文译文 |

## 结果与剩余项

在三平台 SDK 归档门禁中验证。Windows 冒烟使用含中文的模型路径。锁定的 Whisper Windows 加载器对辅助平面字符（例如部分 emoji）仍存在上游兼容限制，真实模型的桌面验收需要 Windows 安装环境。
