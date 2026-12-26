"""从本地历史对象生成只含两棵完整树的审查仓库。"""
import json
from pathlib import Path
import re
import tempfile

from prepare import git
from score import LEVELS, PENDING, fingerprint, load, nonempty, relative_file, require

HERE = Path(__file__).resolve().parent / "forward"
PROJECTS = {"click", "humanize", "pluggy", "async-lru", "blinker", "databases", "pyee"}
SUITES = {"main": "cases.json", "lifecycle": "lifecycle.json"}


def validate(cases):
    require(isinstance(cases, dict) and cases, "缺少题目")
    targets = set()
    for key, case in cases.items():
        require(re.fullmatch(r"R[0-9]{2}", key) and isinstance(case, dict), "题号或题目无效")
        require(case["project"] in PROJECTS, key + " 项目未知")
        bugs = case["bugs"]
        require(isinstance(bugs, list), key + " 缺少根因列表")
        refs = ["commit", "parent", "tree", "base_tree"]
        if bugs:
            refs.append("repair")
            require(case["repair"] != case["commit"], key + " 修复不能等于目标提交")
        else:
            require(nonempty(case["control"]), key + " 对照缺少依据")
        for field in refs:
            require(re.fullmatch("[0-9a-f]{40}", case[field]), key + " 对象编号无效")
        require(case["commit"] not in targets and case["tree"] != case["base_tree"],
                key + " 重复或空变更")
        targets.add(case["commit"])
        ids = set()
        for bug in bugs:
            name = bug["id"]
            require(nonempty(name) and name != PENDING and name not in ids, key + " 根因 ID 无效")
            ids.add(name)
            require(bug["level"] in LEVELS and nonempty(bug["reason"])
                    and relative_file(bug["file"]) and "\\" not in bug["file"]
                    and isinstance(bug["lines"], list) and bug["lines"]
                    and all(type(i) is int and i > 0 for i in bug["lines"]), key + " 根因标注无效")
        if "calibration" in case:
            variant = case["calibration"]
            levels = variant["levels"]
            require(ids and nonempty(variant["context"]) and isinstance(levels, dict)
                    and levels.keys() == ids and all(v in LEVELS for v in levels.values()),
                    key + " 校准标注无效")


def specification(calibrate, *, suite="main"):
    require(isinstance(suite, str) and suite in SUITES, "未知题库")
    require(type(calibrate) is bool and (not calibrate or suite == "main"),
            "分级校准仅适用于主评测")
    cases = load(HERE / SUITES[suite])
    validate(cases)
    task = (HERE / "task.md").read_text("utf-8")
    if calibrate:
        cases = {k: c for k, c in cases.items() if "calibration" in c}
        require(cases, "缺少校准题")
        for key, case in cases.items():
            variant = case["calibration"]
            task += "\n" + key + " " + variant["context"] + "\n"
            for bug in case["bugs"]:
                bug["level"] = variant["levels"][bug["id"]]
    spec = {"calibration": calibrate, "cases": cases, "task": task}
    # 旧清单没有 suite 字段，保持其指纹与已保存的裁决兼容。
    if suite != "main":
        spec["suite"] = suite
    return spec


def read_git(repo, *args, data=None):
    return git(repo, "--no-lazy-fetch", "--no-replace-objects", *args, data=data)


def check_source(src, case):
    rev = case["commit"]
    actual = read_git(src, "rev-parse", "--verify", rev + "^1").decode().strip()
    require(actual == case["parent"], "第一父提交不符")
    trees = read_git(src, "rev-parse", rev + "^{tree}", rev + "^1^{tree}").decode().split()
    require(trees == [case["tree"], case["base_tree"]], "原始树不符")
    if case["bugs"]:
        read_git(src, "merge-base", "--is-ancestor", rev, case["repair"])


def make_commit(repo, tree, parent=None):
    # 固定身份和时间，避免两组得到不同的提交号。
    who = "Reviewer <review@example.invalid> 1000000000 +0000"
    body = f"tree {tree}\n"
    if parent:
        body += f"parent {parent}\n"
    body += f"author {who}\ncommitter {who}\n\nsnapshot\n"
    return git(repo, "hash-object", "-t", "commit", "-w", "--stdin",
               data=body.encode("ascii")).decode().strip()


def build(src, repo, case):
    check_source(src, case)
    repo.mkdir()
    git(repo, "init", "-q", "--bare", "--template=", "-b", "main")
    # pack 的输入只有树。不会复制原提交、分支、远端、替代对象库或后续修复。
    trees = (case["base_tree"] + "\n" + case["tree"] + "\n").encode("ascii")
    pack = read_git(src, "pack-objects", "--stdout", "--revs", data=trees)
    git(repo, "index-pack", "--stdin", data=pack)
    parent = make_commit(repo, case["base_tree"])
    head = make_commit(repo, case["tree"], parent)
    git(repo, "update-ref", "refs/heads/main", head)
    git(repo, "fsck", "--strict", "--no-reflogs")
    for bug in case["bugs"]:
        blob = git(repo, "cat-file", "blob", "HEAD:" + bug["file"])
        require(max(bug["lines"]) <= len(blob.splitlines()), "标注行号超出文件")
    return head


def prepare(sources, out, calibrate=False, *, suite="main"):
    spec = specification(calibrate, suite=suite)
    if out.exists():
        raise FileExistsError(f"输出目录已存在 {out}")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        ready = Path(temp) / "ready"
        inputs = ready / "inputs"
        inputs.mkdir(parents=True)
        (inputs / "task.md").write_bytes(spec["task"].encode("utf-8"))
        heads = {key: build(sources / case["project"], inputs / key, case)
                 for key, case in spec["cases"].items()}
        manifest = dict(spec, heads=heads, source=fingerprint(spec))
        (ready / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", "utf-8")
        ready.rename(out)
    return manifest


def verify(out):
    manifest = load(out / "manifest.json")
    spec = specification(manifest["calibration"], suite=manifest.get("suite", "main"))
    require(manifest["source"] == fingerprint(spec)
            and all(manifest[k] == value for k, value in spec.items()), "题库或任务与快照不符")
    inputs = out / "inputs"
    require((inputs / "task.md").read_text("utf-8") == spec["task"]
            and {p.name for p in inputs.iterdir()} == set(spec["cases"]) | {"task.md"},
            "审查材料已改变")
    for key, case in spec["cases"].items():
        repo = inputs / key
        refs = read_git(repo, "rev-parse", "HEAD", "HEAD^{tree}", "HEAD^1^{tree}").decode().split()
        require(refs == [manifest["heads"][key], case["tree"], case["base_tree"]]
                and read_git(repo, "rev-list", "--count", "--all").strip() == b"2"
                and not read_git(repo, "remote"), key + " 仓库已改变")
    return manifest
