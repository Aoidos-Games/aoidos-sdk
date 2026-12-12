# 005 — 可验证的跨平台 GPU 后端与 SDK 0.1.2 发布

- 状态：`in-progress`
- 依赖：[002 — 动态后端](002-ggml-dynamic-backends.md)、[003 — Worker](003-ai-worker-sidecar.md)、[004 — 发布流](004-release-manifest-and-ci.md)

## 目标与范围

让 Windows 和 Linux 的基础包携带可用的 Vulkan 插件，Apple Silicon 保留原生 Metal。统一构建验收，明确 Linux 的按需 CUDA 产物。SDK 发布版本升级至 `0.1.2`，ABI 主版本保持 1。FFmpeg 更新至同一 7.1 系列的 7.1.5，libass 更新至 0.17.5。所有组件记录上游标签对应的提交，构建复用缓存前校验提交与工作区。

## 设计与实施

- Windows 在 PR 与发布使用同一 Vulkan 安装步骤，验证安装包摘要、头文件、导入库及着色器编译器。媒体包加载原生桥和 libass，执行 FFmpeg 的运行时 LGPL 校验。已知会影响 MSVC 链接的编译器缓存从 Worker 构建路径隔离。
- 为 `ggml` 和双 Worker 的构建加入 GPU 插件归档校验。完整发布要求每个平台具备四个基础归档，并分别核验包名、大小和 SHA-256。
- 采用[平台 GPU 工具链](../standards/build-and-packaging.md#gpu-工具链)。Linux 的 CUDA 按需构建并打包为与 LLM Worker 配套的插件。

## 验收与验证

- [x] 三平台 CI 成功构建并验证配套 GPU 插件、CPU 后端和 Worker IPC。
- [x] Linux 的可选 CUDA 归档通过工具链和包校验。
- [ ] 正式 Release 的基础归档完整，`manifest.json` 和 `SHA256SUMS` 与产物一致。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| `scripts/generate-manifest.py --self-test` | 拒绝部分基础发布、重复包及非法名称，接受合法的可选 CUDA 包 | 本地通过 |
| 双 Worker CMake 独立构建 | `--version` 与清单均为 `0.1.2`，帧自测通过 | Linux 本地通过 |
| Linux 原生 GCC/Vulkan 双 Worker | 真正编译 Whisper 与 llama，包内都有 Vulkan 模块和上游锁，通过 IPC 冒烟 | 本机 GCC 16，6 路并行，冷构建 4 分 16 秒 |
| libass 0.17.5 与 Meson 1.3.2 | 使用新 feature 参数配置并编译本地共享库 | Linux 本地通过，首次候选失败的参数已替换，本机测试关闭了 ASM |
| 三平台 Worker CI | 验证平台构建、GPU 插件打包、CPU 启动与 IPC | 通过 |
| 支持 Vulkan、Metal 或 CUDA 的对应硬件 | 验证实际识别与翻译、资源占用与回退 | 待实机 |

## 结果与剩余项

上一轮 Linux 发布的两个基础 Worker 已编译通过，可选 CUDA 步骤因未装 `nvml.h` 失败。macOS 发布作业在分配 Runner 前被取消。Windows 的基础 Worker 通过无缓存 MSVC 配置构建。记录见 [SDK v0.1.1 发布构建](https://github.com/Aoidos-Games/aoidos-sdk/actions/runs/48840161581)。

首轮候选构建中的 Windows Runner 提供 Visual Studio 2026，固定选择 2022 的步骤在编译前终止。Linux 的 libass 0.17.5 已将测试与开发工具切为 Meson feature，构建参数统一使用 `disabled`。

macOS Worker CI 编译并安装了 `libggml-metal.so`。归档校验接受 Darwin MODULE 的 `.so` 后缀，依赖路径检查同时覆盖 `.so` 和 `.dylib`。

修复 VS 选择后，Windows 候选媒体包通过原生 DLL 运行时检查。标准 Windows CI 已编译并安装两个 Vulkan Worker，后一个 Worker 的 DLL 校验报 WinError 127。校验改为每个包启动独立进程，避免 ASR 与 LLM 的同名 GGML 依赖共享 Windows 进程加载表。

第二轮候选的 Linux（含 CUDA）与 macOS 发布构建成功。Windows 制作了媒体、Vulkan 和双 Worker 归档，NVIDIA CUDA 网络安装器在进入编译前退出。后续 Windows 专项候选使用 SHA-256 校验的组件 ZIP，通过工具链安装与基础归档构建。完整 CUDA 编译耗时过长，专项候选已取消。正式发布矩阵保留 Windows Vulkan、Linux Vulkan 和可选 CUDA，以及 macOS Metal。[三平台候选](https://github.com/Aoidos-Games/aoidos-sdk/actions/runs/48863648127) · [Windows CUDA 候选](https://github.com/Aoidos-Games/aoidos-sdk/actions/runs/48916813752)
