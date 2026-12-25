# 按审查版本读取 Git 对象

收集脚本返回文件清单和版本标识。先确认审查层，再读取实现、调用方、配置和测试。只审用户提供的补丁时无需执行下列命令。

## 固定取证环境

在返回的 `repo` 根目录取证。先在子进程清除 `git rev-parse --local-env-vars` 列出的变量，设置 `GIT_GRAFT_FILE` 为系统空设备（Python 的 `os.devnull`），保留浅克隆边界，不改持久配置。所有取证和回退命令中的 `git` 均代表以下前缀。其他指南中的 Git 取证命令也沿用此前缀。

```text
git --no-optional-locks --no-replace-objects --no-lazy-fetch --literal-pathspecs -c core.fsmonitor=false -c advice.graftFileDeprecated=false
```

路径作为独立参数传入，不将仓库内的文本拼成命令。用返回的 `head`、`merge_base` 和文件的 `oid` 替换 `HEAD_ID`、`BASE_ID` 和 `OID`。已提交文件可用 `git show HEAD_ID:路径`。子模块只比较指针，不自动进入。符号链接只读目标文本，不跟随链接。

## 按清单中的层读取

用 `changes` 中的 `layer`、`status`、`path` 和重命名时的 `old_path` 定位。变更审查的两侧分别取证，调用方和实现保持同一版本。

| layer | 读取方式 |
| --- | --- |
| staged | 用 `git cat-file blob OID` 读取索引条目，与 `git show HEAD_ID:路径` 的基线在内存中比较。重命名的基线使用旧路径，新增或删除只读存在的一侧，同时检查文件模式 |
| unstaged | 用 `git cat-file blob OID` 读取索引条目，与磁盘上的普通文件在内存中比较 |
| untracked | 在授权范围内直接读取相关新文件，避免展示敏感值 |
| commit | 用返回的 `parent` 作为 `PARENT_ID`，执行 `git diff --no-ext-diff --no-textconv --ignore-submodules=none PARENT_ID HEAD_ID --`。仅当 `parent` 为 null 时用 `git show --root --no-ext-diff --no-textconv --ignore-submodules=none HEAD_ID --` |
| repository | 每条 `status` 为 `present`。用 `git cat-file blob OID` 读取清单中的文件。子模块为 `type=commit`，符号链接为 `mode=120000` |
| branch | `git diff --no-ext-diff --no-textconv --ignore-submodules=none BASE_ID HEAD_ID --` |

## 核对本地版本

本地范围从 `index_entries` 取同路径 `stage=0` 的 `oid`。没有阶段 0 时先核实删除、占位或冲突。需要定位未改动的调用方、配置或测试时按[索引补查](git-index.md)读取。保留同一路径在不同层的记录，审查 `all` 时也检查最终组合效果。

用原范围加 `--expect-snapshot SNAPSHOT` 复核首次指纹 `snapshot`。HEAD 或索引变化时重收并重查。指纹不覆盖工作区和未跟踪文件，另行复核实际读取的磁盘内容。

命令失败、对象缺失或存在未决冲突时按[Git 异常处理](git-exceptions.md)核对。无法读取索引条目时，不能用工作区文件替代。
