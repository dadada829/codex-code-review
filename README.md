# Codex Code Review V4.11

用中文向 Codex 发起代码审查。它会按你指定的 Git 版本读取代码，追踪调用方和测试，按影响列出**触发条件、代码位置、实际后果和修复建议**。仅要求审查时保持只读，不改文件、不暂存，也不在远端发表评论。

[快速开始](#快速开始) · [选择审查范围](#选择审查范围) · [V4.11 更新](#v411-更新) · [测试与评测](#测试与评测) · [MIT 许可证](LICENSE)

## 审查结果示例

下面的例子来自 [C07 重试配置用例](code-review-evals/cases/C07/)。业务约定允许租户把重试次数设为 `0`。一次简化把原来的显式判断改成了 `return settings.get("retries") or 3`。

> **[P2] 租户禁用重试后，任务仍会重试 3 次 — [app.py:2](code-review-evals/cases/C07/staged.py#L2)**
>
> **触发与影响**　租户配置 `{"retries": 0}` 后，任务应禁用重试。暂存版本返回 3，租户无法通过该配置关闭重试。
>
> **静态推导**　[基线实现](code-review-evals/cases/C07/before.py#L3) 仅在值为 `None` 时返回默认值。暂存版本的 `or 3` 将合法的 `0` 也视为假值。配置为 `1` 时两个版本都返回 `1`。
>
> **修复与回归**　恢复对 `None` 的显式判断。建议断言 `retries({"retries": 0}) == 0`，同时核对缺少配置和显式传入 `None` 时仍返回 3。

报告将已确认缺陷和待验证的疑点分开，结尾说明实际检查了哪些内容、还有哪些路径无法核实。需要发给团队时，可以要求 Codex 按[报告模板](code-review/assets/report-template.md)输出。

## 快速开始

需要 Codex、Python 3.7+ 和支持 `--no-lazy-fetch` 的 Git。收集脚本只使用 Python 标准库。如果系统使用 `python3`，请将下文的 `python` 换成 `python3`。

```sh
python --version
git --no-lazy-fetch --version
git clone https://github.com/dadada829/codex-code-review.git
cd codex-code-review
```

只需安装 [code-review/](code-review/) 目录。下面的命令安装到个人技能目录。若只想让某个项目使用它，把整个目录复制到目标项目的 `.agents/skills/` 下即可。

**Windows PowerShell**

```powershell
$skills = Join-Path $HOME '.agents/skills'
$target = Join-Path $skills 'code-review'
if (Test-Path -LiteralPath $target) { throw "已存在 $target，请先核对版本。" }
New-Item -ItemType Directory -Path $skills -Force | Out-Null
Copy-Item -LiteralPath './code-review' -Destination $target -Recurse
```

**macOS / Linux**

```sh
skills="$HOME/.agents/skills"
if [ -e "$skills/code-review" ]; then
  echo "已存在 $skills/code-review，请先核对版本。"
else
  mkdir -p "$skills" && cp -R ./code-review "$skills/"
fi
```

**已有旧版**时，先找到当前使用的 `code-review/SKILL.md`，查看开头的 `metadata.version`。如果旧版位于 `~/.codex/skills/code-review/`，请在原位置更新，避免重复安装。先备份本地修改，再用新版 `code-review/` 目录替换旧版。V4.11 的版本字段为 `version: "4.11"`。

在待审项目中新开 Codex 会话，输入一条请求即可开始。

```text
$code-review 审查整个仓库，按模块列出已确认的缺陷和未覆盖的路径。
```

需要更详细的报告时，可以直接使用下面这段请求。

```text
$code-review 请只读审查整个仓库的 HEAD 快照，按影响从高到低报告问题。
从实际入口追踪到最终返回值、写入或外部调用，核对业务约定、调用方和现有测试。
每项发现给出文件和行号、最小触发条件、预期与实际结果、影响范围和关键代码路径。
注明哪些结论已经复现，哪些来自静态推导。给出最小修复建议和可直接转成测试的断言。
证据不足的疑点单列，说明还缺什么。结尾汇总已查模块、实际执行的检查和覆盖缺口。
```

## 选择审查范围

**全仓审查**默认读取 HEAD 的完整已提交快照，工作区干净时也能检查已有缺陷。**变更审查**聚焦本次改动引入或扩大的问题。想同时覆盖两者，可以说“审查整个仓库和全部本地改动，分开报告结果”。

| 在 Codex 中输入 | 实际检查范围 | 收集脚本参数 |
| --- | --- | --- |
| `$code-review 审查整个仓库` | HEAD 的完整提交树，可加 `--head REV` 指定其他版本 | `--scope repository` |
| `$code-review 检查所有本地改动` | 暂存、未暂存和未被忽略的未跟踪文件 | `--scope all` |
| `$code-review 只审查暂存区` | 即将提交的内容，支持首次提交前的新增文件 | `--scope staged` |
| `$code-review 只看未暂存的已跟踪文件` | 暂存区与工作区的差异 | `--scope unstaged` |
| `$code-review 审查最近一次提交` | 与第一父提交比较，根提交按新增内容检查 | `--scope commit --head HEAD` |
| `$code-review 审查当前分支相对 main 的改动` | 从共同祖先到当前提交，不含本地未提交改动 | `--scope branch --base main --head HEAD` |

**提交前为什么要单独审查暂存区？** 如果把错误代码加入暂存区后，只在编辑器里修好了它，下一次提交仍然会带上错误。`staged` 能看到将要提交的版本，`all` 会分别检查两层。可以对照 [C01](code-review-evals/cases/C01/) 和 [C02](code-review-evals/cases/C02/) 看这两种情况。

想单独查看脚本收集的文件清单，可以从本仓库根目录运行下面的命令。`.` 代表当前仓库，也可以换成其他本地仓库的路径。脚本输出 JSON 清单，后续由 Codex 读取对应版本的代码并判断是否存在缺陷。

```sh
python code-review/scripts/collect_changes.py --repo . --scope repository
```

分支和标签同名时，用 `refs/heads/release`、`refs/tags/release` 等完整引用或提交 ID 指定版本。浅克隆缺少父提交时，单提交审查会报错，不能据此判断没有变更。

## V4.11 更新

| 场景 | 处理方式 |
| --- | --- |
| Git 布尔属性与 `set`、`unset` 过滤器驱动重名 | 仅在同名驱动可能生效时提示 `filter-ambiguous`，附带属性值供核实。收集器不会执行过滤器 |
| 审查回答夹带额外字段、绝对路径或越界路径 | 创建裁决表和计分时都拒绝。格式合法但定位错误的相对路径仍进入定位准确率统计 |
| 想知道更详细的提示词是否有用 | 新增 6 个跨文件用例和 2 个历史修复样本，用独立会话对比 V4.9 与 V4.10 的 `SKILL.md`，分别统计检出、误报和证据完整率。详见[对照报告](code-review-evals/paired/results/report.md) |

### V4.10 更新

本版修复两处 Git 边界问题，细化审查提示词和报告模板，新增 3 项自动化测试。

| 场景 | V4.10 的处理方式 |
| --- | --- |
| 本地 `info/grafts` 改写了提交的父子关系 | 在 Git 子进程中隔离嫁接记录，按原始历史解析 `HEAD^`、`HEAD~1` 和分支共同祖先 |
| 过滤器名称恰好是 `unspecified` | 仅标记实际使用该驱动的文件，忽略未设置或已重置的过滤器属性 |
| 日常代码审查 | [Skill](code-review/SKILL.md) 和[报告模板](code-review/assets/report-template.md) 要求说明触发条件、调用路径、预期与实际、证据及回归断言 |
| 对照评测 | [评测提示词](code-review-evals/prompt.md) 增加三种完整 JSON 示例，覆盖确认缺陷、未发现缺陷和审查失败 |

### V4.9 更新

修复了 `all` 和 `unstaged` 对可选过滤器的误报，新增 2 项回归测试。

当文件指定了 `filter=demo`，但 Git 只配置了 `filter.demo.required=false` 时，收集器会正常比较内容，不再把文件列入 `unverified`。同一配置有多个值时，以最终生效的值为准，包括后续清空的命令。

如果 `clean` 或 `process` 命令生效，或 Git 要求 `required=true`，收集器仍会临时禁用过滤器并提示核实相关文件。

### V4.8 更新

本版修复 3 个本地审查问题，新增 4 项回归测试。

| 场景 | V4.8 的处理方式 |
| --- | --- |
| 修改文件后大小和修改时间都与暂存时相同 | `all` 和 `unstaged` 在索引副本上清除普通已跟踪文件的状态缓存，让 Git 重新比较内容，保留换行转换规则和待添加标记 |
| 过滤器只配置了 `required=true`，缺少处理命令 | 收集期间禁用该过滤器，将受影响的路径标为 `filter`，继续检查其他文件 |
| 工作区内有未跟踪的嵌套 Git 仓库 | `all` 保留目录记录，在 `unverified` 中标为 `nested-repository` 并提示内部文件尚未检查 |

重新比较内容会增加磁盘读取量，大型仓库可能耗时更长。只审暂存区时仍使用 `staged`。如需检查嵌套仓库内部的改动，请把该目录作为独立仓库指定给 Codex。

### V4.7 更新

本版修复 4 个问题，新增 6 项回归测试。

| 场景 | V4.7 的处理方式 |
| --- | --- |
| 分离索引转换时 Git 重新检查文件 | 在空的临时工作区转换索引副本，转换前禁用外部过滤器。仅审暂存区时也适用 |
| 复算 V4.0 的历史分数 | 校验所选组的原始回答、裁决和已保存得分，再逐项比较复算结果。文件被改动或分数不一致时停止回放 |
| 修改当前样本的行号 | 评分计算测试使用冻结的回答和标注。当前样本的文件和行号由独立的标注测试检查 |
| 补查非 UTF-8 文件名 | 通过 `--index-path-hex` 传入 Git 原始路径字节的十六进制表示，未匹配的路径在 `missing_index_paths_hex` 中列出 |

补查文件时，保留首次收集的 `snapshot`，把下面的 `HEX` 换成清单中的 `path_hex` 或 `old_path_hex`。可以与普通路径一起查询。

```sh
python code-review/scripts/collect_changes.py --repo . --scope staged --expect-snapshot SNAPSHOT --index-path-hex HEX --index-path README.md
```

### V4.6 更新

本版修复 5 个问题，新增 5 项回归测试。

| 场景 | V4.6 的处理方式 |
| --- | --- |
| Git 过滤器名称包含 `=` | 分开传入配置键和值，工作区比较时禁用外部过滤器，并保留待核实路径 |
| `git add -N` 与真正暂存空文件相互切换 | 指纹能识别变化。`intent_to_add` 单独列出相关占位路径，`index_entries` 只保留实际索引对象 |
| 补查调用方时使用 `./client.py` 或 Windows 路径 | 规范化仓库相对路径，`missing_index_paths` 列出未匹配的请求，并给出警告 |
| 缺少必要的评测上下文 | 按[必需文件清单](code-review-evals/required_files.json)核对 C03 的调用方和 C01、C02 的工作区样本 |
| 当前题库发生变化 | `--replay` 使用[冻结的 V4.0 标准答案](code-review-evals/results/rubric.v4.0.json)，复算前核对原始清单中的哈希 |

### V4.5 更新

本版修复 5 个问题，补上 C03 的真实调用测试，共新增 8 项自动化测试。

| 场景 | V4.5 的处理方式 |
| --- | --- |
| 审查过程中有人再次暂存文件 | 保留基线提交和相关文件的对象 ID。补查调用方和给出结论前核对同一份索引，发现变化就重新收集 |
| 用户级 Git 忽略规则排除了业务约定或调用方 | 评测工具显式暂存指定文件，逐个核对 HEAD 和暂存区的原始内容 |
| 无缺陷用例缺少文件 | 生成和评分前检查每道题的必需文件。生成中途失败时清理临时结果，允许用原路径重试 |
| 分离索引留下多个历史版本 | 在临时目录中识别当前索引依赖的共享文件，只复制实际需要的版本，取证时按对象 ID 读取 |
| 审查裸仓库 | 支持 `repository`、`commit`、`branch`。其余三种模式需要工作区 |
| C03 的调用方改变传参方式 | 新测试实际调用 `client.run()`，检查空批次和非空批次的计数、标签及顺序 |

### 如何复核同一份暂存内容

运行以下命令，先取得 `head`、`snapshot` 和 `index_entries`。第二次调用时把 `SNAPSHOT` 替换为第一次返回的指纹，把 `client.py` 换为要补查的仓库相对路径。

```sh
python code-review/scripts/collect_changes.py --repo . --scope staged
python code-review/scripts/collect_changes.py --repo . --scope staged --expect-snapshot SNAPSHOT --index-path client.py
```

审查时按 [SKILL.md](code-review/SKILL.md) 的只读命令读取 `stage=0` 条目的 `oid`。指纹覆盖 HEAD 和索引清单。未暂存和未跟踪的磁盘内容仍需单独核实。首次提交前 `head` 为 `null`，已删除文件从基线读取。

### V4.4 更新

本版修复 4 个问题，新增 7 项回归测试。

| 场景 | V4.4 的处理方式 |
| --- | --- |
| 审查后再执行 `git add` | 收集器用临时索引副本检查本地改动，避免把禁用过滤器时的文件状态写回真实索引。支持关联工作树和分离索引 |
| 标准答案和回答同时漏掉同一题 | 生成仓库、创建裁决表和评分都按 `cases/` 核对题号。缺题或多题时列出编号并停止 |
| 临时目录位于另一个 Git 仓库内 | 测试限制 Git 向上查找父仓库的范围。收集器也会排除自己的临时文件 |
| 复查历史评测 | [V4.0 报告](code-review-evals/results/report.md)中的提示词、标准答案和评分约定均链接到当时的提交，历史回放测试按原始清单确定题号 |

本地审查需要可写的临时目录。`staged`、`unstaged` 和 `all` 在收集结束后自动清理索引副本。若复制失败，收集器会报告错误，不会退回到真实索引执行工作区比较。

### V4.3 更新

本版修复 6 个问题，新增 6 项回归测试。重点是识别无法可靠比较的范围，并保留可以继续审查的文件。

| 场景 | V4.3 的处理方式 |
| --- | --- |
| 浅克隆中能找到共同祖先，但部分历史被截断 | 检查两侧历史。截断可能隐藏更近的共同祖先时停止比较，不自动拉取 |
| 交叉合并产生多个最佳共同祖先 | 列出候选提交并停止比较。确认基线后可用 `--base` 传入指定的共同祖先 ID |
| 工作区配置了外部内容过滤器 | 比较期间禁用 `clean` 和 `process`，单独标明需核实的路径。子模块只比较指针 |
| 外部差异工具或 `textconv` 可能隐藏代码 | 读取提交和暂存差异时禁用转换。未暂存文件直接对照索引与磁盘内容 |
| 索引含 `assume-unchanged` 或 `skip-worktree` | 列出可能被跳过的路径，保留原索引标记 |
| 评测答案引用不存在的文件或越界行号 | 根据待审暂存版本检查文件名和每个允许的行号，错误标注会阻止生成样本和评分 |

**如何理解空清单**　`all` 和 `unstaged` 可能同时返回 `warnings` 和 `unverified`。例如，`{"path":"app.py","reason":"assume-unchanged"}` 表示索引标记可能隐藏该文件的修改。即使 `changes` 为空，也需要先核对这些路径。过滤器路径的原始字节差异可能来自格式转换，子模块内部的工作区改动需要单独审查。

### V4.2 更新

[本次升级](https://github.com/dadada829/codex-code-review/commit/665cfc8d3962a3758594097adcd7c7f09aad0883) 修复了 6 个问题，新增 6 项回归测试。

| 场景 | V4.2 的处理方式 |
| --- | --- |
| 子模块配置了 `ignore = all` | 仍列出子模块指针变更，区分指针更新和子模块内部的未提交改动 |
| 本地存在 `git replace` 记录 | 读取指定提交的原始文件树和父提交 |
| 部分克隆缺少必要对象 | 禁止按需下载，读取失败时说明覆盖缺口 |
| 文件名无法按 UTF-8 解码 | 保留正常文件和异常路径的原始字节，返回 `warnings` |
| 评测标准答案填写错误 | 生成样本仓库、创建裁决表和评分前，校验根因 ID、文件、依据、行号和级别 |
| 某个用例未完成审查 | [提示词](code-review-evals/prompt.md)和[评分器](code-review-evals/score.py)统一要求 `status` 为 `failed`、`findings` 为空数组，并在 `note` 中说明原因 |

直接使用 JSON 清单时，请检查 `warnings`。无法解码的 `path` 或 `old_path` 为 `null`，原始字节以十六进制保存在 `path_hex` 或 `old_path_hex` 中。报告中应列出仍未核实的路径。

## 测试与评测

### 运行 V4.11 的 86 项自动化测试

在仓库根目录执行，需要 Python 3.9+ 和支持 `--no-lazy-fetch`、`git init -b` 的 Git。

```sh
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s code-review-evals -v
```

| 测试集 | 数量 | 检查内容 |
| --- | ---: | --- |
| [Skill 本体](tests/) | 43 | 在临时 Git 仓库中验证六种审查范围和 Git 边界情况，检查入口与资源链接 |
| [教学用例与评分器](code-review-evals/test_eval.py) | 33 | 验证 8 个教学用例的行为、提示词示例、标注校验、失败处理和评分回放 |
| [提示词对照](code-review-evals/test_compare.py) | 10 | 运行 6 个跨文件用例，检查历史补丁构建、证据计分、失败分母和结果回放 |

### V4.9 与 V4.10 的提示词对照

两个独立会话各审查 8 个暂存补丁，包括 6 个跨文件用例和 Django、Requests 各 1 个历史修复的逆向补丁。两组都检出全部 6 个预设根因，误报 0 条，证据齐全 6/6，级别与预设一致 4/6。本轮未观察到详细提示词带来检出率提升。样本少且每组只跑一次，详见[逐题结果和限制](code-review-evals/paired/results/report.md)及[复算步骤](code-review-evals/README.md#复算或重建提示词对照)。

### 复算 V4.0 的历史对照结果

在 [V4.0 的一次对照](code-review-evals/results/report.md)中，普通审查组和 Skill 组均检出了 8 个合成 Python 仓库中的全部 5 个预设缺陷，均无误报。它比较的是是否使用 Skill，题目和分组与本轮不同，分数不能直接横向比较。

以下命令从仓库根目录运行，复算已保存的回答，无需调用模型。

```sh
cd code-review-evals
python score.py --replay baseline
python score.py --replay skill
```

复现当时的输入可查阅[历史文件清单](code-review-evals/results/manifest.json)和[V4.0 源码](https://github.com/dadada829/codex-code-review/tree/b9fee5ee4d9450b9363671bc656f33f6f7576c1d)。要为新版本发起对照评测或自己添加用例，请参阅[评测教程](code-review-evals/README.md)。

## 阅读源码

想自己写一个类似的 Skill，可以沿着一次审查的执行顺序阅读。

1. [SKILL.md](code-review/SKILL.md) 定义触发条件，选择范围并调用脚本。
2. [collect_changes.py](code-review/scripts/collect_changes.py) 确定 Git 版本，返回分层文件清单。
3. [references/](code-review/references/) 提供正确性、安全与隐私、性能、可维护性、架构和测试六类专项规范。Codex 按代码行为选择需要读取的文件，确认缺陷后再按[分级规则](code-review/references/severity.md)判断影响。
4. [评测用例](code-review-evals/cases/)和[评分约定](code-review-evals/grading.md)展示如何用业务规则、改动前后的代码和独立标注检查漏报与误报。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
