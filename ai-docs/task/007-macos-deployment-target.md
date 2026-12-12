# 007 — 明确 macOS arm64 部署目标与 SDK v0.1.4 发布

- 状态：`implemented`
- 依赖：[004](004-release-manifest-and-ci.md)、[005](005-gpu-backends-and-release.md)、[006](006-av1-software-decoding.md)

## 目标与范围

SDK v0.1.3 在 macOS 26 构建机上沿用了编译器的默认部署目标。抽检媒体库和两个 Worker 的 Mach-O 头均标注最低版本 26.0。v0.1.4 为 macOS arm64 构建设置独立于 Runner 的部署目标，保持 ABI 1 和原有运行时包布局。

## 设计与实施

- 统一将 macOS arm64 的构建目标设为 macOS 14.0。媒体构建向 Clang、Meson、FFmpeg configure 和 CMake 传递部署目标，GGML 和双 Worker 将该版本传给离线 Metal 编译路径。锁定上游默认嵌入源码并在运行时编译，早期系统的 Metal 运行结果由真机测试确认。
- 在创建归档前读取媒体动态库、GGML 后端和 Worker 可执行文件的 Mach-O 加载命令。发现非 arm64 文件、无 macOS 部署声明或部署版本高于 14.0 时中止打包。
- 以锁定的 Whisper 上游建议的 macOS Sonoma 为本次目标。macOS 14 与更早系统的实际推理兼容性尚待验证。[Whisper v1.9.2](https://github.com/ggml-org/whisper.cpp/tree/v1.9.2#core-ml-support)

## 验收与验证

- [x] 三平台构建参数、合规检查和清单自检通过。
- [ ] macOS arm64 四类归档均通过部署版本检查，以及现有媒体、Metal 后端和 Worker 冒烟。
- [ ] GitHub 发布 v0.1.4 并核对归档 SHA-256 和 ABI 主版本。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| 三平台构建 dry-run、Ruff、ty、合规、清单自测 | 配置可用，版本锁定和许可边界完整 | 通过 |
| Linux 本地双 Worker | 版本 0.1.4、ABI 1、IPC 二进制帧与 JSONL | 两个独立模式构建、打包和冒烟通过 |
| 本地归档门禁 | 14.0 arm64 可打包，拒绝 26.0、非 macOS、非 arm64 和损坏头 | 通过；v0.1.3 四种 macOS 归档的 40 个 Mach-O 均解析为 26.0 |
| GitHub CI 和 Release SDK | 构建三端归档并发布 v0.1.4 | 待执行 |
