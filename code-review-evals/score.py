"""人工匹配根因，程序校验对齐关系并统计结果。只使用 Python 标准库。"""
import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath

HERE = Path(__file__).resolve().parent
PENDING = "待裁定"
LEVELS = ("P0", "P1", "P2", "P3")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        require(key not in obj, f"重复 JSON 键 {key}")
        obj[key] = value
    return obj


def load(path):
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique_keys)


def fingerprint(obj):
    data = json.dumps(obj, sort_keys=True, ensure_ascii=True).encode("ascii")
    return hashlib.sha256(data).hexdigest()


def nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def staged_sources(case):
    """与 prepare.py 共用待审仓库的文件名及其暂存版本。"""
    sources = {"app.py": case / "staged.py", "README.md": case / "contract.md"}
    client = case / "client.py"
    if client.is_file():
        sources["client.py"] = client
    return sources


def validate_rubric(gold):
    require(isinstance(gold, dict) and gold, "标注必须是非空对象")
    cases = {path.name: path for path in (HERE / "cases").iterdir() if path.is_dir()}
    mismatch = sorted(cases.keys() ^ gold.keys())
    require(not mismatch, "样本目录与标注编号不一致：" + "、".join(mismatch))
    required = load(HERE / "required_files.json")
    require(isinstance(required, dict) and required.keys() <= cases.keys(),
            "required_files.json 应按现有题号列出额外的必需文件")
    for key, case in gold.items():
        require(nonempty(key), "标注缺少用例编号")
        require(key in cases, key + " 缺少样本目录")
        sources = staged_sources(cases[key])
        # 无缺陷样本也需要完整的基线、待审版本和业务约定。
        for source in (cases[key] / "before.py", *sources.values()):
            require(source.is_file(), f"{key} 缺少样本文件 {source.name}")
        extras = required.get(key, [])
        allowed = ("client.py", "worktree.py")
        require(isinstance(extras, list) and all(name in allowed for name in extras),
                f"{key} 的必需文件列表只能包含 client.py 或 worktree.py")
        for name in allowed:
            optional = cases[key] / name
            if name in extras:
                require(optional.is_file(), f"{key} 缺少样本文件 {name}")
            require(not optional.exists() or optional.is_file(), f"{key} 的 {name} 必须是文件")
        lengths = {}
        require(isinstance(case, dict) and isinstance(case.get("bugs"), list), key + " 缺少 bugs 数组")
        seen = set()
        for number, bug in enumerate(case["bugs"], 1):
            where = f"{key} 第 {number} 条标注"
            require(isinstance(bug, dict), where + " 必须是对象")
            identifier = bug.get("id")
            require(nonempty(identifier) and identifier != PENDING and identifier not in seen,
                    where + " ID 无效或重复")
            seen.add(identifier)
            require(nonempty(bug.get("file")) and nonempty(bug.get("reason")), where + " 缺少文件或依据")
            lines = bug.get("lines")
            require(isinstance(lines, list) and lines and all(type(n) is int and n > 0 for n in lines),
                    where + " lines 应为非空正整数数组")
            require(bug.get("level") in LEVELS, where + " 级别无效")
            name = bug["file"]
            require(name in sources and sources[name].is_file(), f"{where} 的暂存文件不存在：{name}")
            if name not in lengths:
                with sources[name].open(encoding="utf-8") as source:
                    lengths[name] = sum(1 for _ in source)
            require(max(lines) <= lengths[name], f"{where} 的行号超出 {name} 的 {lengths[name]} 行")


def template(gold, reviews):
    validate_rubric(gold)
    return review_template(gold, reviews)


def relative_file(name):
    """只检查路径格式。定位到错误文件仍须进入定位准确率统计。"""
    if not nonempty(name) or "\0" in name or name.endswith(("/", "\\")):
        return False
    path = PureWindowsPath(name)
    return (bool(path.parts) and not path.anchor and ".." not in path.parts
            and name.replace("\\", "/").split("/")[-1] != "."
            and not any(PureWindowsPath(part).drive for part in path.parts))


def review_template(gold, reviews):
    require(isinstance(reviews, dict) and reviews.keys() == gold.keys(), "审查结果编号与标注不一致")
    labels = {}
    for key, review in reviews.items():
        require(isinstance(review, dict) and review.get("status") in ("ok", "failed"), key + " 状态无效")
        require(review.keys() == {"status", "findings", "note"}, key + " 只允许 status、findings、note 三个字段")
        require(nonempty(review.get("note")), key + " 缺少检查说明")
        findings = review.get("findings")
        require(isinstance(findings, list), key + " 缺少 findings 数组")
        require(review["status"] == "ok" or not findings, key + " 失败时请保留说明，清空 findings")
        for number, item in enumerate(findings, 1):
            where = f"{key} 第 {number} 条发现"
            require(isinstance(item, dict) and item.keys() == {"file", "line", "level", "reason"},
                    where + " 必须且只能包含 file、line、level、reason")
            require(relative_file(item["file"]), where + " file 应为仓库相对文件名，不能含 .. 路径段")
            require(nonempty(item["reason"]), where + " 缺少依据")
            require(type(item.get("line")) is int and item["line"] > 0, key + " 行号无效")
            require(item.get("level") in LEVELS, key + " 级别无效")
        labels[key] = [PENDING] * len(findings)
    return {"source": fingerprint([gold, reviews]), "labels": labels}


def ratio(n, d):
    return round(n / d, 4) if d else None


def score(gold, reviews, decisions):
    validate_rubric(gold)
    return calculate(gold, reviews, decisions)


def verified_json(path, expected):
    # 清单按 Git 中的 LF 字节生成，兼容 Windows 检出时的换行转换。
    data = path.read_bytes().replace(b"\r\n", b"\n")
    require(hashlib.sha256(data).hexdigest() == expected, f"历史快照 {path.name} 与清单不符")
    return json.loads(data, object_pairs_hook=unique_keys)


def replay(group):
    """回放固定的 V4.0 回答和裁决。历史标注由原始清单校验，与当前题库无关。"""
    require(group in ("baseline", "skill"), "未知的历史评测组")
    folder = HERE / "results"
    manifest = load(folder / "manifest.json")
    gold = verified_json(folder / "rubric.v4.0.json", manifest["code-review-evals/rubric.json"])
    checks = load(folder / "replay.v4.0.sha256.json")
    reviews, decisions, recorded = (
        verified_json(folder / name, checks[name])
        for name in (group + ".json", group + ".marks.json", group + ".score.json")
    )
    result = calculate(gold, reviews, decisions)
    require(result == recorded, f"{group} 复算结果与 V4.0 保存的得分不符")
    return result


def calculate(gold, reviews, decisions):
    expected = review_template(gold, reviews)
    require(isinstance(decisions, dict) and decisions.get("source") == expected["source"],
            "原回答或标准答案发生变化，请重新生成裁决表")
    labels = decisions.get("labels")
    require(isinstance(labels, dict) and labels.keys() == gold.keys(), "裁决编号不全或存在多余编号")
    tp = fp = total = clean = noisy = exact = located = levels = 0
    failed, details = [], {}
    for key, case in gold.items():
        bugs = {b["id"]: b for b in case["bugs"]}
        total += len(bugs)
        clean += int(not bugs)
        review = reviews[key]
        marks = labels[key]
        require(isinstance(marks, list) and len(marks) == len(review["findings"]), key + " 裁决数量不符")
        if review["status"] == "failed":
            failed.append(key)
            details[key] = {"failed": True, "unassessed": list(bugs)}
            continue
        seen, wrong = set(), []
        for number, (item, mark) in enumerate(zip(review["findings"], marks), 1):
            require(mark is None or (isinstance(mark, str) and mark in bugs),
                    f"{key} 第 {number} 条需填写有效根因 ID 或 null")
            if mark is None or mark in seen:
                wrong.append(number)
                continue
            seen.add(mark)
            bug = bugs[mark]
            located += int(item["file"] == bug["file"] and item["line"] in bug["lines"])
            levels += int(item["level"] == bug["level"])
        missing = sorted(bugs.keys() - seen)
        tp += len(seen)
        fp += len(wrong)
        exact += int(not missing and not wrong)
        noisy += int(not bugs and bool(wrong))
        details[key] = {"hits": sorted(seen), "missed": missing, "false_positive_numbers": wrong}

    summary = {"cases": len(gold), "failed": failed, "expected_bugs": total,
               "clean_cases": clean, "exact_cases": exact, "tp": tp, "fp": fp,
               "located": located, "same_level": levels, "noisy_clean_cases": noisy}
    metrics = None
    if not failed:
        fn = total - tp
        summary["fn"] = fn
        metrics = {"precision": ratio(tp, tp + fp), "recall": ratio(tp, total),
                   "f1": ratio(2 * tp, 2 * tp + fp + fn),
                   "clean_false_positive_rate": ratio(noisy, clean),
                   "location_accuracy": ratio(located, tp), "level_agreement": ratio(levels, tp)}
    return {"counts": summary, "metrics": metrics, "cases": details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reviews", nargs="?", type=Path, help="审查原始 JSON")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--init", type=Path, help="新建一份待人工填写的裁决表")
    action.add_argument("--marks", type=Path, help="读取人工填写的裁决表并计算指标")
    action.add_argument("--replay", choices=("baseline", "skill"), help="用冻结的 V4.0 标注复算历史回答")
    args = parser.parse_args()
    try:
        if args.replay:
            if args.reviews:
                parser.error("--replay 只读取已保存的历史回答，不接受外部回答文件")
            print(json.dumps(replay(args.replay), indent=2))
            return
        if not args.reviews:
            parser.error("请提供审查原始 JSON")
        gold = load(HERE / "rubric.json")
        reviews = load(args.reviews)
        if args.init:
            draft = template(gold, reviews)
            with args.init.open("x", encoding="utf-8") as out:
                print(json.dumps(draft, ensure_ascii=False, indent=2), file=out)
        else:
            print(json.dumps(score(gold, reviews, load(args.marks)), indent=2))
    except (ValueError, OSError, KeyError, TypeError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
