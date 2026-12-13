# 012 — CMake 组件构建与统一版本发布

- 状态：`implemented`
- 依赖：[004](004-release-manifest-and-ci.md)、[011](011-asr-lazy-backend-loading.md)

## 目标与范围

迁移到 CMake SDK 构建入口。每个依赖拥有单独安装树、归档和可重建的 CD 作业。所有归档发布到同一版本 Release，首次为 `aoidos-sdk v1.0.0`。保留 ABI 1 与 Worker 帧协议。老版本的组合归档使用方需按发布清单组装独立归档。

## 设计与实施

组件、依赖和消费方式见[产物架构](../architecture/artifacts/README.md)。CI 按媒体、ASR、LLM 与 GGML 路径触发，手动运行独立排队。同名资产替换、版本锁与发布队列见[持续集成与发布流](../standards/ci.md)。组件安装树与归档编排参考 [Jack-Lab-at-EIT/sdk-packaging](https://github.com/Jack-Lab-at-EIT/sdk-packaging/tree/59ae40bba88af762b7788ba74a5e48b08a93d2a4/tools/sdk)。仓库的 Python 环境仅运行 `cmake-format`，上游继续使用各自的构建系统。

## 验收与验证

- [x] CMake 校验许可、锁定提交、发布清单及不完整矩阵拒绝路径。
- [x] Linux 上编译双 Worker 并完成 IPC 冒烟。验证 ASR VAD 关闭时的握手和模型加载失败后重试。
- [x] Linux 上用新编译的桥库验证 AV1 8/10 位、Seek、公共时间原点和独立音视频片尾。
- [x] 模拟首发后再次上传两个组件，验证同名替换后的资产摘要。
- [x] Linux 独立 GGML 从锁定子项目完成归档，构建日志不含 llama.cpp 引擎编译。
- [x] GPT-6.3 Astra High 独立终审。复核 Windows 构建路径和 Unicode 冒烟、macOS 部署目标、GPU 模块门禁以及归档元数据。
- [x] macOS PR 作业通过 ASR 新握手验证。Windows 媒体首次运行定位到 Meson 路径传递问题，已在工具链动作中导出实际可执行文件路径。[PR #18](https://github.com/Aoidos-Games/aoidos-sdk/pull/18)
- [ ] Linux 原生构建通过，三平台 PR 检查和独立评审通过。
- [ ] 完成合并并发布 v1.0.0，验收 Release 组件矩阵与摘要。
