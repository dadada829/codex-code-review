# Codex Code Review

一个用中文编写的 Codex 代码审查 Skill，附带可复跑的对照评测。它从指定的 Git 变更出发，追踪受影响的调用方，区分新增缺陷、既有问题和待验证的疑点。

[查看 Skill](code-review/SKILL.md) · [阅读评测教程](code-review-evals/README.md) · [查看 V4.0 对照结果](code-review-evals/results/report.md)

## 快速开始

先克隆仓库。使用本地变更收集脚本需要 Git 和 Python 3，评测工具建议使用 Python 3.9 或更高版本。Python 脚本只依赖标准库。

```sh
git clone https://github.com/dadada829/codex-code-review.git
cd codex-code-review
```

只需将 [code-review](code-review/) 整个目录复制到个人技能目录或目标项目的 `.agents/skills/` 下。安装后应能找到 `.agents/skills/code-review/SKILL.md`。评测材料留在仓库中即可。

在 Windows PowerShell 中，可以从仓库根目录执行以下命令。若已有同名 Skill，命令会停止，以免覆盖本地修改。

```powershell
$skills = Join-Path $HOME '.agents/skills'
$target = Join-Path $skills 'code-review'
if (Test-Path -LiteralPath $target) { throw "已存在 $target，请先核对版本。" }
New-Item -ItemType Directory -Path $skills -Force | Out-Null
Copy-Item -LiteralPath './code-review' -Destination $target -Recurse
```

在要审查的项目中打开 Codex，任选一条请求试用。

```text
$code-review 只审查暂存区，指出会影响用户的回归。
$code-review 审查当前分支相对 main 的改动，重点看返回值变化对调用方的影响。
$code-review 审查最近一次提交，给出触发条件、文件行号和最小修复建议。
```

仅要求审查时，Skill 默认保持只读。文件收集脚本只返回变更清单，Codex 随后读取对应版本的实际差异并核对业务约定。

## 为什么要区分暂存区和工作区

假设你暂存了一处错误，随后在编辑器里把它修好了，但还没有再次暂存。此时工作区的最终内容可能和 HEAD 完全相同，下一次提交却仍会带上错误。脚本把暂存和未暂存的改动分别列出，便于审查即将提交的版本。

从本仓库根目录运行下面的命令可以单独查看收集结果。将路径替换为待审仓库的实际位置。

```sh
python code-review/scripts/collect_changes.py --repo "/path/to/repo" --scope staged
```

| 审查范围 | 参数 |
| --- | --- |
| 暂存、未暂存及未跟踪文件 | `--scope all` |
| 仅暂存区 | `--scope staged` |
| 仅未暂存的已跟踪改动 | `--scope unstaged` |
| 指定提交 | `--scope commit --head HEAD` |
| 当前分支相对目标分支 | `--scope branch --base main --head HEAD` |

## 阅读源码

| 文件 | 可以从这里了解 |
| --- | --- |
| [SKILL.md](code-review/SKILL.md) | 什么时候运行脚本、怎么选择专项、怎样核对证据 |
| [references/](code-review/references/) | 正确性、隐私、性能、可维护性、架构、测试与缺陷分级 |
| [collect_changes.py](code-review/scripts/collect_changes.py) | 用 Git 获取变更，向 Codex 返回 JSON |
| [报告模板](code-review/assets/report-template.md) | 如何组织已确认缺陷、待验证项和覆盖范围 |
| [评测用例](code-review-evals/cases/) | 如何构造真实 Git 差异，检查漏报与误报 |

## 复跑评测

以下命令从仓库根目录进入评测目录，运行 16 项测试并复算两组已保存的回答。复算无需调用模型。

```sh
cd code-review-evals
python -B -m unittest -v
python score.py results/baseline.json --marks results/baseline.marks.json
python score.py results/skill.json --marks results/skill.marks.json
```

V4.0 的一次对照中，两组都检出了 8 个合成 Python 用例中的全部 5 个预设缺陷，均无误报。这批样本尚未显示 Skill 提高了检出率。要发起新一轮模型审查或添加自己的用例，请参阅[评测教程](code-review-evals/README.md)。

## 许可证

本项目采用 [MIT 许可证](LICENSE)。
