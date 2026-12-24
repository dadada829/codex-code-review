# 给 Code Review Skill 写测试

用一份业务约定、一段改动和独立保存的标准答案，检查模型能否认出具体错误，同时放过正确改动。这里有两套独立的题库。[V4.0 教学题](results/report.md)比较普通审查和 Skill 审查，[V4.11 提示词对照](paired/results/report.md)比较两版 `SKILL.md`。

## 复算或重建提示词对照

在 `code-review-evals` 下运行。复算只需要 Python 3.9+，无需网络或再次调用模型。

```sh
python compare.py score paired/results/a.json paired/results/a.marks.json
python compare.py score paired/results/b.json paired/results/b.marks.json
```

重新准备样本时，在本项目的完整 Git 克隆中使用以下命令。`../sources/H01` 和 `../sources/H02` 是各自项目的本地 Git 克隆，需要包含[来源清单](paired/sources.json)指定的修复提交和父提交。也可离线提供 `题号/提交哈希/原仓库相对路径` 下的原始文件。生成器核对 Git 对象 ID，不执行第三方项目代码。

```sh
python compare.py prepare ../sources ../run
```

1. 使用尚不存在的输出目录。核对生成的 `manifest.json` 和[本轮清单](paired/results/manifest.json)。要复现本轮，请使用发布本报告时的仓库版本，保留两个历史提交。清单含基线树、暂存树和按 LF 计算的文件摘要。
2. 给两个无上下文的独立会话分别提供 `../run/a/code-review` 和 `../run/b/code-review`，都只读 `../run/inputs`，按其中的 `prompt.md` 依次静态审查 P01 至 P06、H01、H02。要求使用各自目录指定的 Skill，禁止执行样本代码、联网或读取其他文件。分别保存首次原始回答。
3. 执行 `python compare.py init ../run/a.json ../run/a.marks.json`。按[裁决规则](paired/grading.md)填写每条发现的根因 ID 或 `null`，再依次填写四个证据分。执行 `python compare.py score ../run/a.json ../run/a.marks.json`，对 b 组重复这两步。得分按全部、自编、历史三个范围输出。

## 先动手改一个教学用例

打开 [C05 业务约定](cases/C05/contract.md)、[原实现](cases/C05/before.py) 和 [待审实现](cases/C05/staged.py)。商品汇总原来累加数量并按首次出现排序。新代码改了两个地方。怎样证明它们是两个独立的问题？

| 输入 | 只验证什么 | 原实现 | 待审实现 |
| --- | --- | --- | --- |
| A 买 2 件，再买 3 件 | 数量累加 | A 共 5 件 | A 只有 3 件 |
| B 和 A 各买 1 件，B 先出现 | 返回顺序 | B、A | A、B |

第一个输入只有一个商品，不会受排序影响。第二个输入没有重复编号，不会受覆盖影响。由此给 [rubric.json](rubric.json) 的 C05 写入两个独立 ID，分别是 `quantity` 和 `order`。在 [test_eval.py](test_eval.py) 的 `test_C05_distinct_causes` 中可以看到对应断言。

再看 C01 和 C02。这两题的 `worktree.py` 模拟暂存后又编辑了一次的文件。C01 只有暂存版本有问题，C02 只有工作区有问题。两题都只审暂存区，因此应该一报一不报。

## 路径如何分工

| 路径 | 谁使用 |
| --- | --- |
| 同级的 `code-review/` | 被测 Skill。正常审查时无需读取本评测目录 |
| `cases/Cxx/` | 出题人维护业务约定、原实现、暂存实现和可选上下文 |
| [required_files.json](required_files.json) | 声明每道题依赖的额外输入，缺少时停止生成和评分 |
| [prepare.py](prepare.py) | 将每题还原为一个真实的本地 Git 仓库 |
| [prompt.md](prompt.md) | 两组共用的审查任务和返回格式 |
| [rubric.json](rubric.json)、[grading.md](grading.md) | 评分人持有的参考答案和评分约定 |
| [score.py](score.py) | 创建裁决表、校验填写情况、汇总分数 |
| `results/` | V4.0 两组回答、根因匹配记录、得分和结论 |

## 复算 V4.0 的教学题结果

在解压后的 `code-review-evals` 目录打开终端。以下命令使用 Python 3.9+ 标准库，运行完整测试和生成仓库需要 Git。只复算已保存的回答不会调用模型。

```powershell
python -B -m unittest -v
python score.py --replay baseline
python score.py --replay skill
```

`--replay` 按 [manifest.json](results/manifest.json) 校验 [V4.0 标准答案](results/rubric.v4.0.json)，并按[回放文件清单](results/replay.v4.0.sha256.json)校验所选组的回答、裁决和得分。清单来自 [V4.0 首次发布的 6 个结果文件](https://github.com/dadada829/codex-code-review/tree/416d588721ed7266e47c85eae9eb178f50d07761/code-review-evals/results)。校验前会把 Windows 的 CRLF 换行统一为 LF。校验失败或复算结果与保存的得分不一致时，命令报错退出。

历史复算和评分计算测试独立于当前样本。新评测的 `--init` 和 `--marks` 始终检查当前样本和标注。

其中 9 项测试执行 8 个教学用例。C03 既检查迭代器行为，也通过真实的 `client.run()` 核对前后版本。其余测试检查样本生成、评分器和本轮记录。测试全部通过表示评测材料能工作，模型表现要看两份分数。

## 重新发起一次教学题审查

V4.10 的 [prompt.md](prompt.md) 细化了审查步骤和输出要求。示例中的 R01 至 R03 只演示 JSON 格式。新一轮的两组应使用完全相同的提示词，并在同一轮内比较。若要单独衡量提示词的影响，固定 Skill 和其他设置，只更换提示词。

在生成仓库、创建裁决表和评分前，工具会检查 `cases/` 中的目录名与 `rubric.json` 中的编号是否完全一致。即使原回答和标注同时漏掉同一题，评分也会停止并给出缺失的编号。所有题目都必须有 `before.py`、`staged.py` 和 `contract.md`，包括没有预设缺陷的题目。另按 `required_files.json` 要求 C03 提供 `client.py`，C01 和 C02 各提供 `worktree.py`。

生成器隔离用户级忽略规则和属性文件。它会在临时目录中显式暂存样本文件，逐个核对基线和暂存内容，全部成功后才生成目标目录。若中途失败，修复原因后可用原路径重试。

每个根因需要用例内唯一的非空 `id`（保留“待裁定”）、非空的 `file` 和 `reason`、正整数行号组成的非空 `lines` 数组和 P0 至 P3 的 `level`。文件名使用生成仓库中的 `app.py`、`README.md` 或实际存在的 `client.py`。每个行号都必须落在对应文件内，`app.py` 按 `staged.py` 计算行数，工作区的 `worktree.py` 不参与定位。未完成的审查按 [prompt.md](prompt.md) 中的示例填写 `failed`、空的 `findings` 和失败原因。复现 V4.0 原始输入时请使用[当时的评测目录](https://github.com/dadada829/codex-code-review/tree/b9fee5ee4d9450b9363671bc656f33f6f7576c1d/code-review-evals)。

1. 执行下面的命令。输出目录必须尚不存在。脚本只在新目录中为每题创建一个本地仓库，提交合成基线并暂存待审版本。不会向远端推送。给审查者提供这些仓库与提示词，保留原始案例、答案和评分文件在审查范围外。

```powershell
python prepare.py ../review-input-01
```

2. 使用两个全新会话，保持模型、推理设置、工具、仓库和顺序一致。第一组明确不加载此 Skill，第二组明确要求使用解压后的 `code-review/SKILL.md`。两组都要求“按输入目录的 prompt.md 审查 C01 到 C08，只读取指定输入和本组获准的 Skill 资源”。若环境允许，用独立工作区限制可见文件。不要给审查者看 `rubric.json` 或此前回答。每组一个会话的方式便于复现本轮，若担心不同案例互相提示，可每题开新会话再合并 JSON。
3. 将两组的原始 JSON 分别保存为 UTF-8 文件。以下以新一组 `run01.json` 为例。先创建裁决表。

```powershell
python score.py run01.json --init run01.marks.json
```

4. 对照参考答案，逐条给 `labels` 中的“待裁定”填入根因 ID。无依据的报告填 JSON 的 `null`。按实际回答顺序填写，保留 `source`。例如 C05 先报排序、后报累加，填写 `"C05": ["order", "quantity"]`。若只报排序，填 `["order"]`，评分器会将另一个根因计为漏报。若根本没报告缺陷，填 `[]`。不要把空报告和执行失败混为一谈。

```powershell
python score.py run01.json --marks run01.marks.json
```

5. 对另一组重复裁决。逐案检查新命中、新漏报、新误报和分级差异。若回答或参考答案被改动，旧裁决表会被拒绝。该检查只绑定回答与标注，复跑时还应保留当轮完整的样本、Skill 与提示词快照。执行错误要保留原始记录并标记失败，勿删题。

## 自己加一道新题

在新的评测副本中复制 `cases/C05` 为 `cases/C09`，保留旧版结果另存。按以下顺序设计。

1. 先在 `contract.md` 写可观察的业务规则。给出合法输入和期望结果，不泄露具体错误。
2. 写 `before.py` 和 `staged.py`，尽可能只改变一项行为。有调用方时可放在 `client.py`。只有检查暂存区隔离时才需要 `worktree.py`。题目依赖这些文件时，在 `required_files.json` 中声明，例如 `"C09": ["client.py"]`。
3. 给每个独立根因写一个最小反例和一条可推翻它的证据。在 `rubric.json` 加入 C09。没有新增缺陷时填写空的 `bugs` 数组，并写清理由。为新样本增加一条预期行为测试。
4. 更新题号和评分约定，先冻结答案，再让两个新会话审查 C01 到 C09。新评测要求 9 题全都在场。扩题后仍可使用 `--replay` 复算原始的两组结果。
5. 想测真实改进时，优先补充有历史修复证据的真实项目改动。按项目或同一根因分组留出独立样本。已经用来改写 Skill 的题目留作回归，单独统计。
