"""准备两组相同输入，独立计算自编题和历史题的审查指标。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import tempfile

from prepare import HERE, build_repositories, git
from score import calculate, load, ratio, require, review_template

DATA = HERE / "paired"
ARMS = {"a": "e3fa5e2f99c35c3e1bae44bf883c391d1c0fb7ff",
        "b": "afd95bf819c32eb7bf2eed8847ce21d52d30050a"}


def historical(repo, source, spec):
    repo.mkdir()
    git(repo, "init", "-q")
    (repo / "README.md").write_bytes((spec["contract"] + "\n").encode())
    # 以修复后版本为基线，只回退指定生产文件。原项目的提交信息与测试不进入样本。
    for revision in (spec["fixed"], spec["parent"]):
        blobs = spec["blobs"][revision]
        require(blobs.keys() == spec["blobs"][spec["fixed"]].keys(), "历史版本文件集不同")
        for name, expected in blobs.items():
            path = repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if (source / ".git").exists():
                data = git(source, "--no-replace-objects", "--no-lazy-fetch", "show", revision + ":" + name)
            else:
                data = (source / revision / name).read_bytes()
            path.write_bytes(data)
            require(git(repo, "hash-object", "--no-filters", name).decode().strip() == expected,
                    f"{revision} 的 {name} 与历史对象不符")
        git(repo, "add", "--force", "--", "README.md", *blobs)
        for name, expected in blobs.items():
            require(git(repo, "rev-parse", ":" + name).decode().strip() == expected, f"{name} 暂存失败")
        if revision == spec["fixed"]:
            git(repo, "commit", "-qm", "Initial version")


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def manifest(folder):
    inputs = folder / "inputs"
    files = [DATA / name for name in ("rubric.json", "sources.json", "grading.md")]
    files += [HERE / name for name in ("score.py", "prepare.py", "compare.py")]
    frozen = {str(p.relative_to(HERE).as_posix()): digest(p) for p in files}
    frozen["prompt.md"] = digest(inputs / "prompt.md")
    for arm in ARMS:
        for path in sorted((folder / arm).rglob("*")):
            if path.is_file():
                frozen[path.relative_to(folder).as_posix()] = digest(path)
    trees = {}
    for key in load(DATA / "rubric.json"):
        repo = inputs / key
        trees[key] = [git(repo, "rev-parse", "HEAD^{tree}").decode().strip(),
                      git(repo, "write-tree").decode().strip()]
    return {"versions": ARMS, "head_and_index": trees, "sha256_lf": frozen}


def prepare(sources, out):
    gold = load(DATA / "rubric.json")
    external = load(DATA / "sources.json")
    cases = DATA / "cases"
    custom = sorted(p.name for p in cases.iterdir() if p.is_dir())
    require(set(custom).isdisjoint(external) and set(custom).union(external) == gold.keys(), "题号不一致")
    require(not out.exists(), "请指定尚不存在的输出目录")
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        folder = Path(tmp) / "run"
        inputs = folder / "inputs"
        inputs.mkdir(parents=True)
        for key in custom:
            require((cases / key / "client.py").is_file(), key + " 缺少调用方")
        build_repositories(inputs, custom, cases)
        for key, spec in external.items():
            historical(inputs / key, sources / key, spec)
        for key, case in gold.items():
            for bug in case["bugs"]:
                lines = git(inputs / key, "show", ":" + bug["file"]).splitlines()
                require(all(1 <= n <= len(lines) for n in bug["lines"]), key + " 行号越界")
        for arm, commit in ARMS.items():
            for name in git(HERE.parent, "ls-files", "code-review").decode().splitlines():
                dest = folder / arm / name
                dest.parent.mkdir(parents=True, exist_ok=True)
                data = (git(HERE.parent, "show", commit + ":" + name) if name == "code-review/SKILL.md"
                        else (HERE.parent / name).read_bytes())
                dest.write_bytes(data)
            require((folder / arm / "code-review/SKILL.md").is_file(), "缺少历史提示词")
        save(folder / "manifest.json", manifest(folder))
        folder.rename(out)


def draft(gold, reviews):
    marks = review_template(gold, reviews)
    marks["evidence"] = {key: [[None] * 4 for _ in items] for key, items in marks["labels"].items()}
    return marks


def evaluate(gold, reviews, marks):
    result = calculate(gold, reviews, marks)
    evidence = marks.get("evidence")
    require(isinstance(evidence, dict) and evidence.keys() == gold.keys(), "证据编号不一致")
    complete = 0
    for key, rows in evidence.items():
        require(isinstance(rows, list) and len(rows) == len(marks["labels"][key]), key + " 证据数量不符")
        seen = set()
        for row, label in zip(rows, marks["labels"][key]):
            require(isinstance(row, list) and len(row) == 4 and
                    all(type(n) is int and n in (0, 1) for n in row), key + " 证据需四项 0 或 1")
            if label and label not in seen:
                complete += int(all(row))
                seen.add(label)
    result["counts"]["complete"] = complete
    if result["metrics"] is not None:
        result["metrics"]["evidence_completeness"] = ratio(complete, result["counts"]["tp"])
    return result


def compare(reviews, marks):
    gold = load(DATA / "rubric.json")
    results = {"all": evaluate(gold, reviews, marks)}
    historical_keys = load(DATA / "sources.json").keys()
    for group, keys in (("custom", gold.keys() - historical_keys), ("historical", historical_keys)):
        subset, raw, labels, evidence = [{k: obj[k] for k in sorted(keys)}
                                         for obj in (gold, reviews, marks["labels"], marks["evidence"])]
        decisions = review_template(subset, raw)
        decisions.update(labels=labels, evidence=evidence)
        results[group] = evaluate(subset, raw, decisions)
    return results


def save(path, obj):
    with path.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(obj, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    build = actions.add_parser("prepare")
    build.add_argument("sources", type=Path)
    build.add_argument("out", type=Path)
    for name in ("init", "score"):
        command = actions.add_parser(name)
        command.add_argument("reviews", type=Path)
        command.add_argument("marks", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            prepare(args.sources, args.out)
        elif args.action == "init":
            save(args.marks, draft(load(DATA / "rubric.json"), load(args.reviews)))
        else:
            print(json.dumps(compare(load(args.reviews), load(args.marks)), ensure_ascii=False, indent=2))
    except (ValueError, OSError, subprocess.CalledProcessError) as error:
        parser.error(str(error))
