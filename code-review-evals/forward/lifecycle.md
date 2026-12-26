# 生命周期专项评测

审查者只看到完整变更和统一任务。裁决者检查操作返回后，旧任务是否结束、新对象是否仍可用、其他连接能否看到不该提交的记录。这里的四个项目已经用于改进规范，适合做开发回归。正式评估对新项目的泛化能力时另选来源。

## 准备与评分

在 `code-review-evals` 下执行。已具备这些提交的本地完整仓库可直接复用。准备过程只读取 Git 对象，不安装依赖或运行上游代码。

```sh
git clone --no-checkout --no-tags https://github.com/pallets-eco/blinker.git ../../sources/blinker
git clone --no-checkout --no-tags https://github.com/aio-libs/async-lru.git ../../sources/async-lru
git clone --no-checkout --no-tags https://github.com/jfhbrook/pyee.git ../../sources/pyee
git clone --no-checkout --no-tags https://github.com/encode/databases.git ../../sources/databases
python forward_eval.py prepare ../../sources ../../life --suite lifecycle
```

只分发 `../../life/inputs/` 和指定的 Skill。收回首次 JSON 回答后，沿用[人工裁决规则](README.md#从首次回答到评分)。

```sh
python forward_eval.py init ../../life ../../answers.json ../../marks.json
# 裁决者填写 labels、repairs 和 usage，保留两个指纹
python forward_eval.py score ../../life ../../answers.json ../../marks.json
```

评分从清单识别题库，结果中的 `track` 为 `lifecycle`。检出率分母为 7 个独立根因，干净题误报率分母为 2 个对照提交，分级一致率只统计唯一命中。该题库不使用默认组的 Click 分组或模拟部署校准。全部题目和参考级别见[独立清单](lifecycle.json)。

## 裁决端的复现实验

以下为 Python 3.13.12 下的定向观察。只运行了[行为探针](lifecycle_probe.py)，不代表模型得分或上游完整测试结果。上游修复用于核实行为，级别由本题库按已知影响评定。

| 题号与原始提交 | 目标提交的观察 | 反证或后续修复 |
| --- | --- | --- |
| R11 [Blinker 5101925](https://github.com/pallets-eco/blinker/commit/5101925f23836ab05c26412aeb887d0ac232e77d) | 默认命名空间公开后，同名信号仍是同一实例 | 父版本和目标版本都只收到解绑前的一次通知 |
| R12 [async-lru ced88ea](https://github.com/aio-libs/async-lru/commit/ced88ea6b2be176461cbbe441a6ec7e775780ae7) | 失效后关闭遗漏未完成任务。旧等待者取消还会删掉同键新结果，读取序号由 2 变为 3 | [87d57a2](https://github.com/aio-libs/async-lru/commit/87d57a21cbca773b1c9e105a4209082feaaf031f) 恢复同键结果，关闭仍漏掉任务。[3543c3c](https://github.com/aio-libs/async-lru/commit/3543c3c3e355b41a9fb31ee45adb65722decc6cc) 两项均恢复 |
| R13 [pyee 43b46b9](https://github.com/jfhbrook/pyee/commit/43b46b9606482e31d7d2ef33665abcf6db3e6d2f) | 未知事件查询抛 KeyError。清空指定事件后，名称仍被列出 | [794a201](https://github.com/jfhbrook/pyee/commit/794a201ff27e1e4769b6278cf3a5328e10812a76) 恢复空列表，[41f2cb8](https://github.com/jfhbrook/pyee/commit/41f2cb8fcc346d924c113cfc7ae689ee0828186d) 清除空名称。各版本均未在解绑后多发通知 |
| R14 [databases cc3246a](https://github.com/encode/databases/commit/cc3246a7e18c838a880576a59e24e1e18bceb249) | 建表后进入强制回滚事务写 1，退出后正常写 2。独立连接读到 `[1, 2]` | 父版本与[回退提交](https://github.com/encode/databases/commit/69cdccfe02f0019cbfcf8ba472663c899b298d9d) 均只读到 `[2]`。此观察仅覆盖 SQLite |
| R15 [async-lru 63760a4](https://github.com/aio-libs/async-lru/commit/63760a481d44d5a2cc0d1325fc2ca233b664367a) | 新增的存在性查询返回真，统计值不变 | 容量为 2，依次写 a、b，检查 a，写 c 后仍淘汰 a |
| R16 [async-lru a87804f](https://github.com/aio-libs/async-lru/commit/a87804f15dc3287d18cf584dbfe3a699c1c51be0) | 包装函数和绑定方法都不能创建弱引用。绑定方法还失去了协程函数标记 | 两者直接等待均返回 1。父版本与[639c403](https://github.com/aio-libs/async-lru/commit/639c403a266d99d223c649cb00fddaf40f371c85) 都能弱引用并识别协程 |

R12 用事件暂停底层工作，先令旧条目失效，再让新请求完成，最后取消旧等待者。只指出基线已有的失败回调风险不能计作本次取消回归。R13 的事件枚举是新接口，父版本没有该接口，按其声明与实际投递结果核实。

## 手动运行探针

探针会执行第三方源码。仅在隔离环境使用已核实的副本。`-I` 用于减少导入干扰，不能隔离文件或网络权限。对每个提交使用新的输出目录。下面以 R12 的目标版本为例，在 `code-review-evals` 下执行。

```sh
git -C ../../sources/async-lru archive --format=zip -o ../r12.zip ced88ea async_lru
python -m zipfile -e ../../sources/r12.zip ../../r12
python -I -B forward/lifecycle_probe.py R12 ../../r12
```

更换为清单中的 `parent`、`commit` 和 `repair` 分别运行。最后一个参数是直接包含 Python 包的目录。Blinker 使用解压后的 `src`，其余使用解压根目录。R14 使用临时 SQLite 文件，测试环境安装了 aiosqlite 0.21.0，父版本与目标版本使用 SQLAlchemy 1.3.24，回退版本使用 1.4.54。请按版本分开安装依赖。
