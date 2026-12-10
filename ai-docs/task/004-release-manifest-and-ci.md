# 004 — 三平台 CI 矩阵与 Release 清单发布流

- 状态：`planned`
- 依赖：[001](001-ffmpeg-lgpl-builds.md)、[002](002-ggml-dynamic-backends.md)、[003](003-ai-worker-sidecar.md)

## 目标与范围

完成 `.github/workflows/` 三平台矩阵构建与 Release 发布流，自动生成含 `abi_major` 的 `manifest.json`、`SHA256SUMS` 与汇总 `THIRD_PARTY_LICENSES/`，供 `aoidos-echo` 依据 `sdk-lock.toml` 通过 `cargo xtask fetch-sdk` 端到端拉取校验。

## 设计与实施

- 遵循[持续集成与发布流](../standards/ci.md)与[构建与打包规范](../standards/build-and-packaging.md)。

## 验收与验证

- [ ] 三平台矩阵构建与许可门禁全绿，发布产物包含完整 `manifest.json` 与 `SHA256SUMS`。
- [ ] 下游 `aoidos-echo` 可依据 `manifest.json` 自动拉取并校验通过。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| GitHub Actions `release.yml` | 产出全部 3 平台模块包与校验清单 | 未执行 |

## 结果与剩余项

待 001–003 完成后启动。
