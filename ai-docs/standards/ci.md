# 持续集成与发布流

| 工作流 | 触发和职责 |
| --- | --- |
| `ci.yml` | 检查 CMake 格式、许可和发布清单 |
| `ci-media.yml`、`ci-asr.yml`、`ci-llm.yml`、`ci-ggml.yml` | 监听各自的构建和源码路径，可独立手动触发，在三平台验证对应组件 |
| `release.yml` | 版本标签推送或手动触发。读取锁定清单并调用所选组件的构建与发布作业 |
| `release-cuda.yml` | 单独手动触发 Linux CUDA 构建。通过验收后补充到同版本的已有 Release |
| `build-sdk-component.yml` | 在各自独立的矩阵中构建一个组件。归档校验通过后上传该组件的 Actions 产物 |
| `release-sdk-component.yml` | 从已核验的源提交构建组件，将该组件各平台的归档加入共享版本 Release |

手动发布在 `main` 上运行 `Release SDK`，选择 `component` 并启用 `publish_release`。已有版本标签是复建的源提交。若该版本尚无标签，首次发布以构建提交创建标签，例如 `v1.0.0`。所有组件均使用标题 `aoidos-sdk v1.0.0` 的同一 Release。再次发布同一组件时替换同名资产，然后以 GitHub 上的归档摘要重建 `manifest.json` 和 `SHA256SUMS`。

各 CI 工作流使用独立的并发组，手动触发拥有各自的运行组。公共构建和锁定清单变更触发受影响的矩阵。ASR 和 LLM 各自在一个 CMake 构建目录内复用引擎安装树，单独验证 GGML 时只编译锁定的 GGML 子项目。

构建作业可以并发，每个 SDK 版本的上传作业队列串行执行。单组件发布只依赖该组件的适用平台验收。选择 `all` 时，基础组件全部构建成功后上传并校验完整三平台矩阵和 Release 清单。CUDA 通过 `Release CUDA` 单独构建和发布，发布前须有同版本的基础 Release。

顶层工作流仅给发布作业写入权限。构建、归档及分发遵守[许可合规规范](licensing-compliance.md)。Linux 使用发行版签名 APT 源，媒体配置使用 Clang，Worker 与引擎编译可启用 GCC/ccache。Windows 媒体配置使用 clang-cl，GGML 与 Worker 使用 x64 MSVC。macOS 使用 Xcode 工具链。
