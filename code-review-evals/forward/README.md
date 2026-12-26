# 完整仓库中的原始变更审查

本页说明默认题库与分级校准。另见[生命周期专项](lifecycle.md)，使用相同的审查任务和评分命令，题号、清单和成绩独立保存。

## 选题范围

本组评估审查者在完整目录树中自行查找约定、调用方和测试的能力。审查请求仅给出目标提交，不点名函数或业务规则。正例使用真正引入问题的提交，保留整次改动。对照采用已核查的正常提交。基线和目标均取自原始 Git 树，不把修复倒放成缺陷。

本轮候选来源为 python-humanize/humanize、pytest-dev/pluggy 和 pallets/click。前两个项目未出现在此前两轮题库中。Click 有过文件级样本，若选用，需要单列为已接触项目。作者筛选过代码和后续修复，资料可能出现在模型训练语料中。本组用作开发回归，正式测量泛化应另选项目。优先选取跨文件改动、易误判的正确改动、轻微但确定的输出错误和需要按实际入口区分的 P1/P2。

审查前冻结完整提交、父提交、两棵树、参考根因及级别。检出按独立根因计，无缺陷题误报按至少收到一条误报的干净题计，级别只在唯一命中上比较。保留首次回答和所有失败，不凭结果删题。新发现先核实，若参考有误保留原始标注和成绩，另报更正。

## 构建审查材料

以下命令在 `code-review-evals` 下执行。首次下载使用完整历史，也可以复用本地含有[清单](cases.json)所列提交的三个可信仓库。准备和评分只读取本地对象，不会拉取缺失提交。

```sh
git clone --no-checkout --no-tags https://github.com/python-humanize/humanize.git ../../sources/humanize
git clone --no-checkout --no-tags https://github.com/pytest-dev/pluggy.git ../../sources/pluggy
git clone --no-checkout --no-tags https://github.com/pallets/click.git ../../sources/click
python forward_eval.py prepare ../../sources ../../trial
python forward_eval.py prepare ../../sources ../../calibration --calibration
```

每次使用尚不存在的输出目录。生成器核对第一父提交、两棵树和后续修复的祖先关系，只打包两棵树中的对象，用统一身份和时间生成两次提交。合并提交按第一父提交比较。每个裸仓库都可执行 `git ls-tree -r HEAD` 和 `git show HEAD:路径`。运行时无需检出文件，也无需执行第三方代码。

1. 保留 `manifest.json` 在评测端。只给审查者同一份 `inputs/` 和各自匿名的完整 Skill 副本。不要提供本页、标准答案、历史仓库或打分材料。文件分开存放不能限制同一用户的访问权限，严格盲审可在独立环境只挂载分发内容。
2. 每轮使用两个不继承上下文的会话。固定模型、推理强度、预算和题序。独立记录每份 Skill 的版本或文件摘要、轮次、首次回答及宿主用量。重复轮次只衡量稳定性。校准题另开会话，避免在主评测中提示触发条件。
3. 先匿名裁决再揭晓版本。主评测包含 6 题，3 个对照、4 个根因。分数同时列出此前未用过的两个项目和已用过的 Click。校准单独报告，它复用同一个提交，不能计作新的独立样本。

## 从首次回答到评分

把[任务](task.md)要求的 JSON 原样存为 `a.json`。以下以 A 组为例，B 组换用独立文件。校准组使用对应的输出目录和独立回答。

```sh
python forward_eval.py init ../../trial ../../a.json ../../a.marks.json
# 人工填写 a.marks.json，保留 source 和 snapshot
python forward_eval.py score ../../trial ../../a.json ../../a.marks.json
```

- `labels` 按发现顺序填入同题根因 ID。依据触发条件和后果匹配，定位与分级独立计分。误报填 `null`，同根因只计第一次命中，重复项计误报。任何题失败时该组整体指标为空，原始计数和失败题号保留。评分前会复核当前题库、任务和仓库版本，请连同评测代码保存本轮快照。
- `repairs` 和发现逐项对齐。每个唯一命中在独立副本中只应用该条建议，记录复现输入、修改、修后结果及相邻行为。复现后修复成功且对照通过填 `{"status":"passed","evidence":"实测日志位置和摘要"}`，实际验证失败用 `failed`。未验证、误报和重复项保留 `null`。覆盖率为已验证数除以唯一命中数，通过率为通过数除以已验证数。未实测时不推断通过率。评分器检查记录格式，证据内容由裁决者核实。
- `usage` 每份回答登记一次。填从发出任务到收到首次回答的秒数 `elapsed_seconds`，宿主报告的全会话输入和输出 token 数 `input_tokens`、`output_tokens`，以及记录来源 `source`。若宿主不提供某项则留 `null`。累计输入量可能含重复上下文，不能推算峰值窗口占用。

## 裁决端的历史依据

| 题号 | 原始提交 | 后续修复 | 核对重点 |
| --- | --- | --- | --- |
| R01 | [Pluggy 85db995](https://github.com/pytest-dev/pluggy/commit/85db9956e0fc5693d8c40847901f0022ca279852) | 对照 | 区分属性名和钩子名后仍按原规则注册 |
| R02 | [Humanize fb61d5a](https://github.com/python-humanize/humanize/commit/fb61d5aae902e4526cd733a90d7a96ecded11b0e) | [11e62ee](https://github.com/python-humanize/humanize/commit/11e62eeedb8990298c3612af82376dc2344d24f8) | 小数的字节显示精度，P3 |
| R03 | [Click 262bdf0](https://github.com/pallets/click/commit/262bdf02288daf9a37b9e815b44acafd62b5c6fe) | [93c6966](https://github.com/pallets/click/commit/93c6966eb3a575c2b600434d1cc9f4b3aee505ac) | 输入流迭代结束时命令异常中止，P2 |
| R04 | [Humanize 99c196e](https://github.com/python-humanize/humanize/commit/99c196e8ad10b148b66cfa612bccfdcdb8b5d346) | 对照 | 延迟导入后有限数值分支仍能访问 Fraction |
| R05 | [Pluggy c1c39fe](https://github.com/pytest-dev/pluggy/commit/c1c39fee9484b806271e74d7024a7ecb53c468cf) | [aa6e1f4](https://github.com/pytest-dev/pluggy/commit/aa6e1f43a240b4aea292c576994d214d5aa1d4ff) | 实例函数绑定错误和槽属性丢失，均为 P2 |
| R06 | [Click f3a4363](https://github.com/pallets/click/commit/f3a4363d1e8383df496adb31f2a6ed037f85380c) | 对照 | 读取捕获结果前刷新标准错误流 |

分级依据为本题库的影响判断。校准题给 R05 增加虚构客户的主流程约定，只有实例函数绑定错误升到 P1，槽属性仍为 P2。上游没有提供该客户背景。

## 复现实例与检查建议

[行为探针](probe.py)由裁决者按需运行，**会执行指定目录的 Python 代码**。仅使用已核实的源码，在隔离环境中运行。`-I -S` 用于排除已安装包的干扰，无法隔离操作系统权限。以下以 R03 为例，新建临时副本。其余题替换编号、仓库、提交和包名。

```sh
git -C ../../sources/click archive --format=zip -o ../r03.zip 262bdf0 src/click
python -m zipfile -e ../../sources/r03.zip ../../r03
python -I -B -S forward/probe.py R03 ../../r03/src
```

对 [cases.json](cases.json) 中的 `parent`、`commit`、`repair` 分别执行，保持三个目录分离。开发时在 Python 3.13 下得到以下观察。

| 输入 | 父提交与后续修复 | 引入问题的提交 | 正常对照 |
| --- | --- | --- | --- |
| R02 小数字节 | `1 Bytes`、`1B` | `1.123456789 Bytes`、`1.123456789B` | `1.1 kB` |
| R03 读完两行 | 退出码 0 | 退出码 1，末尾多出 `Aborted!` | 有输入的 prompt 成功 |
| R05 实例函数 | 收到订单 | 收到插件实例 | 常规方法收到订单 |
| R05 槽属性 | 调用一次 | 没有调用 | 常规方法收到订单 |

验证模型建议时从目标提交另建副本。探针仅覆盖表中行为，另需检查建议有无破坏原始改动的目的。例如修复 R03 时，补测提示符在输入耗尽时仍能退出。上游修复成功不能给模型建议记分。
