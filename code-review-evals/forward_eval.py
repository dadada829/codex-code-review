"""完整仓库原始变更评测。准备、登记人工裁决、复算结果。"""
import argparse
import json
import math
from pathlib import Path
import subprocess

from forward_fixtures import SUITES, prepare, verify
from score import calculate, fingerprint, load, nonempty, ratio, require, review_template


def draft(manifest, reviews):
    marks = review_template(manifest["cases"], reviews)
    marks["snapshot"] = fingerprint(manifest)
    marks["repairs"] = {k: [None] * len(v) for k, v in marks["labels"].items()}
    marks["usage"] = dict(elapsed_seconds=None, input_tokens=None, output_tokens=None, source=None)
    return marks


def check_usage(usage):
    fields = {"elapsed_seconds", "input_tokens", "output_tokens"}
    require(isinstance(usage, dict) and usage.keys() == fields | {"source"}, "成本字段不完整")
    for key in fields:
        value = usage[key]
        if value is not None:
            valid = type(value) is int or (key == "elapsed_seconds"
                                          and type(value) is float and math.isfinite(value))
            require(valid and value >= 0, key + " 必须是非负数，token 只能用整数")
            require(nonempty(usage["source"]), "请注明实测来源")
    require(usage["source"] is None or nonempty(usage["source"]), "成本来源无效")


def repair_scores(result, marks):
    repairs = marks["repairs"]
    require(isinstance(repairs, dict) and repairs.keys() == result["cases"].keys(), "修复题号不符")
    counts = {"passed": 0, "failed": 0, "unverified": 0}
    for key, items in repairs.items():
        require(isinstance(items, list) and len(items) == len(marks["labels"][key]),
                key + " 修复记录数量不符")
        wrong = result["cases"][key].get("false_positive_numbers", [])
        for position, item in enumerate(items, 1):
            if position in wrong:
                require(item is None, "误报或重复发现不得计入修复")
            elif item is None:
                counts["unverified"] += 1
            else:
                require(isinstance(item, dict) and item.keys() == {"status", "evidence"}
                        and item["status"] in ("passed", "failed") and nonempty(item["evidence"]),
                        key + " 缺少修复结果或实测依据")
                counts[item["status"]] += 1
    tested = counts["passed"] + counts["failed"]
    valid = result["metrics"] is not None
    return dict(counts, coverage=ratio(tested, result["counts"]["tp"]) if valid else None,
                pass_rate=ratio(counts["passed"], tested) if valid else None)


def evaluate(manifest, reviews, marks):
    require(isinstance(marks, dict) and marks.get("snapshot") == fingerprint(manifest),
            "裁决与审查快照不匹配")
    check_usage(marks["usage"])
    cases = manifest["cases"]
    result = calculate(cases, reviews, marks)
    result["repairs"] = repair_scores(result, marks)
    result["usage"] = marks["usage"]
    result["snapshot"] = marks["snapshot"]
    result["track"] = "calibration" if manifest["calibration"] else manifest.get("suite", "main")
    if result["track"] == "main":
        groups = {}
        for group, known in (("new_projects", False), ("previously_seen", True)):
            subset = {k: c for k, c in cases.items() if (c["project"] == "click") == known}
            if subset:
                answers = {k: reviews[k] for k in subset}
                decisions = {"source": fingerprint([subset, answers]),
                             "labels": {k: marks["labels"][k] for k in subset}}
                groups[group] = calculate(subset, answers, decisions)
        result["groups"] = groups
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    build = commands.add_parser("prepare", help="从本地历史仓库生成新目录")
    build.add_argument("sources", type=Path)
    build.add_argument("out", type=Path)
    build.add_argument("--suite", choices=SUITES, default="main", help="选择独立题库，默认 main")
    build.add_argument("--calibration", action="store_true", help="仅生成带模拟部署条件的分级题")
    for name in ("init", "score"):
        cmd = commands.add_parser(name)
        cmd.add_argument("out", type=Path)
        cmd.add_argument("reviews", type=Path)
        cmd.add_argument("marks", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            manifest = prepare(args.sources, args.out, args.calibration, suite=args.suite)
            print(f"已生成 {len(manifest['cases'])} 题。仅分发 {args.out / 'inputs'}")
            return
        manifest = verify(args.out)
        reviews = load(args.reviews)
        if args.action == "init":
            marks = draft(manifest, reviews)
            with args.marks.open("x", encoding="utf-8") as stream:
                print(json.dumps(marks, ensure_ascii=False, indent=2), file=stream)
        else:
            print(json.dumps(evaluate(manifest, reviews, load(args.marks)), indent=2))
    except (OSError, ValueError, TypeError, KeyError, subprocess.CalledProcessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
