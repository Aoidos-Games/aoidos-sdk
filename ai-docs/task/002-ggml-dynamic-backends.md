# 002 — `ggml` 动态后端与可选 CUDA 插件构建

- 状态：`planned`
- 依赖：[001 — FFmpeg LGPL 精简动态库构建与合规检查](001-ffmpeg-lgpl-builds.md)

## 目标与范围

锁定 `whisper.cpp` 与 `llama.cpp` 兼容的 `ggml` 上游版本，开启 `GGML_BACKEND_DL` 构建 `aoidos-sdk-ggml-<target>`（`ggml-base` + `ggml-cpu` + `ggml-vulkan` / `ggml-metal`）以及独立可选的 `aoidos-sdk-ggml-cuda-<target>` 插件包。

## 设计与实施

- 遵循[模块化产物与目录规划](../architecture/artifacts/README.md)与[构建与打包规范](../standards/build-and-packaging.md)。
- 确认 `whisper.cpp` 与 `llama.cpp` 共享同一份 `ggml` ABI，避免符号冲突。

## 验收与验证

- [ ] 三平台产出 `ggml-base` + `ggml-cpu` + 对应 GPU 动态后端包。
- [ ] 可选 CUDA 插件包独立打包且无安装时不阻塞基础后端加载。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| 待接入 `ggml` 构建脚本 | 动态后端打包与加载冒烟通过 | 未执行 |

## 结果与剩余项

待 001 完成后启动。
