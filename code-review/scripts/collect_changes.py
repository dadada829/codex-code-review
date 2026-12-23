"""列出待审文件。只输出 Git 变更清单，具体差异交给 Codex 按需读取。"""

import argparse
import json
import subprocess
import sys


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", default=".", help="待审仓库或其子目录，默认当前目录")
    parser.add_argument("--scope", required=True,
                        choices=["all", "staged", "unstaged", "commit", "branch"])
    parser.add_argument("--base", help="分支审查的目标分支或提交")
    parser.add_argument("--head", help="待审提交或分支，默认 HEAD")
    args = parser.parse_args()
    if not args.repo or args.head == "":
        parser.error("仓库路径和待审版本不能是空字符串")
    if args.scope == "branch" and not args.base:
        parser.error("branch 需要 --base")
    if args.scope != "branch" and args.base is not None:
        parser.error("--base 只用于 branch")
    if args.scope not in ("branch", "commit") and args.head is not None:
        parser.error("--head 只用于 branch 或 commit")
    return args


def git(repo, *args):
    """参数逐项传给 Git，保留 NUL 分隔符及文件名中的空白。"""
    result = subprocess.run(
        ["git", "--no-optional-locks", "-C", repo, *args],
        stdin=subprocess.DEVNULL, capture_output=True, check=True,
    )
    return result.stdout.decode("utf-8")


def resolve_commit(repo, ref):
    # 先解析成一个提交 ID，避免把输入当作 diff 选项或提交范围。
    return git(repo, "rev-parse", "--verify", "--end-of-options",
               ref + "^{commit}").strip()


def changed_files(repo, layer, *command):
    """解析 --name-status -z。重命名记录比普通记录多一个旧路径。"""
    data = git(repo, *command, "--no-ext-diff", "--no-textconv",
               "--name-status", "-z", "-M", "--")
    fields = iter(data.split("\0"))
    changes = []
    for status in fields:
        if not status:  # 空输出或最后一个 NUL
            break
        item = {"layer": layer, "status": status[0]}
        if status[0] in ("R", "C"):
            item["old_path"] = next(fields)
        item["path"] = next(fields)
        changes.append(item)
    return changes


def collect(args):
    root = git(args.repo, "rev-parse", "--show-toplevel").rstrip("\r\n")
    result = {"repo": root, "scope": args.scope, "changes": []}
    changes = result["changes"]

    # 分开保留两层。即使工作区撤销了暂存的改动，也能看到它。
    if args.scope in ("all", "staged"):
        changes.extend(changed_files(root, "staged", "diff", "--cached"))
    if args.scope in ("all", "unstaged"):
        changes.extend(changed_files(root, "unstaged", "diff"))
    if args.scope == "all":
        paths = git(root, "ls-files", "--others", "--exclude-standard", "-z")
        for path in paths.split("\0"):
            if path:
                changes.append({"layer": "untracked", "status": "?", "path": path})

    if args.scope in ("commit", "branch"):
        head = resolve_commit(root, args.head or "HEAD")
        result["head"] = head
        if args.scope == "commit":
            changes.extend(changed_files(root, "commit", "diff-tree", "-r", "--root",
                                         "--no-commit-id", "--diff-merges=first-parent", head))
        else:
            base = resolve_commit(root, args.base)
            ancestor = git(root, "merge-base", base, head).strip()
            result["merge_base"] = ancestor
            changes.extend(changed_files(root, "branch", "diff", ancestor, head))
    return result


def main():
    args = parse_args()
    try:
        report = collect(args)
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace").strip()
        print(detail or f"Git 操作失败，退出码为 {exc.returncode}。请检查比较版本及共同历史。", file=sys.stderr)
        return 1
    except (OSError, UnicodeError) as exc:
        print(exc, file=sys.stderr)
        return 1

    # ASCII 转义让 JSON 在不同终端使用相同编码，解析后可还原中文路径。
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
