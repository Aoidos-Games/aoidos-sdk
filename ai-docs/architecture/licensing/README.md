# 协议边界与合规设计

`aoidos-sdk` 采用 **Apache-2.0** 协议，核心目标是确保其构建脚本、双 Worker 源码及预编译产物可被组织内宽松协议（乃至闭源）项目安全复用，不向消费方传染 GPL 义务。

## 核心红线

1. **FFmpeg 严格走 LGPL 动态库模式**：
   - 配置编译时仅启用所需解码器、解复用器与三平台通用硬件解码（Windows `D3D11VA`、Linux `VAAPI` / `Vulkan Video`、macOS `VideoToolbox`）。
   - **严禁开启** `--enable-gpl`、`--enable-nonfree` 或任何 GPL 编码器/滤镜（如 `libx264`、`libx265`、`fdk-aac`）。
   - 必须以共享动态库（`.dll` / `.so` / `.dylib`）形式分发，使消费方在履行 LGPL 动态替换义务时无需重新链接主程序。
2. **`libass` 及其轻量子依赖合规（ISC / MIT / FTL）**：
   - `aoidos-sdk-media-<target>` 一期同步合入 `libass`（ISC 许可）及其轻量文本整形依赖（HarfBuzz MIT、FreeType FTL/GPLv2 二选一取 FTL、FriBidi LGPL 动态链接），均保持动态链接兼容与完整许可证附带。
3. **第三方许可证随包附带**：
   - 每个二进制产物包根目录均包含 `THIRD_PARTY_LICENSES/`，汇总 FFmpeg、`libass`、HarfBuzz、FreeType、FriBidi、`ggml`、`whisper.cpp`、`llama.cpp`、Silero VAD 等全部上游组件的完整许可证原文与版权声明。
4. **禁止 GPL 代码回流**：
   - `aoidos-echo` 采用 `GPL-3.0-only`。禁止将 `aoidos-echo` 的源码复制到 `aoidos-sdk`；需要跨仓共享的纯协议定义或基础库应先在 Apache-2.0 仓库（`aoidos-sdk` 或 `aoidos-kit`）中定义，再由 `aoidos-echo` 单向消费。
