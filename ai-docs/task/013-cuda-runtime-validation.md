# 013 — CUDA 独立归档的外部运行时校验

- 状态：`implemented`
- 依赖：[012](012-cmake-component-release.md)

## 目标与范围

CUDA 编译完成后，归档校验误将 `ldd` 缩进里的制表符当成 SONAME 的一部分，拒绝了由配套 `llama-cpp` 包提供的 `libggml-base.so.1`。[失败作业](https://github.com/Aoidos-Games/aoidos-sdk/actions/runs/49066800513/job/150930999175)

## 实施与验收

- 解析缺失依赖时剥除缩进和字段分隔符。只有 CUDA 插件可由配套 GGML 包或宿主 CUDA 安装提供已知依赖，未知依赖继续触发失败。
- 基础组件发布不等待 CUDA。通过独立的 `Release CUDA` 工作流验收和发布插件，总清单仍记录同一个 Release 的资产。
- `sdk-check` 覆盖制表符、合法外部依赖和未知库的拒绝路径。

本地用实际 ELF 动态库确认 CUDA 插件可由配套包提供 `libggml-base.so.1`，普通插件仍拒绝该缺失依赖，CUDA 插件也拒绝未知的 `libcuda-extra-aoidos-fixture.so.1`。GPT-6.3 Astra High 执行独立终审。GitHub 三平台 CI 和修复提交的 CUDA 构建待验收。
