# Codex Code Review V4.11

用中文向 Codex 发起代码审查。它会按你指定的 Git 版本读取代码，追踪调用方和测试，按影响列出**触发条件、代码位置、实际后果和修复建议**。仅要求审查时保持只读，不改文件、不暂存，也不在远端发表评论。

[快速开始](#快速开始) · [选择审查范围](#选择审查范围) · [V4.11 更新](#v411-更新) · [测试与评测](#测试与评测) · [MIT 许可证](LICENSE)

## 审查结果示例

下面用 [C07 重试配置](code-review-evals/cases/C07/) 演示单项发现。审查范围为基线到暂存区的改动，修复只在临时副本中验证。

> **[P2] 显式禁用重试时，配置函数仍返回 3 — [app.py:2](code-review-evals/cases/C07/staged.py#L2)**
>
> **已复现**　调用 `retries({"retries": 0})`。[配置约定](code-review-evals/cases/C07/contract.md)要求返回 `0`，[基线](code-review-evals/cases/C07/before.py#L3)返回 `0`，暂存版返回 `3`。
>
> **原因与影响**　`or 3` 会把合法的零值替换为默认值，导致显式禁用重试的配置失效。样本只提供配置读取函数，无法据此判断后台实际执行了几次重试。
>
> **建议修复**　在 `retries` 中先用 `value = settings.get("retries")` 取值，再返回 `3 if value is None else value`。仅在缺少配置或显式传入 `None` 时使用默认值。
>
> **建议回归**　断言显式传入的 0 至 10 原样返回，空配置和 `None` 仍返回 3。
>
> **验证记录**　按[教学用例](code-review-evals/test_eval.py)逐一调用上述 13 组输入。基线全部符合约定，暂存版只有 `0` 出错，应用建议改法的临时副本 13 组全部符合约定。

<details>
<summary>展开正式报告示例，同一个函数中的两处独立错误</summary>

#### 结论

[C05 订单汇总](code-review-evals/cases/C05/)的暂存改动引入 2 个独立的 P2 缺陷。重复商品会少算数量，按非字典序录入的商品会改变顺序。一笔订单可能同时受到两者影响。

#### 已确认缺陷

**[P2] 同一商品再次出现时，先前数量被覆盖 — [app.py:4](code-review-evals/cases/C05/staged.py#L4)**

**已复现**　给 `summarize` 传入 `[("A", 2), ("A", 3)]`。[汇总约定](code-review-evals/cases/C05/contract.md)要求累加，基线返回 `[("A", 5)]`，暂存版只保留 `[("A", 3)]`。

**原因与影响**　循环直接赋值，只有重复编号会丢失之前的数量。单一商品编号即可复现，排除了排序的影响。

**建议修复与回归**　将赋值改为 `totals[sku] = totals.get(sku, 0) + qty`。断言上述数量为 5，唯一编号的数量保持原值。

**[P2] 商品首次出现顺序与字典序不同时，返回顺序被改写 — [app.py:5](code-review-evals/cases/C05/staged.py#L5)**

**已复现**　输入 `[("B", 1), ("A", 1)]`。基线按约定保留 B、A，暂存版返回 A、B。

**原因与影响**　返回前的 `sorted` 改写了首次出现的顺序。即使每个编号只出现一次，调用方仍会收到错误的排列。

**建议修复与回归**　返回 `list(totals.items())`。断言上述顺序为 B、A，原本按 A、B 输入时仍保持 A、B。

#### 审查范围与验证

- **版本与覆盖**　对比 [基线](code-review-evals/cases/C05/before.py) 和 [暂存版](code-review-evals/cases/C05/staged.py) 的 `summarize`，核对数量及返回顺序。
- **共用验证**　在临时副本逐一调用上述两组输入、正常对照 A×2、B×3，以及组合输入 B×2、A×1、B×3。组合输入应返回 B×5、A×1，暂存版返回 A×1、B×3。只修数量仍会错序，只修顺序仍会少算，两处都修后 4 组输入全部符合约定。

</details>

<details>
<summary>展开无确认缺陷、审查受阻和待验证的写法</summary>

**已完成，未发现缺陷。** 在 [C02 票种标签](code-review-evals/cases/C02/) 的暂存改动中未发现可确认的问题。对照基线和暂存版，11、12、13 岁依次返回 `child`、`standard`、`standard`。工作区另有未暂存修改，不计入本次结论。

**部分受阻（假设场景）。** 已核对导出入口，但缺少最终写入器的源码，无法确认文件内容。以下结论只覆盖已读取的输入校验逻辑。

**待验证（同一假设场景）。** 导出入口传给写入器的记录含完整联系方式。检查写入器的字段映射，或用虚构值核对最终文件。若只保留约定的末四位，就可排除该疑点。

</details>

**为什么这个例子是 P2？** 只有显式配置为 `0` 时，调用方才会得到错误的重试次数。现有证据能证明配置失效，无法证明所有常规请求都受影响，也没有高成本恢复的依据。若调用方对所有常规请求都强制传入 `0`，导致主要流程的重试策略系统性失效，就有依据升为 P1。

### 如何复核缺陷级别

```text
$code-review 只读复核上一份报告的缺陷分级，沿用原审查范围和版本。
请核对触发条件、受影响的实际入口、备用路径和恢复步骤。
每个根因给出一个级别和决定性证据。调整级别时说明原因，证据不足的疑点单列。
```

优先遵循用户或项目约定。[默认分级规则](code-review/references/severity.md)区分核心能力中断、主要流程受损、特定场景的实质损害和轻微偏差。单次故障需要高成本恢复也可独立支持 P1。测试自身出错时，检查影响是否从局部验证扩大到验收或发布决定。可用[七组离线对照](code-review-evals/README.md#复核相邻级别的判断依据)检查备用入口、配置、恢复方式和实际输出如何改变判断。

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
$code-review 请只读审查整个仓库的 HEAD 快照，按报告模板在对话中输出正式 Markdown 报告。
按影响从高到低排列已确认缺陷。审查受阻时，先说明影响哪些判断。
从实际入口追踪到最终返回值、写入或外部调用，核对业务约定、调用方和现有测试。
每项发现给出文件和行号、最小触发条件、预期与实际结果、影响范围和关键代码路径。
同一根因只报告一次。注明哪些结论已经复现，哪些来自静态推导。
指出具体修改位置、应保留的行为，给出能暴露缺陷的断言和一个正常对照。
把建议补测与实际验证分开，注明执行过的命令、所测版本和结果。
证据不足的疑点单列，说明还缺什么。结尾汇总已查模块、实际执行的检查和覆盖缺口。
```

可以按需精简[报告模板](code-review/assets/report-template.md)。只有一项发现时可直接给出证据与修复建议。全仓审查应分别列出文件清单进度和实际审读范围。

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

**合并冲突还没解决时能审查吗？** 可以继续检查独立文件。收集器会用 `unverified` 中的 `reason=unmerged` 列出冲突路径及实际存在的索引阶段，保留各方版本。同一路径在同一层的冲突和普通修改只列一次。编辑器里已经删掉冲突标记，也要核对索引是否已经记录解决结果。

**如何核对公开 API？** 可以说“用 $code-review 核对本次改动里的文档示例和公开签名”。[正确性规范](code-review/references/correctness.md)会沿公开入口检查参数和返回值。例如，位置传参能成功时，还要核实文档承诺的关键字是否生效。

**如何检查并发和失败恢复？** 可以说“用 $code-review 审查本地改动，比较失败后立即重试和清理完成后重试的结果”。[状态一致性规范](code-review/references/state-consistency.md)还会追踪最后一名等待者离开后谁接收清理异常，以及旧回调能否删掉刚登记的新任务。关闭涉及等待时，分别检查正常返回、内部超时和外部取消后能否提交新任务。若完成的任务仍持有请求数据，再按[性能规范](code-review/references/performance.md)核对额外占用和释放时机。

### 如何审查测试有效性与覆盖

```text
$code-review 只读审查当前分支相对 main 的测试改动和回归覆盖。
从测试筛选条件追到目标分支，指出缺陷复现时会失败的具体断言。
检查替身是否绕过关键逻辑、预期值是否独立、断言会不会拒绝合法结果。
区分产品缺陷、测试自身错误和覆盖缺口。已有等效覆盖时请引用用例位置。
```

[测试规范](code-review/references/testing.md)说明如何判断测试是否有效。例如，导出结果允许乱序但必须保留重复行。只比较集合会漏掉重复行丢失，逐项比较又会拒绝合法的顺序变化。按每行出现的次数比较就能兼顾两者。参见[离线示例和运行方法](code-review-evals/README.md#单独验证测试审查示例)。

### 如何做架构与可维护性专项审查

```text
$code-review 只读审查当前分支相对 main 的架构和可维护性。
沿实际调用路径核对模块职责、接口兼容和数据所有权，考虑分批发布、回放与回滚。
检查同一业务规则的各个入口，先确认输入口径，再比较边界值。
缺陷写明违反的约定、触发条件和实际后果。设计建议单列，说明能减少哪些改动、需要保留哪些例外。
```

[架构规范](code-review/references/architecture.md)用事件字段改名说明升级顺序如何影响兼容性。[可维护性规范](code-review/references/maintainability.md)用免运费门槛说明如何区分漏改与有意差异。可以运行[六个离线示例](code-review-evals/test_design.py)，按[验证方法](code-review-evals/README.md#单独验证架构与可维护性审查示例)复核判断。

### 如何做性能专项审查

```text
$code-review 审查当前分支相对 main 的性能变化，重点检查列表查询和批量导出。
用相同输入核对业务结果，再比较查询次数、实际读取量或峰值占用。
写清规模、缓存条件和数据来源。实测与静态推导分开，给出修复建议和可验证的回归断言。
```

[性能规范](code-review/references/performance.md)覆盖数据库与远程调用、循环计算、内存与流式读取、并发等待、缓存与批处理、资源管理和界面更新。全仓审查没有历史基线时，可依据项目的性能预算或等价实现核实开销。

例如，[离线订单示例](code-review-evals/test_performance.py)中，50 条订单对应 50 个不同客户，客户缓存为空，每批最多读 20 个。批量读取执行 4 条 `SELECT`，逐个读取执行 51 条，结果和顺序相同。全部命中缓存时两者都只执行 1 条。这里测量的是 SQL 执行次数，无法据此推算线上请求耗时。详见[验证方法](code-review-evals/README.md#单独验证性能审查示例)。

### 如何做安全与隐私专项审查

```text
$code-review 只读审查本次分支改动，以 main 为基线，重点检查权限与隐私。
对照项目权限和字段约定，分别核对正常、异常和后台处理路径的实际接收方。
只用字段路径和虚构样例写报告，列出已确认问题和仍缺证据的部分。
```

[专项规范](code-review/references/security.md)覆盖身份与资源归属、凭证、日志与异常、API 与导出、第三方遥测、缓存与保留期限。判断时先核对具体用途和接收方，再看数据越过边界前是否应用了正确的保护。

例如，工单导出失败时诊断事件只允许包含事件名、工单编号和错误码。若最终生成的事件还包含 `context.contact`，报告应指出触发条件和多出的字段，建议去掉完整工单对象并保留错误码。如果只读到了事件构造器，尚未确认最终输出端的过滤规则，就写明需要核实哪一层。没有投递证据时，不推断线上接收情况。

设计参考包括 [OWASP 授权指南](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html)、[OWASP 日志指南](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html) 和 [W3C 隐私原则](https://www.w3.org/TR/privacy-principles/)。审查具体项目时以适用的业务和数据处理约定为依据。

### 如何追踪跨文件调用

可以说“用 $code-review 审查暂存区，找出受接口改动影响的调用方。给出一组实际输入，跟到最终返回值或写入结果，并说明哪些入口有保护。”

例如 [C03 的调用方](code-review-evals/cases/C03/client.py) 传入一次性生成器。[待审实现](code-review-evals/cases/C03/staged.py) 先遍历计数，再遍历取标签。传入列表时两次遍历都能读到数据，从实际入口导入两条记录却会返回数量 2 和空标签列表。[跨文件调用链规范](code-review/references/call-chain.md)说明怎样追踪别名、包装层和最终使用结果的位置。

审查自动注册或事件分发时，Skill 会结合[调用链](code-review/references/call-chain.md)和[正确性](code-review/references/correctness.md)核对选择规则、接收者和实际参数。例如，批次完成后应分别归档和更新统计。即使总共执行两次，也可能是统计重复而归档遗漏。若约定允许任一写入器完成交付，则按最终内容和交付次数判断。[两组对照示例](code-review-evals/test_dispatch.py)展示了这两种情况。

手动查找未改动的调用方时，先获取暂存区指纹，再把 `SNAPSHOT` 换成首次返回的 `snapshot`。在包含 C03 样本的仓库里可以这样查。

```sh
python "SKILL_DIR/scripts/collect_changes.py" --repo . --scope staged
python "SKILL_DIR/scripts/collect_changes.py" --repo . --scope staged --expect-snapshot SNAPSHOT --index-search "summarize"
```

将 `SKILL_DIR` 换成当前 Skill 目录的绝对路径。`index_matches` 给出字面量命中的候选文件，`index_entries` 提供对象 ID。可以重复传入 `--index-search` 匹配任一名称。命中可能来自同名定义、注释或测试，需要读源码确认绑定。若返回 `index_search_incomplete`，还有未核实的引用范围。

该参数可用于 `staged`、`unstaged` 和 `all`，搜索对象始终是索引中的内容。检查工作区时另行核对本地修改和新增文件。搜索只补充审查证据，原始变更清单保持不变。

### 如何查看提交快照

想单独查看脚本收集的文件清单，可以从本仓库根目录运行下面的命令。`.` 代表当前仓库，也可以换成其他本地仓库的路径。脚本输出 JSON 清单，后续由 Codex 读取对应版本的代码并判断是否存在缺陷。

```sh
python code-review/scripts/collect_changes.py --repo . --scope repository
```

分支和标签同名时，用 `refs/heads/release`、`refs/tags/release` 等完整引用或提交 ID 指定版本。浅克隆缺少父提交时，单提交审查会报错，不能据此判断没有变更。

### 大仓库如何分批审查

可以直接说“用 $code-review 审查整个仓库。清单过长就分页，按模块追踪调用链，最后分别说明清单是否收齐、实际读了哪些代码、还有哪些路径没核实。”

手动检查时，第一条命令取前 25 个条目。若返回的 `page.next_cursor` 有值，把它原样替换到第二条命令的 `NEXT_CURSOR`，继续读取。首页可以加 `--head REV`，后续由游标固定到同一提交。

```sh
python code-review/scripts/collect_changes.py --repo . --scope repository --page-size 25
python code-review/scripts/collect_changes.py --repo . --scope repository --page-size 25 --cursor "NEXT_CURSOR"
```

`page.offset` 是本页之前的条目数，从 0 开始。清单收齐时，`page.next_cursor` 为 `null`，累计条目数等于 `page.total`。某页太长时可沿用原游标并减小每页条数。不要把列出的文件数当成已审读的文件数。

分页仅用于 `repository`，不传分页参数时仍返回完整清单。分页限制单次输出的条目数，每次仍需读取整个 Git 提交树。能够直接在程序内处理完整 JSON 时，一次收集更省时。

## V4.11 更新

### 异步流程、公开接口与测试分级

| 审查场景 | 现在会核对什么 |
| --- | --- |
| 异步循环一直等不到退出 | [状态一致性规范](code-review/references/state-consistency.md)追踪谁能改变退出条件，等待已完成的任务时能否让清理回调执行。关闭被打断时，分别检查正常完成、内部超时和外部取消后的状态 |
| 任务结束后请求数据仍占用内存 | [性能规范](code-review/references/performance.md)按实际存活的独立对象计数，区分多个条目共享一份数据、缓存额外占用和无界增长 |
| 公开示例和实现可能不一致 | [正确性规范](code-review/references/correctness.md)检查文档中的关键字是否真正生效、返回值能否按示例使用，沿包装层排除已有的兼容处理 |
| 测试通过却没有验证目标行为 | [测试规范](code-review/references/testing.md)核对断言时机和实际入口。[分级规范](code-review/references/severity.md)区分局部验证失效与实际改变验收或发布结果的错误 |
| 同一改动包含多个独立问题 | [主提示词](code-review/SKILL.md)要求定稿前回看未检查的公开用法和异常出口，再逐项核对已确认的根因是否写进报告 |

本轮新增 12 项[自动化测试](#测试与评测)，总计 164 项。离线示例用于验证触发条件和可观察的后果。检出率、误报率和分级准确率需另做独立盲审。

### Git 证据与评测工具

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

审查时按[取证指南](code-review/references/git-evidence.md)的只读命令读取 `stage=0` 条目的 `oid`。指纹覆盖 HEAD 和索引清单。未暂存和未跟踪的磁盘内容仍需单独核实。首次提交前 `head` 为 `null`，已删除文件从基线读取。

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

### 运行仓库中的 164 项自动化测试

在仓库根目录执行，需要 Python 3.9+ 和支持 `--no-lazy-fetch`、`git init -b` 的 Git。

```sh
python -B -m unittest discover -s tests -v
python -B -m unittest discover -s code-review-evals -v
```

| 测试集 | 数量 | 检查内容 |
| --- | ---: | --- |
| [Skill 本体](tests/) | 59 | 在临时仓库运行主提示词里的六组范围参数和按需指南里的命令，验证索引搜索、快照分页、合并冲突、专项选读、资源链接及分级定义 |
| [教学用例与评分器](code-review-evals/test_eval.py) | 36 | 验证 8 个教学用例、提示词示例、标注校验、重复与漏报、失败处理、分级独立计分和评分回放 |
| [提示词对照](code-review-evals/test_compare.py) | 10 | 运行 6 个跨文件用例，检查历史补丁构建、证据计分、失败分母和结果回放 |
| [完整仓库评测](code-review-evals/test_forward_eval.py) | 13 | 检查历史树、材料隔离、独立题库、旧快照兼容、分级校准、修复证据和成本记录。离线使用临时仓库 |
| [隐私教学示例](code-review-evals/test_privacy.py) | 4 | 使用虚构字段核对异常事件、最终写入结果、岗位可见范围和测试失败信息 |
| [性能教学示例](code-review-evals/test_performance.py) | 5 | 在内存 SQLite 中核对实际查询数、分批与缓存条件，比较提前停止和完整读取时消费的输入量 |
| [架构与可维护性教学示例](code-review-evals/test_design.py) | 6 | 验证版本混用、历史回放、快照隔离、规则边界、金额口径和请求间状态 |
| [测试审查教学示例](code-review-evals/test_testing.py) | 9 | 核对用例执行、预期值来源、替身范围、异常来源、重复项、重试去重、资源释放、异步结束时机和回调顺序 |
| [公开接口、隐式调用与对象生命周期](code-review-evals/test_dispatch.py) | 9 | 核对文档关键字、返回值用法、事件分发、错投与正常回退、成员存储与绑定、隐式读取、写入器替换和失败后重试 |
| [异步状态对照](code-review-evals/test_async_state.py) | 6 | 核对循环退出条件、关闭中断后能否提交任务、立即重试、清理异常的接收者、旧回调误删新任务和上下文持有的对象数 |
| [缺陷分级教学示例](code-review-evals/test_severity.py) | 7 | 对照测试失效与验收结果、备用入口、恢复时限、调用方配置、回滚后的数据、展示格式和实际导出内容 |

### 在完整仓库中审查原始提交

[完整仓库评测教程](code-review-evals/forward/README.md)用 Humanize、Pluggy 和 Click 的 6 个真实提交构建审查材料，保留两侧目录树、未修改的调用方和同次提交中的其他改动。主评测包含 4 个已复现的根因和 3 个对照提交。另用同一份代码配合模拟部署条件，单独检查 P1 与 P2 的判断。评测端可记录实测耗时、输入输出 token 和逐条修复结果。

[生命周期专项题库](code-review-evals/forward/lifecycle.md)另有 6 个真实提交，覆盖监听器解绑、任务取消、资源关闭、事务回滚和异步方法识别。7 个根因和 2 个正常对照单独计分。审查时可沿[调用链](code-review/references/call-chain.md)确认操作对象，再按[状态一致性](code-review/references/state-consistency.md)核对旧操作结束后留下的状态。

自动化测试验证评测流程。比较两版 Skill 的审查效果还需在独立会话中作答和裁决。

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

1. [SKILL.md](code-review/SKILL.md) 负责选择审查对象、追踪具体行为、核对反证、判断缺陷和组织报告。复核已有发现时沿用原触发条件，逐项说明问题仍存在、已消除或证据不足。
2. [collect_changes.py](code-review/scripts/collect_changes.py) 确定 Git 版本，返回分层文件清单。
3. [references/](code-review/references/) 提供正确性、跨文件调用链、状态一致性、安全与隐私、性能、可维护性、架构和测试八类专项规范。Codex 按代码行为选择需要读取的文件，确认缺陷后再按[分级规则](code-review/references/severity.md)判断影响。
4. [评测用例](code-review-evals/cases/)和[评分约定](code-review-evals/grading.md)展示如何用业务规则、改动前后的代码和独立标注检查漏报与误报。

### 如何按需读取 references

在入口里写清楚何时读取哪份文件、读完要核实什么。Codex 按当前任务打开相应链接。收集脚本只返回 Git 数据，不会自动把这些 Markdown 文件加载到上下文中。

| 触发条件 | 要读取的指南 | 核对结果 |
| --- | --- | --- |
| 收集清单后读取代码、调用方、配置或测试 | [对应版本取证](code-review/references/git-evidence.md) | 按只读前缀和清单中的对象 ID 读取，区分基线、索引与工作区 |
| 全仓清单过长，或返回了 `page` | [提交树分页](code-review/references/repository-pages.md) | 提交 ID 一致，条目连续且总数正确 |
| 暂存区需要补查未改动的调用方、配置或测试 | [索引补查](code-review/references/git-index.md) | 使用原指纹查到对应版本的对象 |
| 命令失败、冲突、特殊路径或返回警告 | [Git 异常处理](code-review/references/git-exceptions.md) | 明确可继续审查的路径和剩余缺口 |

例如，只审用户贴出的免运费条件补丁时，按[正确性](code-review/references/correctness.md)和[测试](code-review/references/testing.md)检查临界值，无需读取 Git 指南。确认缺陷或用户要求复核级别时读[分级规则](code-review/references/severity.md)，用户要求正式报告时再读[报告模板](code-review/assets/report-template.md)。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
