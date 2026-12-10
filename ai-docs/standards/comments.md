# 注释、契约与源码署名

第一方源码（C/C++/Rust）与构建脚本的解释性注释、文档注释统一使用中文。命令、编译标志、环境变量、API、类型与路径保留原标识符。

## 文件与公开接口

- 构建脚本文件头简要说明用途、输入环境变量、依赖的上游清单与产物路径。
- `ai-worker` 源码中的 IPC 协议结构体、后端探测顺序、错误码与内存/显存释放契约写在定义附近，明确所有权与失败回退行为。
- 第三方上游源码保持原状，仅通过锁定 commit 或最小可追溯补丁集成，不随意改写上游版权头。

## 待办和兼容标记

计划中的工作用 `TODO(task NNN): 原因，完成条件`，编号须已登记在[任务索引](../task-index.md)。临时兼容标注 `COMPAT(task NNN; remove-task MMM): 适用范围和原因`。

## 源码署名与上游溯源

- 本仓库采用 [Apache License 2.0](../../LICENSE)，SPDX 标识符为 `Apache-2.0`。
- 上游组件（FFmpeg、`whisper.cpp`、`llama.cpp`、Silero VAD 等）的仓库 URL、锁定 commit 与许可证统一登记在 `manifests/` 与 `THIRD_PARTY_LICENSES/`。
- 严禁从 GPLv3 仓库反向复制源码至本仓库。
