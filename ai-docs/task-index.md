# 任务索引

按编号实施，开始任务前完成其依赖。新增任务按[模板](task/_template.md)登记。

## 状态约定

沿用组织统一任务状态词汇：

| 状态 | 含义 |
| --- | --- |
| `draft` | 缺少范围或验收条件，不能开始 |
| `planned` | 已编排，但依赖或其他明确的开始条件尚未满足 |
| `ready` | 可开始，尚无实现 |
| `in-progress` | 正在实施 |
| `implemented` | 仓库内验证已完成，外部验收待补 |
| `blocked` | 有具体阻塞和解除条件 |
| `done` | 验收完成且有证据 |
| `deferred` | 暂不排入 |
| `cancelled` | 已取消，保留编号与原因 |

## 任务队列

| 编号 | 任务 | 状态 | 依赖 | 交付 |
| --- | --- | --- | --- | --- |
| 001 | [FFmpeg (LGPL) + `libass` (ISC) 构建与合规检查](task/001-ffmpeg-lgpl-builds.md) | `implemented` | 无 | `manifests/upstream.json`、`scripts/check-compliance.py`、`scripts/build-media.py`（LGPL FFmpeg + ISC `libass` + 运行时校验）与三平台 `--dry-run` 验证 |
| 002 | [`ggml` 动态后端与可选 CUDA 插件构建](task/002-ggml-dynamic-backends.md) | `implemented` | 001 | `scripts/build-ggml.py`（`GGML_BACKEND_DL=ON`、CPU/Vulkan/Metal 后端包与独立可选 `--cuda` 插件包） |
| 003 | [双独立 AI Worker 原型与离线推理 CLI 验证](task/003-ai-worker-sidecar.md) | `implemented` | 002 | `workers/common/ipc_framing.hpp`、`workers/asr-worker/`、`workers/llm-worker/`（C++20 CMake）与 `scripts/build-workers.py`（已完成本机编译与二进制帧 IPC / `stderr` JSONL 冒烟验证） |
| 004 | [三平台 CI 矩阵与 Release 清单发布流](task/004-release-manifest-and-ci.md) | `implemented` | 001、002、003 | `uv`（Python 3.15 + `ruff` + `ty`）、`.github/workflows/ci.yml` / `release.yml`、`scripts/generate-manifest.py` 与 `THIRD_PARTY_LICENSES/`（待 PR 跑通三平台 CI） |
| 005 | [可验证的跨平台 GPU 后端与 SDK 0.1.2 发布](task/005-gpu-backends-and-release.md) | `in-progress` | 002、003、004 | Windows/Linux Vulkan、macOS Metal、Linux 可选 CUDA 及完整发布归档门禁 |
| 006 | [三平台 AV1 软件解码与 SDK 0.1.3 发布](task/006-av1-software-decoding.md) | `done` | 001、004、005 | dav1d、C99 桥 AV1、跨平台归档解码冒烟及正式 Release |
| 007 | [明确 macOS arm64 部署目标与 SDK v0.1.4 发布](task/007-macos-deployment-target.md) | `implemented` | 004、005、006 | 显式 macOS 最低目标及归档门禁，ABI 1 |
| 008 | [ASR Worker 可选语音活动检测](task/008-asr-vad-mode.md) | `implemented` | 003、006 | 每进程 VAD 设置、握手确认与 SDK v1.0.0 发布验收 |
| 009 | [媒体定位时间轴与音视频片尾完整性](task/009-media-timeline-and-track-eof.md) | `implemented` | 001、006 | 归一化媒体 PTS 与定位目标，双轨片尾解码 |
| 010 | [Windows 推理 Worker 支持 Unicode 路径](task/010-windows-worker-unicode-paths.md) | `implemented` | 003、008 | Windows Unicode 模型路径、VAD 权重和动态后端加载 |
| 011 | [ASR 握手延迟加载动态后端](task/011-asr-lazy-backend-loading.md) | `implemented` | 008 | ASR 握手与后端探测解耦，恢复 SDK v1.0.0 发布 |
| 012 | [CMake 组件构建与统一版本发布](task/012-cmake-component-release.md) | `implemented` | 004、011 | 独立依赖归档、共享 Release 与 v1.0.0 发布验收 |
| 013 | [CUDA 独立归档的外部运行时校验](task/013-cuda-runtime-validation.md) | `implemented` | 012 | 修复 CUDA 运行时依赖误判，基础发布独立于 CUDA 构建 |
| 014 | [统一委派职责与独立评审条件](task/014-review-routing.md) | `done` | 无 | 区分验证与评审，明确子代理权限和豁免依据 |
