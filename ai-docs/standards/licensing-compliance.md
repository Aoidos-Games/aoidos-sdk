# 许可合规规范

许可设计原则见[许可边界](../architecture/licensing/README.md)。每次修改构建配置或升级上游组件时必须通过以下合规门禁：

## 自动化与人工门禁清单

1. **FFmpeg LGPL 静态/运行时检查**：
   - 检查构建脚本与配置参数，拒绝出现 `--enable-gpl`、`--enable-nonfree`、`libx264`、`libx265`、`fdk-aac` 等非 LGPL 选项。
   - 构建完成后检查 `avutil_license()` / `avcodec_configuration()` 输出，确认结果包含 LGPL 且不含 GPL/nonfree 声明。
   - 核对产出均为动态链接库（`.dll` / `.so` / `.dylib`）及对应导入库/头文件。
2. **第三方许可证完整性检查**：
   - 核对仓库根目录 `THIRD_PARTY_LICENSES/` 与每个二进制产物包内的 `THIRD_PARTY_LICENSES/` 同步，覆盖 FFmpeg、`libass`、HarfBuzz、FreeType、FriBidi、ggml、`whisper.cpp`、`llama.cpp`、Silero VAD 等全部上游组件。
3. **动态库外部依赖检查**：
   - Linux（`ldd` / `readelf -d`）、macOS（`otool -L`）、Windows（`dumpbin /dependents`）核对产物仅链接系统基础库及本包自带动态库，不意外链接宿主机器上的 GPL 第三方动态库。
4. **单向协议隔离**：
   - `aoidos-sdk` 为 Apache-2.0；拒绝任何来自 GPLv3 仓库的代码合入。
