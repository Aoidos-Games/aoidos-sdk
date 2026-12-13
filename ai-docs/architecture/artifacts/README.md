# 模块化产物与目录规划

## 目标平台矩阵

GitHub Actions 矩阵统一构建并发布以下 3 个目标平台（不支持 macOS Intel / `macos-x64`）：

- `win-x64`（Windows x86_64）
- `linux-x64`（Linux x86_64）
- `macos-arm64`（macOS Apple Silicon）

## 模块化产物包（GitHub Release）

每个 Release 按职责拆分为独立归档，便于消费方按需拉取与插件化分发：

| 产物包 | 包含内容 | 许可证边界 |
| --- | --- | --- |
| `ffmpeg`、`dav1d` | FFmpeg 的 LGPL 动态库和头文件，以及独立 dav1d 静态库开发包。FFmpeg 已静态集成 dav1d | LGPL、BSD-2-Clause |
| `libass`、`harfbuzz`、`freetype`、`fribidi` | 字幕渲染、文本塑形、字形光栅化和双向文本排版动态库及开发文件 | ISC、MIT、FTL、LGPL |
| `media-bridge` | Aoidos C99 媒体桥动态库和头文件，依赖同版本的 `ffmpeg` 包 | Apache-2.0 |
| `aoidos-sdk-ggml-<target>` | `ggml-base`、`ggml-cpu`、`ggml-vulkan`（Win/Linux）、`ggml-metal`（macOS）动态后端与许可证文件 | MIT |
| `aoidos-sdk-ggml-cuda-<target>` | Linux 的独立 CUDA 插件（按需构建，与 LLM Worker 的 GGML ABI 配套） | MIT / CUDA 运行时重分发条款 |
| `asr-worker`、`llm-worker` | 两个独立 Worker 可执行文件 | Apache-2.0 |
| `whisper-cpp`、`llama-cpp`、`silero-vad` | 两种推理引擎和各自 ABI 匹配的 GGML 运行库，以及单独的 Silero VAD 权重 | MIT |
| `manifest.json` + `SHA256SUMS` | 记录 SDK Release 版本、ABI 主版本号、上游锁定 commit、目标平台、产物文件名、字节大小与 SHA-256 | 供下游 `sdk-lock.toml` 与 `cargo xtask fetch-sdk` 自动拉取校验 |

归档名为 `aoidos-sdk-<组件>-<target>.zip`（Windows）或 `aoidos-sdk-<组件>-<target>.tar.gz`（Linux 和 macOS）。消费方从同一 Release 选取匹配平台包，校验摘要后，将所选归档内的 `bin/`、`lib/`、`include/` 和 `models/` 放到各自运行前缀下。`manifest.json` 的 `package_dependencies` 记录配套包。Worker 前缀应分别组装，Whisper 和 llama.cpp 的 GGML 动态库具有不同 ABI。

从 v0.1.x 迁移时，媒体安装树由 `ffmpeg`、`media-bridge`、`libass` 及 libass 的依赖包组装。ASR 前缀由 `asr-worker`、`whisper-cpp` 和 `silero-vad` 组装，LLM 前缀由 `llm-worker` 和 `llama-cpp` 组装。每个独立包附带许可证和上游锁定清单。ABI 1 和 Worker IPC 帧格式继续有效。

## AV1 软件解码

FFmpeg 包将 dav1d 静态链接进动态 `libavcodec`。C99 桥显式选用 dav1d，视频继续经 ABI 1 的接口输出 RGBA8。FFmpeg API 保留平台硬件解码组件，是否启用取决于调用方。

## C99 媒体时间轴

媒体桥使用容器起点作为播放时间轴的零点，音视频共享同一参考点，保留轨道间的时间差。定位参数也以该时间轴的微秒数为单位。音视频各自推进到轨道末尾，读取已结束的短轨不会截断另一轨。AI 预读只解码音频。

## 仓库职责边界与目录规划

- **纯原生构建仓**：`aoidos-sdk` 只存放 CMake/构建脚本、纯 C++ Sidecar 源码（`aoidos-asr-worker` / `aoidos-llm-worker`，AI 侧零 Rust FFI）与跨平台 CI 打包逻辑，不混入 Rust 业务依赖，便于组织内多语言项目复用。
- **FFI 边界**：需要进程内 Rust FFI 的仅有 FFmpeg 与 `libass` 两个纯 C 库；`aoidos-sdk` 提供动态库、C 头文件与可选 CI 预生成的 `bindgen` `bindings.rs`，所有 Rust `unsafe` 封装（薄 `extern "C"` / 预生成 `bindgen`，不使用 `cxx`）统一收口在 `aoidos-kit`（`aoidos-media`），确保 `aoidos-echo` 零裸 FFI 且无需本机 `libclang`/C++ 编译器。

```text
aoidos-sdk/
├── .github/workflows/          # 三平台 CI 构建与 Release 发布流
├── CMakeLists.txt              # CMake 依赖构建入口
├── cmake/sdk/                  # 组件构建、归档和发布清单
├── pyproject.toml              # uv 管理的 cmake-format
├── workers/
│   ├── asr-worker/             # aoidos-asr-worker 源码（纯 C++：Silero VAD + whisper.cpp + 二进制帧 IPC）
│   └── llm-worker/             # aoidos-llm-worker 源码（纯 C++：llama.cpp / NMT + 二进制帧 IPC）
├── manifests/                  # 上游版本锁定清单（FFmpeg / libass / whisper.cpp / llama.cpp / Silero VAD commit）
└── THIRD_PARTY_LICENSES/       # 上游组件许可证汇总
```
