# 补查本地索引

用于 `staged`、`unstaged` 和 `all`。已取得所需 `index_entries` 时直接使用原记录。补查时沿用首次审查的仓库、范围和指纹，替换下列命令中的 `SKILL_DIR`、`REPO` 和 `SNAPSHOT`。示例只审暂存区，其他范围替换 `--scope` 的值。

## 知道文件路径

可重复指定仓库根目录下的相对路径，允许 `./` 前缀和 Windows 本机路径分隔符。绝对路径和包含 `..` 路径段的参数会被拒绝。

```text
python "SKILL_DIR/scripts/collect_changes.py" --repo "REPO" --scope staged --expect-snapshot SNAPSHOT --index-path "client.py" --index-path "README.md"
```

- 对非 UTF-8 路径，使用 `--index-path-hex HEX` 原样传入 `path_hex` 或 `old_path_hex` 中的十六进制字符串。参数可重复，也可与 `--index-path` 同用。按原始字节匹配，路径段用 Git 的斜杠分隔，保留首次指纹。
- `missing_index_paths` 和 `missing_index_paths_hex` 分别列出索引中未找到的普通路径和十六进制路径。先核对拼写、大小写和删除记录。无法取得必要证据时说明缺口，不能用工作区版本代替暂存版本。
- `intent_to_add` 列出相关的 `git add -N` 占位路径。它们没有待提交的文件内容。审查未暂存新增时直接核对磁盘版本，不能把占位条目当成空文件。

## 只知道引用名称

不知道调用方在哪个文件时，用 `--index-search` 搜索同一索引快照。下面示例匹配任一名称，大小写敏感，按单行字面量搜索。只返回候选路径和对象信息，不输出匹配行。

```text
python "SKILL_DIR/scripts/collect_changes.py" --repo "REPO" --scope staged --expect-snapshot SNAPSHOT --index-search "schedule" --index-search "schedule_job"
```

`index_matches` 包含命中路径，可能有未改动文件。用相应的 `index_entries` 读取对象，确认是否真的调用了目标实现。搜索不扩大 `changes` 的范围。若 `index_search_incomplete` 为真，保留可核实的命中，并说明搜索缺口。该参数只用于本地范围，始终搜索索引，不能据此判断工作区新增或已改写的引用。

## 读取对象并复核

沿用[只读 Git 前缀](git-evidence.md)，用 `git cat-file blob OID` 读取普通文件。已删除路径查基线 `head`，首次提交前它为 null。子模块的 `mode=160000` 只比较提交 ID。若只有冲突阶段 1 至 3，按[冲突处理](git-exceptions.md)核对。

结论前复核 `--expect-snapshot`。指纹包含 HEAD、索引和待添加标记，不覆盖工作区及未跟踪文件。

## 同一路径出现多次

例如，`--scope all` 的返回值节选如下，省略了指纹、基线和索引条目。

```json
{
  "repo": "C:/demo/shop",
  "scope": "all",
  "changes": [
    {"layer": "staged", "status": "M", "path": "shipping.py"},
    {"layer": "unstaged", "status": "M", "path": "shipping.py"},
    {"layer": "untracked", "status": "?", "path": "new.txt"}
  ]
}
```

保留 `shipping.py` 的两条记录。工作区可能已经修复暂存的错误。分别核对两层，说明问题存在于哪个版本。审查全部改动时也检查最终合并效果。只审暂存区时，涉及需求、调用方和测试的证据也应取自暂存区，避免使用工作区中尚未提交的修正。

`all` 和 `unstaged` 会在副本上清除普通已跟踪文件的状态缓存，让 Git 重新比较内容。即使大小和修改时间都没变，也能识别内容变化。大型仓库可能需要更多磁盘读取。
