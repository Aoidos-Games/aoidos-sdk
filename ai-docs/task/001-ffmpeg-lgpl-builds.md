# 001 — FFmpeg LGPL 与 `libass` 精简动态库构建与合规检查

- 状态：`in-progress`
- 依赖：无

## 目标与范围

建立 `manifests/upstream.json` 上游组件版本锁定、`scripts/` 跨平台构建与合规/清单生成脚本以及基础 CI 门禁，产出精简 LGPL FFmpeg + ISC `libass`（含 HarfBuzz/FreeType/FriBidi）动态库产物包 `aoidos-sdk-media-<target>`（覆盖 `win-x64`、`linux-x64`、`macos-arm64`），并落定自动化 LGPL 与动态链接依赖合规检查。

## 设计与实施

- 遵循[许可边界](../architecture/licensing/README.md)与[许可合规规范](../standards/licensing-compliance.md)。
- 仅开启必要解码器、解复用器与三平台通用硬解（D3D11VA / VAAPI / Vulkan Video / VideoToolbox），严禁 `--enable-gpl` 与 `--enable-nonfree`；同期构建 ISC `libass` 动态库供下游 ASS/SSA 字幕渲染。
- 打包内附带头文件、`pkg-config` 元数据与 `THIRD_PARTY_LICENSES/`。

## 验收与验证

- [ ] 三平台均成功产出动态库与头文件归档，不含绝对路径 `RPATH` 泄漏。
- [ ] `avutil_license()` / `avcodec_configuration()` 校验确认严格为 LGPL 且无 GPL/nonfree 标记。
- [ ] 外部动态库依赖检查未引入宿主 GPL 第三方库。

| 环境或命令 | 预期 | 实际结果 |
| --- | --- | --- |
| `uv run python scripts/check-compliance.py` | 上游清单、平台矩阵与 LGPL 静态门禁通过 | 通过（`python3` 本地验证通过） |
| `uv run python scripts/generate-manifest.py --self-test` | `manifest.json`（含 `abi_major`）与 `SHA256SUMS` 确定性自测通过 | 通过（`python3` 本地验证通过） |
| `uv run python scripts/build-media.py --target <linux-x64\|macos-arm64\|win-x64> --dry-run` | 三平台锁定版本与精简 LGPL `configure` 参数打印无误 | 通过（`python3` 本地验证通过） |
| 实际三平台源码编译与产物打包 | 三平台产出 `aoidos-sdk-media-<target>` 且运行时 `avcodec_configuration()` / 外部依赖检查通过 | 待下一阶段接入 |

## 结果与剩余项

已完成 Stage 1 基础设施（`pyproject.toml` / `.python-version` 的 `uv` 配置、`manifests/upstream.json`、`THIRD_PARTY_LICENSES/README.md`、`scripts/check-compliance.py`、`scripts/generate-manifest.py`、`scripts/build-media.py` 与 `.github/workflows/ci.yml` / `release.yml`）；剩余项为接入三平台实际源码拉取、FFmpeg + `libass` 动态库编译与产物运行时依赖/符号检查。
