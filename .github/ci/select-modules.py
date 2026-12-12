"""根据 PR 变更选择 SDK CI 矩阵。共享或未知路径触发完整检查。"""

import os
import subprocess
from pathlib import Path, PurePosixPath

ALL = frozenset({"media", "workers"})


def select(paths: list[str]) -> set[str]:
    selected: set[str] = set()
    for path in paths:
        if path.startswith("THIRD_PARTY_LICENSES/"):
            return set(ALL)
        if PurePosixPath(path).suffix == ".md":
            continue
        if path.startswith("media-bridge/") or path in {
            "scripts/build-media.py",
            "scripts/smoke-media.py",
            ".github/actions/setup-linux-packages/media.txt",
        }:
            selected.add("media")
        elif path.startswith(("workers/", ".github/actions/setup-windows-vulkan/")) or path in {
            "scripts/build-workers.py",
            "scripts/build-ggml.py",
            ".github/actions/setup-linux-packages/workers.txt",
        }:
            selected.add("workers")
        else:
            return set(ALL)
    return selected


def main() -> None:
    event = os.environ["GITHUB_EVENT_NAME"]
    mode = os.environ.get("SDK_CI_MODULE", "")
    ggml = False
    if event == "pull_request":
        # PR checkout 指向 GitHub 的合并提交。第一个父提交为目标分支。
        changed = subprocess.run(
            ["git", "diff", "--name-only", "--no-renames", "-z", "HEAD^1", "HEAD", "--"],
            capture_output=True,
            check=False,
        )
        if changed.returncode == 0:
            paths = [os.fsdecode(path) for path in changed.stdout.split(b"\0") if path]
            selected = select(paths)
            ggml = any(path in {"scripts/build-ggml.py", "scripts/_sdk_common.py"} for path in paths)
        else:
            selected = ALL
    elif event == "workflow_dispatch" and mode == "ggml":
        selected = {"workers"}
        ggml = True
    elif event == "workflow_dispatch" and mode in ALL:
        selected = {mode}
    elif event == "workflow_dispatch" and mode == "quality":
        selected = set()
    else:
        selected = ALL

    with Path(os.environ["GITHUB_OUTPUT"]).open("a", encoding="utf-8") as outputs:
        for module in sorted(ALL):
            print(f"{module}={str(module in selected).lower()}", file=outputs)
        print(f"ggml={str(ggml).lower()}", file=outputs)


if __name__ == "__main__":
    main()
