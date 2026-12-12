# 006 — 三平台 AV1 软件解码与 SDK 0.1.3 发布

- 状态：`done`
- 依赖：[001](001-ffmpeg-lgpl-builds.md)、[004](004-release-manifest-and-ci.md)、[005](005-gpu-backends-and-release.md)

## 目标与范围

SDK v0.1.2 的 FFmpeg 7.1.5 注册了原生 AV1 解码器。该解码器依赖硬解能力，软件环境无法取得可解码的像素格式。SDK v0.1.3 在媒体归档内提供可移植的 AV1 软件解码，同一消费者继续使用 ABI 1。

## 设计与实施

- 锁定 dav1d 1.5.5，对 x86_64 和 ARM64 启用上游汇编优化。静态库在构建时并入 LGPL 动态 `libavcodec`，BSD-2-Clause 许可证随媒体归档分发。
- C99 桥以 `libdav1d` 解码 AV1，保留原有 RGBA8 帧布局。FFmpeg 的原生 AV1 与平台硬解组件仍可经 FFmpeg 自身 API 使用。
- PR 与发行矩阵从归档解包后加载 C99 桥，分别验证 8/10 位片源产出带正确 PTS 的所有帧，解码至 EOF，Seek 后再次定位和解码。测试片源由 FFmpeg 生成，随仓库附生成命令。

## 验收与验证

- [x] Linux x64、Windows x64 和 macOS ARM64 媒体归档均通过软件 AV1 测试。
- [x] Linux Echo 现有测试通过 SDK ABI 1 呈现 1080p 10 位 AV1 并完成 Seek。
- [x] GitHub Release 发布 v0.1.3，并核对清单、全部归档 SHA-256 与 ABI 主版本。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| 官方 v0.1.2 的 Linux 媒体包运行 `scripts/smoke-media.py` | 能复现软件 AV1 失败 | 首帧解码返回 `-38`，FFmpeg 报告缺少可用硬件像素格式 |
| `scripts/build-media.py --target <target> --dry-run` | 三平台锁定并启用 dav1d | 三平台通过 |
| Linux 预验，锁定 FFmpeg 7.1.5 源码、系统 dav1d 1.5.5 与新 C99 桥 | 8 位 MP4、10 位 MKV、H.264/HEVC 回归及 Echo 1080p 10 位 AV1 取帧和 Seek | 通过，正式静态归档另验 |
| Ubuntu 24.04 完整 Linux 本地归档 | dav1d 静态并入动态 FFmpeg，解包后可验证 AV1，并保留许可证和可迁移元数据 | 8/10 位均通过。pkg-config 指向解包路径，动态依赖中无系统 dav1d |
| 两个新的 Ubuntu 24.04 容器执行 Worker APT 缓存流程 | 使用相同缓存键，跳过第三方源；再次安装可复用已下载归档 | 首次 12.2 MB，复用后 0 B |

## 结果与剩余项

[SDK v0.1.3](https://github.com/Aoidos-Games/aoidos-sdk/releases/tag/v0.1.3) 已从 `26c1c9477ef41e7b438660f7379101e040ef74e5` 发布。三平台媒体归档在正式 CD 验证了 8 位 MP4 和 10 位 MKV 软件解码。发布清单与 GitHub 的 13 个二进制归档 SHA-256 一致，包含 Linux CUDA 插件。[正式 CD](https://github.com/Aoidos-Games/aoidos-sdk/actions/runs/48947240406)

SDK 归档与 C99 桥的契约见[模块化产物](../architecture/artifacts/README.md#av1-软件解码)。硬件探测及 NV12/P010 直通依赖后续 SDK 接口和下游适配。
