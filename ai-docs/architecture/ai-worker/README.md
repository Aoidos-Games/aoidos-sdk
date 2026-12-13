# 双独立 AI Worker 架构与 IPC 协议

## 双独立 Sidecar 拆分定位

AI 推理 Sidecar 拆分为**两个独立原生可执行文件**，各自携带独立运行目录：

1. **`aoidos-asr-worker`**：集成 **Silero VAD（CPU，不占显存）** + **`whisper.cpp`（ASR）**。
2. **`aoidos-llm-worker`**：集成 **`llama.cpp`（离线翻译）** 与轻量 NMT。

### 拆分收益

- **彻底消除 `ggml` 版本对齐负担**：上游 `whisper.cpp` 与 `llama.cpp` 的 `ggml` 提交进度经常不一致，拆分后各自独立升级，互不牵连。
- **精细化显存独立调度**：在 4–6 GB 独显或 8 GB 统一内存设备上，可由主进程分别指定两 Worker 后端（例如 `asr-worker` 占满 GPU，`llm-worker` 走 CPU 或按剩余显存设置 `n_gpu_layers`），且单模型 OOM 崩溃互不影响。

## 动态后端加载（`GGML_BACKEND_DL`）

两个 Worker 通过 `GGML_BACKEND_DL` 加载各自 ABI 兼容的后端。Windows 和 Linux 的基础包附带 Vulkan，Apple Silicon 的基础包附带原生 Metal。两种平台包都内置兼容的 CPU 后端。

宿主沿用同一套推理协议，ASR 可用 `--cpu` 指定 CPU，LLM 可用 `--gpu-layers 0` 指定 CPU。GPU 模型初始化失败时，Worker 记录 JSONL 诊断并重试 CPU。实际 GPU 可用性受驱动和模型影响。

Linux 可按需构建配套 LLM 的 CUDA 插件。CUDA 依赖 NVIDIA 显卡和配套 CUDA 运行时，插件从 `AOIDOS_GGML_PLUGIN_DIR` 加载。安装匹配的 CUDA Runtime 和 cuBLAS，确保动态加载器可以发现这些库。GPU 支持、工具链和发布矩阵见[构建与打包规范](../../standards/build-and-packaging.md#gpu-工具链)。

## `stdin` / `stdout` 二进制帧 IPC 协议

- **传输通道**：父子进程 **`stdin` / `stdout` 管道**传输二进制帧，**`stderr`** 专用于结构化日志（JSON Lines）。
  - 16kHz `f32` 单声道音频码率仅约 64 KB/s，管道零端口冲突、无临时 Socket 文件，主进程退出时由操作系统自动通过管道 EOF 触发子进程回收。
- **帧格式**：`[u32_le payload_len][u8 frame_type][payload bytes]`
  - **控制/文本帧**：`ControlHello`、`AsrSegment`、`TranslateBatch` 和 `TranslateResult` 使用 UTF-8 JSON；`Ping` 原样回显载荷，`CancelJob` 和 `Shutdown` 使用空载荷。
  - **音频数据帧**：原始 `f32` PCM 字节流直接传输，零序列化开销。
- **CLI 离线验证模式**：两个 Worker 均支持独立 CLI 验证入口，用于阶段一跑通 16kHz 音轨 -> Silero VAD -> Whisper -> 翻译输出 `.srt`，实测 **RTF < 0.3** 与显存峰值基线。


## 推理请求

发布版本的 ASR Worker 接受 `--model`、`--vad-model`、`--source-language` 和 `--cpu`。默认 VAD 权重位于包内 `models/`，校验摘要锁定在上游清单中。`AsrSegment` 返回 JSON `segments` 数组，元素含 `start_ms`、`end_ms` 和 `text`，时间戳相对于该 PCM 块。

`AOIDOS_ASR_VAD_MODE` 可为 `on` 或 `off`，未设置时启用检测。关闭时直接识别传入的 PCM，显式或默认的 VAD 权重都不会载入。ASR `ControlHello` 的 `vad_enabled` 返回配置的生效值，宿主可据此确认关闭请求。旧 Worker 的握手可能缺少此字段。

LLM Worker 接受 `--model` 和 `--gpu-layers`。`TranslateBatch` 接收带 `source_language`、`target_language`、`lines`、`context` 与 `glossary` 的 JSON。`TranslateResult` 返回 `lines` 数组。若模型未保持区间分隔符导致行数不符，宿主按原时间轴逐句重试。

Windows Worker 从 Unicode 命令行读取模型路径。模型、自动发现的 VAD 权重及动态后端路径按各推理引擎约定传入 UTF-8。锁定的 Whisper Windows 模型加载器仍受上游字符转换限制，实际路径兼容性见[任务 010](../../task/010-windows-worker-unicode-paths.md)。

`ControlHello` 的 `inference` 表示当前进程已配置真实推理。模型在首条业务请求时加载，错误通过 `Error` 帧返回。ASR 的动态后端探测也在首条有效音频请求时执行。`CancelJob` 在空闲时可接收，宿主可终止正在处理同步请求的进程以抢占，并按代际过滤旧结果。GPU 后端安装和强制 CPU 选项见[动态后端加载](#动态后端加载ggml_backend_dl)。
