# 双独立 AI Worker 架构与 IPC 协议（规划）

## 双独立 Sidecar 拆分定位

AI 推理 Sidecar 拆分为**两个独立原生可执行文件**，各自携带独立运行目录：

1. **`aoidos-asr-worker`**：集成 **Silero VAD（CPU，不占显存）** + **`whisper.cpp`（ASR）**。
2. **`aoidos-llm-worker`**：集成 **`llama.cpp`（离线翻译）** 与轻量 NMT。

### 拆分收益

- **彻底消除 `ggml` 版本对齐负担**：上游 `whisper.cpp` 与 `llama.cpp` 的 `ggml` 提交进度经常不一致，拆分后各自独立升级，互不牵连。
- **精细化显存独立调度**：在 4–6 GB 独显或 8 GB 统一内存设备上，可由主进程分别指定两 Worker 后端（例如 `asr-worker` 占满 GPU，`llm-worker` 走 CPU 或按剩余显存设置 `n_gpu_layers`），且单模型 OOM 崩溃互不影响。

## 动态后端加载（`GGML_BACKEND_DL`）

- 两个 Worker 均开启 `GGML_BACKEND_DL`，主可执行文件不硬链接 GPU 驱动库。
- 启动时按优先级探测加载可用后端：`ggml-cuda`（可选插件） -> `ggml-vulkan`（Win/Linux）或 `ggml-metal`（macOS） -> `ggml-cpu`（AVX2 / NEON 兜底）。
- GPU 后端加载失败或设备探测异常时记录 JSONL 诊断并无崩溃回退至下一优先级后端。

## `stdin` / `stdout` 二进制帧 IPC 协议

- **传输通道**：父子进程 **`stdin` / `stdout` 管道**传输二进制帧，**`stderr`** 专用于结构化日志（JSON Lines）。
  - 16kHz `f32` 单声道音频码率仅约 64 KB/s，管道零端口冲突、无临时 Socket 文件，主进程退出时由操作系统自动通过管道 EOF 触发子进程回收。
- **帧格式**：`[u32_le payload_len][u8 frame_type][payload bytes]`
  - **控制/文本帧**：`postcard` 或 `MessagePack` 序列化（`InitBackend`、`LoadModel`、`CancelJob`、`AsrSegment`、`TranslateBatch`、`HealthPing`）。
  - **音频数据帧**：原始 `f32` PCM 字节流直接传输，零序列化开销。
- **CLI 离线验证模式**：两个 Worker 均支持独立 CLI 验证入口，用于阶段一跑通 16kHz 音轨 -> Silero VAD -> Whisper -> 翻译输出 `.srt`，实测 **RTF < 0.3** 与显存峰值基线。


## 推理请求

发布版本的 ASR Worker 接受 `--model`、`--vad-model`、`--source-language` 和 `--cpu`。默认 VAD 权重位于包内 `models/`，校验摘要锁定在上游清单中。`AsrSegment` 返回 JSON `segments` 数组，元素含 `start_ms`、`end_ms` 和 `text`，时间戳相对于该 PCM 块。

LLM Worker 接受 `--model` 和 `--gpu-layers`。`TranslateBatch` 接收带 `source_language`、`target_language`、`lines`、`context` 与 `glossary` 的 JSON。`TranslateResult` 返回 `lines` 数组。若模型未保持区间分隔符导致行数不符，宿主按原时间轴逐句重试。

`ControlHello` 的 `inference` 表示当前进程已配置真实推理。模型在首条业务请求时加载，错误通过 `Error` 帧返回。`CancelJob` 在空闲时可接收，宿主可终止正在处理同步请求的进程以抢占，并按代际过滤旧结果。可选 CUDA 插件包与 LLM 的同版本 GGML ABI 配套，由宿主通过 `AOIDOS_GGML_PLUGIN_DIR` 指明插件目录。
