# 第三方开源组件许可清单

`aoidos-sdk` 仓库自身采用 Apache License 2.0（见根目录 [LICENSE](../LICENSE)）。预编译分发的各模块包内包含以下上游第三方组件，每次构建产物均须在归档根目录附带对应的原始许可证文本与本清单。

## 组件列表

| 组件 | 所属产物包 | 许可证（SPDX） | 链接方式 | 上游仓库 |
| --- | --- | --- | --- | --- |
| `ffmpeg` | `ffmpeg` | `LGPL-2.1-or-later` | 动态库（`.dll` / `.so` / `.dylib`） | <https://github.com/FFmpeg/FFmpeg> |
| `dav1d` | `dav1d`、`ffmpeg` | `BSD-2-Clause` | 静态并入 FFmpeg 动态 `libavcodec` | <https://github.com/videolan/dav1d> |
| `libass` | `libass` | `ISC` | 动态库 | <https://github.com/libass/libass> |
| `harfbuzz` | `harfbuzz` | `MIT` | 动态库 | <https://github.com/harfbuzz/harfbuzz> |
| `freetype` | `freetype` | `FTL` | 动态库 | <https://gitlab.freedesktop.org/freetype/freetype> |
| `fribidi` | `fribidi` | `LGPL-2.1-or-later` | 动态库 | <https://github.com/fribidi/fribidi> |
| `whisper.cpp` | `whisper-cpp` | `MIT` | 动态加载 `ggml` 后端 | <https://github.com/ggml-org/whisper.cpp> |
| `llama.cpp` | `llama-cpp`、`ggml`、`ggml-cuda` | `MIT` | 动态加载 `ggml` 后端 | <https://github.com/ggml-org/llama.cpp> |
| `silero-vad` | `silero-vad` | `MIT` | 运行时模型资产 | <https://github.com/snakers4/silero-vad> |

## 合规与分发义务

1. **LGPL 动态库合规（`ffmpeg`、`fribidi`）**：
   - 仅以动态链接库形式构建与分发，允许下游用户自由替换兼容版本的动态库。
   - 严禁启用 `--enable-gpl`、`--enable-nonfree` 或任何 GPL/非自由第三方编码器（如 `libx264`、`libx265`、`libfdk-aac`）。
   - 随发布归档附带对应上游版本的源码锁定清单（`manifests/upstream.json`）及原始 `COPYING.LGPLv2.1` / `COPYING` 文本。
2. **宽松许可组件（`dav1d`、`libass`、`harfbuzz`、`freetype`、`whisper.cpp`、`llama.cpp`、`silero-vad`）**：
   - 构建脚本在打包各产物归档时，自动从对应上游源码目录复制原始许可证文件至产物包内 `THIRD_PARTY_LICENSES/<component>-<原文件名>`。
