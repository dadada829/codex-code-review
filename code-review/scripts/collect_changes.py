"""列出 Git 变更或指定提交的完整文件清单，由 Codex 按需读取内容。"""

import argparse
from functools import lru_cache
import hashlib
from itertools import islice
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


REVISION_SCOPES = ("commit", "branch", "repository")


def raw_index_path(value):
    """按 Git 路径的原始字节匹配，不猜文件名编码，也不访问磁盘。"""
    if not re.fullmatch(r"(?:[0-9a-fA-F]{2})+", value):
        raise argparse.ArgumentTypeError("请提供非空、偶数位的十六进制路径")
    raw = bytes.fromhex(value)
    if b"\0" in raw or any(part in (b"", b".", b"..") for part in raw.split(b"/")):
        raise argparse.ArgumentTypeError("需要以 / 分隔的仓库相对文件名，不能包含空段、. 或 ..")
    return raw


def page_cursor(value):
    """续页只接受完整提交 ID 和下一条记录的位置，不能重新解析可移动的分支。"""
    match = re.fullmatch(r"([0-9a-f]{40}|[0-9a-f]{64}):([1-9][0-9]*)", value)
    if not match:
        raise argparse.ArgumentTypeError("请原样传入上一页的 next_cursor")
    return match[1], int(match[2])


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--repo", default=".", help="待审仓库或其子目录，默认当前目录")
    parser.add_argument("--scope", required=True,
                        choices=["all", "staged", "unstaged", *REVISION_SCOPES])
    parser.add_argument("--base", help="分支审查的目标分支或提交")
    parser.add_argument("--head", help="待审提交或分支，默认 HEAD")
    parser.add_argument("--page-size", type=int, help="每页最多列出的文件数，仅用于 repository")
    parser.add_argument("--cursor", type=page_cursor, help="与 --page-size 一起使用，传入前一页的 next_cursor")
    parser.add_argument("--index-path", action="append", default=[], help="额外取证的索引路径，相对仓库根目录，可重复")
    parser.add_argument("--index-search", action="append", default=[], metavar="TEXT",
                        help="在索引版本中按单行字面量查找引用，只返回匹配路径。重复指定时匹配任一项")
    parser.add_argument("--index-path-hex", action="append", type=raw_index_path, default=[],
                        help="按 path_hex 指定索引中的原始路径字节，可重复")
    parser.add_argument("--expect-snapshot", help="核对本地审查返回的 HEAD 和索引指纹")
    args = parser.parse_args()
    if not args.repo or args.head == "":
        parser.error("仓库路径和待审版本不能是空字符串")
    if args.scope == "branch" and not args.base:
        parser.error("branch 需要 --base")
    if args.scope != "branch" and args.base is not None:
        parser.error("--base 只用于 branch")
    if args.scope not in REVISION_SCOPES and args.head is not None:
        parser.error("--head 只用于 branch、commit 或 repository")
    if args.page_size is not None and (args.scope != "repository" or args.page_size <= 0):
        parser.error("--page-size 只用于 repository，且必须为正整数")
    if args.cursor is not None and (args.page_size is None or args.head is not None):
        parser.error("--cursor 需要 --page-size，续页时不能再指定 --head")
    if args.scope in REVISION_SCOPES and (args.index_path or args.index_path_hex or args.index_search
                                         or args.expect_snapshot is not None):
        parser.error("--index-path、--index-path-hex、--index-search 和 --expect-snapshot 只用于本地改动")
    if any(not term.strip() or "\n" in term or "\r" in term for term in args.index_search):
        parser.error("--index-search 需要非空的单行字面量")
    # 只做词法规范化。调用方可能只存在于索引中，不能跟随磁盘上的链接。
    paths = [Path(name) for name in args.index_path]
    if any(path.anchor or not path.parts or ".." in path.parts for path in paths):
        parser.error("--index-path 需要仓库内的相对文件名，不能包含 ..")
    args.index_path = [path.as_posix() for path in paths]
    return args


@lru_cache(maxsize=1)
def git_environment():
    """只清理 Git 认定为仓库局部的变量，避免继承其他仓库的索引和工作树。"""
    local = subprocess.check_output(["git", "rev-parse", "--local-env-vars"],
                                    stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
    names = set(local.decode("ascii").splitlines())
    return {key: value for key, value in os.environ.items() if key not in names}


def run_git(repo, *args, data=b"", index=None, config=None):
    """保留路径中的空白和 NUL 分隔符。提交说明可能使用非 UTF-8 编码。"""
    # --no-replace-objects 无法屏蔽 info/grafts 对相对版本和共同祖先的影响。
    env = {**git_environment(), "LC_ALL": "C", "GIT_GRAFT_FILE": os.devnull}
    # 分开传键和值，避免 -c 在过滤器名称中的第一个等号处截断配置键。
    if config:
        env["GIT_CONFIG_COUNT"] = str(len(config))
        for number, (key, value) in enumerate(config.items()):
            env[f"GIT_CONFIG_KEY_{number}"] = key
            env[f"GIT_CONFIG_VALUE_{number}"] = value
    if index is not None:
        env["GIT_INDEX_FILE"] = str(index)
        args = ("-c", "core.splitIndex=false", "-c", "core.hooksPath=" + os.devnull, *args)
    return subprocess.run(
        ["git", "--no-optional-locks", "--no-replace-objects", "--no-lazy-fetch",
         "-c", "core.fsmonitor=false", "-c", "advice.graftFileDeprecated=false", "-C", str(repo), *args],
        input=data, capture_output=True, check=True, env=env,
    )


def git(repo, *args):
    return run_git(repo, *args).stdout.decode("utf-8")


def resolve_commit(repo, ref):
    # 先解析成一个提交 ID，避免把输入当作 diff 选项或提交范围。
    result = run_git(repo, "-c", "core.warnAmbiguousRefs=true", "rev-parse",
                     "--verify", "--end-of-options", ref + "^{commit}")
    # Git 消歧后仍可能返回成功。固定诊断语言，只拦截引用歧义，允许 GIT_TRACE 日志。
    for line in result.stderr.splitlines():
        if line.startswith(b"warning: refname ") and b"ambiguous" in line:
            raise ValueError(f"引用 {ref} 有歧义，请使用 refs/heads/、refs/tags/ 等完整引用或提交 ID。")
    return result.stdout.decode("ascii").strip()


def first_parent(repo, head):
    """从提交对象读取真实父行。浅克隆可能让普通历史遍历看不到父提交。"""
    header = run_git(repo, "cat-file", "commit", head).stdout.partition(b"\n\n")[0]
    for line in header.splitlines():
        if line.startswith(b"parent "):
            parent = line.split()[1].decode("ascii")
            try:
                git(repo, "cat-file", "-e", parent + "^{commit}")
            except subprocess.CalledProcessError as exc:
                raise ValueError(f"缺少父提交 {parent}，无法比较 {head}。请先补齐所需历史。") from exc
            return parent
    return None


def branch_ancestor(repo, base, head):
    """只有唯一且未受浅克隆边界影响的共同祖先才能直接用于比较。"""
    bases = git(repo, "merge-base", "--all", base, head).splitlines()
    if len(bases) != 1:
        raise ValueError("存在多个最佳共同祖先，请明确比较基线：" + "、".join(bases))
    ancestor = bases[0]
    if ancestor not in (base, head) and git(repo, "rev-parse", "--is-shallow-repository").strip() == "true":
        shallow = git(repo, "rev-parse", "--path-format=absolute", "--git-path", "shallow").rstrip("\r\n")
        boundaries = set(Path(shallow).read_text("ascii").splitlines())
        # 共同祖先及其更早历史的截断不影响本次比较。两侧独有的截断可能隐藏更近的基线。
        unique = git(repo, "rev-list", base, head, "--not", ancestor).splitlines()
        if not boundaries or not boundaries.isdisjoint(unique):
            raise ValueError("浅克隆边界可能隐藏更近的共同祖先，无法确认分支差异。请先核实基线或补齐所需历史。")
    return ancestor


def path_fields(raw, key="path"):
    """Git 文件名是字节串。无法解码时保留原始字节，避免不同路径映射到同一名称。"""
    try:
        return {key: raw.decode("utf-8")}
    except UnicodeDecodeError:
        return {key: None, key + "_hex": raw.hex()}


def collect_snapshot(repo, result, page_size, offset):
    """只读取指定提交的树。按 Git 的原始顺序分页，保留所有路径字节和对象类型。"""
    head = result["head"]
    data = run_git(repo, "ls-tree", "-r", "-z", "--full-tree", head, "--").stdout
    records = re.finditer(rb"[^\0]+", data)
    if page_size is not None:
        total = data.count(b"\0")
        if offset and offset >= total:
            raise ValueError("续页位置超出该提交的文件清单，请核对 next_cursor。")
        end = min(offset + page_size, total)
        result["page"] = {"offset": offset, "total": total,
                          "next_cursor": f"{head}:{end}" if end < total else None}
        records = islice(records, offset, end)
    for record in records:
        meta, path = record[0].split(b"\t", 1)
        mode, kind, oid = meta.decode("ascii").split()
        result["changes"].append({"layer": "repository", "status": "present", **path_fields(path),
                                  "mode": mode, "type": kind, "oid": oid})


def filter_settings(repo, *context):
    """从实际执行命令的 Git 环境读取过滤器，兼容按 gitdir 条件载入的配置。"""
    data = run_git(repo, *context, "config", "--null", "--list").stdout
    settings = {}
    for record in data.split(b"\0"):
        key, _, value = record.partition(b"\n")
        match = re.fullmatch(rb"filter\.(.*)\.(clean|process|required)", key)
        if match:
            driver, setting = match.groups()
            settings.setdefault(driver, {})[setting] = value
    drivers = set()
    options = {}
    for driver, values in sorted(settings.items()):
        name = driver.decode("utf-8")
        # 始终隔离已配置的过滤器。仅在命令生效或 Git 要求过滤成功时提示核实。
        for setting, value in (("clean", ""), ("process", ""), ("required", "false")):
            options[f"filter.{name}.{setting}"] = value
        if values.get(b"clean") or values.get(b"process"):
            drivers.add(driver)
        elif b"required" in values:
            required = git(repo, *context, "config", "--type=bool", "--get", f"filter.{name}.required")
            if required.strip() == "true":
                drivers.add(driver)
    return drivers, options


def prepare_worktree_diff(repo, index, records, intents):
    """在临时索引上强制核对内容，关闭外部过滤器，并保留需要单独核实的路径。"""
    drivers, options = filter_settings(repo)
    pending = []
    tracked = bytearray()
    recheck = bytearray()
    for record in records.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        tag, mode, _, stage = meta.split()
        if stage != b"0":
            continue
        if tag.islower():
            pending.append({"reason": "assume-unchanged", **path_fields(path)})
        if tag.upper() == b"S":
            pending.append({"reason": "skip-worktree", **path_fields(path)})
        if mode == b"160000":
            pending.append({"reason": "submodule-worktree", **path_fields(path)})
            continue
        if drivers:
            tracked.extend(path + b"\0")
        # 去掉 ls-files -v 的标记列，按原模式、对象和路径重新登记，清除 stat 缓存。
        # 只处理普通的已缓存条目，保留隐藏标记、冲突阶段和 git add -N 占位符。
        if tag == b"H" and path not in intents:
            recheck.extend(record[2:] + b"\0")
    if tracked:
        # 单查 filter 时，Git 用 unspecified 同时表示缺省值和同名驱动。
        # 仅遇到该驱动时才列出全部已设置属性，避免返回每个路径的其他属性。
        query = "--all" if b"unspecified" in drivers else "filter"
        attrs = run_git(repo, "check-attr", "-z", "--stdin", query, data=bytes(tracked), index=index).stdout
        fields = iter(attrs.split(b"\0"))
        for path, attribute, driver in zip(fields, fields, fields):
            if attribute != b"filter" or driver not in drivers:
                continue
            # check-attr 将布尔属性和同名字符串输出为相同字节，不能据此断定驱动生效。
            if driver in (b"set", b"unset"):
                pending.append({"reason": "filter-ambiguous", "value": driver.decode("ascii"), **path_fields(path)})
            else:
                pending.append({"reason": "filter", **path_fields(path)})
    if recheck:
        run_git(repo, "-c", "core.ignoreStat=false", "update-index", "-z", "--index-info",
                data=bytes(recheck), index=index, config=options)
    return options, pending


def copy_index(repo, directory):
    """让 Git 只刷新临时索引，避免把禁用过滤器后的比较结果写回用户索引。"""
    source = Path(git(repo, "rev-parse", "--path-format=absolute", "--git-path", "index").rstrip("\r\n"))
    index = directory / "index"
    try:
        source.stat()
    except FileNotFoundError:
        return index  # 首次暂存前，Git 用不存在的索引路径表示空索引。
    shutil.copy2(source, index)

    # 即使 rev-parse --shared-index-path 也会刷新共享文件时间戳。
    # 只让 Git 在空的临时 Git 目录中解析依赖，缺失时只复制它请求的那一个文件。
    if any(source.parent.glob("sharedindex.*")):
        common = git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir").rstrip("\r\n")
        (directory / "commondir").write_bytes(common.encode("utf-8") + b"\n")
        shutil.copyfile(source.parent / "HEAD", directory / "HEAD")
        # 转换时 Git 可能因时间戳相同而重新读取工作区，使用独立空目录。
        empty_worktree = directory / "worktree"
        empty_worktree.mkdir()
        isolated = ("--git-dir=" + directory.as_posix(), "--work-tree=" + empty_worktree.as_posix())
        try:
            run_git(repo, *isolated, "rev-parse", "--shared-index-path", index=index)
        except subprocess.CalledProcessError as error:
            match = re.search(rb"[/\\](sharedindex\.(?:[0-9a-f]{40}|[0-9a-f]{64})):", error.stderr)
            if not match:
                raise
            name = match[1].decode("ascii")
            shutil.copy2(source.parent / name, directory / name)
            _, options = filter_settings(repo, *isolated)
            run_git(repo, *isolated, "update-index", "--no-split-index", index=index, config=options)
    return index


def changed_files(repo, layer, *command, index=None, config=None):
    """解析 --name-status -z。重命名记录比普通记录多一个旧路径。"""
    # 只比较子模块指针，避免递归检查子模块工作区时调用其本地过滤器。
    submodules = "dirty" if layer == "unstaged" else "none"
    data = run_git(repo, *command, "--no-ext-diff", "--no-textconv", "--ignore-submodules=" + submodules,
                   "--name-status", "-z", "-M", "--", index=index, config=config).stdout
    fields = iter(data.split(b"\0"))
    changes = []
    for status in fields:
        if not status:  # 空输出或最后一个 NUL
            break
        kind = status[:1].decode("ascii")
        item = {"layer": layer, "status": kind}
        if kind in ("R", "C"):
            item.update(path_fields(next(fields), "old_path"))
        item.update(path_fields(next(fields)))
        changes.append(item)
    return changes


def local_head(root):
    try:
        return resolve_commit(root, "HEAD")
    except subprocess.CalledProcessError:
        # 仅在 HEAD 指向尚不存在的分支时接受空基线。
        ref = git(root, "symbolic-ref", "HEAD").strip()
        try:
            run_git(root, "show-ref", "--verify", "--quiet", ref)
        except subprocess.CalledProcessError as error:
            if error.returncode == 1:
                return None
            raise
        raise


def intent_paths(repo, index, records):
    """git add -N 与真正的空文件显示相同的对象 ID，只有后者进入提交树。"""
    empty = run_git(repo, "hash-object", "--stdin", index=index).stdout.strip()
    marker = b" " + empty + b" 0\t"
    if marker not in records:
        return set()
    candidates = {row.split(b"\t", 1)[1] for row in records.split(b"\0")
                  if row.partition(b"\t")[0].endswith(marker[:-1])}
    # 对空树比较，不依赖 HEAD，也不写入任何 Git 对象。
    tree = run_git(repo, "hash-object", "-t", "tree", "--stdin", index=index).stdout.decode("ascii").strip()
    paths = run_git(repo, "diff", "--cached", "--ita-invisible-in-index", "--no-renames",
                    "--no-ext-diff", "--no-textconv", "--ignore-submodules=none",
                    "--name-only", "-z", tree, "--", index=index).stdout
    return candidates.difference(paths.split(b"\0"))


def raw_path(item, key="path"):
    return item[key].encode("utf-8") if item[key] is not None else bytes.fromhex(item[key + "_hex"])


def search_index(repo, index, terms, result, warnings):
    """搜索临时索引中的原始对象。仅返回候选文件，不输出源码或断言存在调用关系。"""
    patterns = [arg for term in dict.fromkeys(terms) for arg in ("-e", term)]
    try:
        found = run_git(repo, "grep", "--cached", "--no-recurse-submodules", "--no-textconv",
                        "--full-name", "--no-color", "-a", "-l", "-z", "-F", *patterns, "--", index=index)
        paths, diagnostics = found.stdout, found.stderr
    except subprocess.CalledProcessError as error:
        if error.returncode != 1:
            raise
        paths, diagnostics = error.stdout, error.stderr
    # grep 有命中时也可能因个别对象缺失而输出错误。不能只依据退出码判定覆盖完整。
    if any(line.startswith((b"error:", b"fatal:", b"warning:")) for line in diagnostics.splitlines()):
        result["index_search_incomplete"] = True
        warnings.append("索引搜索不完整，Git 读取时有错误或警告。请核对对象可用性，不能据此排除其他引用。")
    result["index_matches"] = [path_fields(path) for path in paths.split(b"\0") if path]


def collect_entries(result, records, args, intents, warnings):
    """只输出相关路径的索引对象，保留冲突阶段及原始路径。"""
    wanted = {path.encode("utf-8") for path in args.index_path}
    wanted.update(args.index_path_hex)
    missing = wanted.copy()
    wanted.update(raw_path(item) for item in result.get("index_matches", []))
    for item in result["changes"] + result.get("unverified", []):
        for key in ("path", "old_path"):
            if key in item:
                wanted.add(raw_path(item, key))
    entries = []
    conflicts = {}
    for record in records.split(b"\0"):
        if not record:
            continue
        meta, path = record.split(b"\t", 1)
        if path in wanted:
            missing.discard(path)
            if path in intents:
                result.setdefault("intent_to_add", []).append(path_fields(path))
                continue
            _, mode, oid, stage = meta.decode("ascii").split()
            entries.append({**path_fields(path), "mode": mode, "oid": oid, "stage": int(stage)})
            if stage != "0":
                conflicts.setdefault(path, []).append(int(stage))
    result["index_entries"] = entries
    if conflicts:
        # Git 对未合并的同一路径可能同时列出 U 和工作区的 M 或 D。
        # 缺少 stage 0，不能把它当成可独立比较的普通修改或删除。
        changes = result["changes"]
        unmerged = {(item["layer"], raw_path(item)) for item in changes if item["status"] == "U"}
        changes[:] = [item for item in changes if item["status"] not in ("M", "D", "T")
                      or (item["layer"], raw_path(item)) not in unmerged]
        result.setdefault("unverified", []).extend(
            {"reason": "unmerged", **path_fields(path), "stages": stages}
            for path, stages in conflicts.items())
        warnings.append("索引中存在未解决的冲突。请按 unverified 中的 stages 核对各方版本，不能推断最终合并结果。")
    if missing:
        names = {path for path in args.index_path if path.encode("utf-8") in missing}
        raw = missing.intersection(args.index_path_hex)
        if names:
            result["missing_index_paths"] = sorted(names)
        if raw:
            result["missing_index_paths_hex"] = [path.hex() for path in sorted(raw)]
        warnings.append("部分补查路径未在索引中找到，请核对 missing_index_paths 或 missing_index_paths_hex。")


def local_changes(root, args, result, warnings, directory):
    scope = args.scope
    head = local_head(root)
    index = copy_index(root, directory)
    records = run_git(root, "ls-files", "-v", "--stage", "-z", index=index).stdout
    intents = intent_paths(root, index, records)
    digest = hashlib.sha256((head or "").encode("ascii") + b"\0")
    digest.update(records)
    for path in sorted(intents):
        digest.update(b"\0" + path)
    result.update(head=head, snapshot=digest.hexdigest())
    if args.expect_snapshot is not None and args.expect_snapshot != result["snapshot"]:
        raise ValueError("HEAD 或索引已变化，请重新收集审查范围。")
    if args.index_search:
        search_index(root, index, args.index_search, result, warnings)
    changes = result["changes"]
    # 分开保留两层。即使工作区撤销了暂存的改动，也能看到它。
    if scope in ("all", "staged"):
        base = [head] if head else []
        changes.extend(changed_files(root, "staged", "diff", "--cached", "--ita-invisible-in-index",
                                     *base, index=index))
    if scope in ("all", "unstaged"):
        options, pending = prepare_worktree_diff(root, index, records, intents)
        changes.extend(changed_files(root, "unstaged", "-c", "diff.autoRefreshIndex=true",
                                     "diff", index=index, config=options))
        if pending:
            result["unverified"] = pending
            if any(item["reason"] == "filter-ambiguous" for item in pending):
                warnings.append("filter 的布尔属性与同名驱动无法区分，请按 value 核对属性来源。")
            warnings.append("部分工作区路径受索引标记、过滤器或子模块边界影响。请核对 unverified，不能据此断言无改动。")
    collect_entries(result, records, args, intents, warnings)
    if local_head(root) != head:
        raise ValueError("收集期间 HEAD 已变化，请重新收集审查范围。")
    if scope == "all":
        paths = run_git(root, "ls-files", "--others", "--exclude-standard", "-z", index=index).stdout
        # 用户可能将系统临时目录设在仓库内，排除本次收集器自己的副本。
        try:
            prefix = directory.relative_to(Path(root).resolve()).as_posix().encode("utf-8") + b"/"
        except ValueError:
            prefix = None
        nested = []
        for path in paths.split(b"\0"):
            if not path or (prefix and path.startswith(prefix)):
                continue
            fields = path_fields(path)
            changes.append({"layer": "untracked", "status": "?", **fields})
            if path.endswith(b"/"):
                nested.append({"reason": "nested-repository", **fields})
        if nested:
            result.setdefault("unverified", []).extend(nested)
            warnings.append("未跟踪的嵌套仓库只列出目录，未检查内部文件。需要时请单独审查。")


def collect(args):
    requested = Path(args.repo).resolve(strict=True)
    bare = git(requested, "rev-parse", "--is-bare-repository").strip() == "true"
    if bare and args.scope not in REVISION_SCOPES:
        raise ValueError("裸仓库没有工作区，无法审查本地改动。请使用 repository、commit 或 branch。")
    root = git(requested, "rev-parse", "--absolute-git-dir" if bare else "--show-toplevel").rstrip("\r\n")
    resolved = Path(root).resolve(strict=True)
    if requested != resolved and resolved not in requested.parents:
        raise ValueError(f"Git 返回的仓库根目录 {root} 不包含指定路径 {requested}")
    result = {"repo": root, "scope": args.scope, "changes": []}
    changes = result["changes"]
    warnings = []

    if args.scope not in REVISION_SCOPES:
        with tempfile.TemporaryDirectory() as directory:
            local_changes(root, args, result, warnings, Path(directory).resolve())
    else:
        ref, offset = args.cursor or (args.head or "HEAD", 0)
        head = resolve_commit(root, ref)
        if args.cursor and head != ref:
            raise ValueError("续页指纹与实际提交不匹配，请使用原始 next_cursor。")
        result["head"] = head
        if args.scope == "repository":
            collect_snapshot(root, result, args.page_size, offset)
        elif args.scope == "commit":
            parent = first_parent(root, head)
            result["parent"] = parent
            if parent:
                changes.extend(changed_files(root, "commit", "diff", parent, head))
            else:
                changes.extend(changed_files(root, "commit", "diff-tree", "-r", "--root",
                                             "--no-commit-id", head))
        else:
            base = resolve_commit(root, args.base)
            ancestor = branch_ancestor(root, base, head)
            result["merge_base"] = ancestor
            changes.extend(changed_files(root, "branch", "diff", ancestor, head))
    if any("path_hex" in item or "old_path_hex" in item
           for group in (changes, result.get("unverified", []), result.get("index_entries", []),
                         result.get("intent_to_add", [])) for item in group):
        warnings.append("存在非 UTF-8 路径。请按 path_hex 或 old_path_hex 核对原始字节，列明未核实项。")
    if warnings:
        result["warnings"] = warnings
    return result


def main():
    args = parse_args()
    try:
        report = collect(args)
    except subprocess.CalledProcessError as exc:
        detail = exc.stderr.decode("utf-8", errors="replace").strip()
        print(detail or f"Git 操作失败，退出码为 {exc.returncode}。请检查比较版本及共同历史。", file=sys.stderr)
        if "--no-lazy-fetch" in detail:
            print("请使用支持 --no-lazy-fetch 的 Git。", file=sys.stderr)
        elif any(word in detail for word in ("object", "bad tree", "promisor", "lazy fetch")):
            print("已禁止自动获取缺失对象。请确认所需对象在本地可用。", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1

    # ASCII 转义让 JSON 在不同终端使用相同编码，解析后可还原中文路径。
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
