# 提交与分支规范

一个提交对应一个可验证的行为或改动。提交需包括使它成立的脚本、源码、版本清单、许可证汇总、文档和任务更新。

## 提交消息

```text
<type>(<scope>): <可核对的行为>

说明触发条件、结果和必要取舍。

Task: NNN（无对应任务时写“无（原因）”）
Validation: 检查命令、结果或未执行原因
Cleanup: 删除项或无
Compat: 无，或例外标记和删除条件
```

`type` 用 `feat`、`fix`、`refactor`、`cleanup`、`build`、`test`、`docs`、`ci`、`chore` 或 `revert`。`scope` 用实际模块，例如 `ffmpeg`、`ggml`、`cuda`、`ai-worker`、`manifests`、`ci` 或 `docs`。破坏产物目录布局或 `ai-worker` IPC 协议时在冒号前加 `!`，并在正文说明下游迁移方式。

## 分支与合并

1. 实现、构建脚本、版本锁定或 CI 变更使用 `yuki/<scope>` 工作分支。
2. 对当前完整差异执行[验证与评审](validation-and-review.md)。
3. 取得对应授权后提交、推送或创建 PR。
4. 构建与源码变更须等待对应平台 CI 矩阵与许可合规检查全部通过后再合并；纯文档以链接及差异审查为准。评审与 CI 结果不授予合并权限。
5. 合并获授权后再同步 `main` 并清理已合并分支。
