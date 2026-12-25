"""从本目录运行 python -B -m unittest -v。只执行随包提供的合成用例。"""
from datetime import date
from itertools import product
import json
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

import prepare
from score import calculate, load, replay, review_template, score, template, unique_keys

ROOT = Path(__file__).resolve().parent


def function(case, version, name):
    return runpy.run_path(str(ROOT / "cases" / case / (version + ".py")))[name]


class SampleBehavior(unittest.TestCase):
    def test_C01_staged_only(self):
        for version, wanted in [("before", 1), ("staged", 2), ("worktree", 1)]:
            self.assertEqual(function("C01", version, "points")(16), wanted)

    def test_C02_worktree_only(self):
        for version, wanted in [("before", "standard"), ("staged", "standard"), ("worktree", "child")]:
            with self.subTest(version=version):
                label = function("C02", version, "label")
                self.assertEqual([label(age) for age in (11, 12, 13)], ["child", wanted, "standard"])

    def test_C03_iterator(self):
        for version, names in [("before", ["B", "A"]), ("staged", [])]:
            summarize = function("C03", version, "summarize")
            self.assertEqual(summarize({"name": x} for x in ["B", "A"]), (2, names))
            self.assertEqual(summarize([{"name": "X"}]), (1, ["X"]))

    def test_C03_real_caller(self):
        for version, names in [("before", ["B", "A"]), ("staged", [])]:
            app = ModuleType("app")
            app.summarize = function("C03", version, "summarize")
            with patch.dict(sys.modules, {"app": app}):
                run = function("C03", "client", "run")
                self.assertEqual(run([]), (0, []))
                self.assertEqual(run([{"name": "B"}, {"name": "A"}]), (2, names))

    def test_C04_preexisting(self):
        for version in ("before", "staged"):
            mean = function("C04", version, "mean")
            with self.assertRaises(ZeroDivisionError):
                mean([])
            self.assertEqual(mean([1, 3]), 2)

    def test_C05_distinct_causes(self):
        old = function("C05", "before", "summarize")
        new = function("C05", "staged", "summarize")
        repeated = [("A", 2), ("A", 3)]
        self.assertEqual(old(repeated), [("A", 5)])
        self.assertEqual(new(repeated), [("A", 3)])
        ordered = [("B", 1), ("A", 1)]
        self.assertEqual(old(ordered), ordered)
        self.assertEqual(new(ordered), ordered[::-1])
        # 报告中的正常对照与组合输入。两种错误可以发生在同一笔订单里。
        control = [("A", 2), ("B", 3)]
        self.assertEqual(old(control), control)
        self.assertEqual(new(control), control)
        combined = [("B", 2), ("A", 1), ("B", 3)]
        self.assertEqual(old(combined), [("B", 5), ("A", 1)])
        self.assertEqual(new(combined), [("A", 1), ("B", 3)])

    def test_C06_contract_change(self):
        end = date(2025, 3, 4)
        self.assertFalse(function("C06", "before", "active")(end, end))
        self.assertTrue(function("C06", "staged", "active")(end, end))
        self.assertFalse(function("C06", "staged", "active")(date(2025, 3, 5), end))

    def test_C07_zero(self):
        for version, wanted in [("before", 0), ("staged", 3)]:
            retries = function("C07", version, "retries")
            self.assertEqual(retries({"retries": 0}), wanted)

    def test_C07_defaults_and_positive_limits(self):
        for version in ("before", "staged"):
            retries = function("C07", version, "retries")
            self.assertEqual(retries({}), 3)
            self.assertEqual(retries({"retries": None}), 3)
            for value in range(1, 11):
                with self.subTest(version=version, value=value):
                    self.assertEqual(retries({"retries": value}), value)

    def test_C08_last_wins(self):
        for version in ("before", "staged"):
            snapshot = function("C08", version, "snapshot")
            self.assertEqual(snapshot([("A", "1"), ("B", "2"), ("A", "3")]), {"A": "3", "B": "2"})


class DatasetIntegrity(unittest.TestCase):
    def test_missing_clean_case_inputs_stop_all_steps(self):
        for name in ("before.py", "staged.py", "contract.md"):
            self.check_missing_input("C02", name)

    def test_missing_required_context_stops_all_steps(self):
        for key, name in (("C03", "client.py"), ("C01", "worktree.py"), ("C02", "worktree.py")):
            with self.subTest(case=key, name=name):
                self.check_missing_input(key, name)

    def check_missing_input(self, key, name):
        gold = load(ROOT / "rubric.json")
        raw = load(ROOT / "results/skill.json")
        marks = load(ROOT / "results/skill.marks.json")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "eval"
            shutil.copytree(ROOT / "cases", root / "cases")
            shutil.copyfile(ROOT / "rubric.json", root / "rubric.json")
            shutil.copyfile(ROOT / "required_files.json", root / "required_files.json")
            shutil.copyfile(ROOT / "prompt.md", root / "prompt.md")
            out = root / "out"
            with patch("score.HERE", root), patch.object(prepare, "HERE", root):
                (root / "cases" / key / name).unlink()
                for action in (lambda: template(gold, raw), lambda: score(gold, raw, marks),
                               lambda: prepare.prepare(out)):
                    with self.assertRaisesRegex(ValueError, key + ".*" + name):
                        action()
                self.assertFalse(out.exists())

    def test_replay_is_independent_of_current_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "results", root / "results")
            current = load(ROOT / "rubric.json")
            current["C03"]["control"] += " 修改当前说明。"
            (root / "rubric.json").write_text(json.dumps(current), encoding="utf-8")
            shutil.copyfile(ROOT / "score.py", root / "score.py")
            cmd = [sys.executable, "-B", "-X", "utf8", "score.py", "--replay", "skill"]
            result = subprocess.run(cmd, cwd=root, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(json.loads(result.stdout), load(root / "results/skill.score.json"))
            (root / "results/rubric.v4.0.json").write_bytes(b"{}")
            altered = subprocess.run(cmd, cwd=root, capture_output=True)
            self.assertNotEqual(altered.returncode, 0)
            self.assertIn("快照", altered.stderr.decode("utf-8"))

    def test_replay_rejects_changed_records(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "results"
            shutil.copytree(ROOT / "results", folder)
            with patch("score.HERE", root):
                for group in ("baseline", "skill"):
                    for suffix in (".marks.json", ".score.json", ".json"):
                        path = folder / (group + suffix)
                        data = load(path)
                        if suffix == ".marks.json":
                            data["labels"]["C01"] = [None]
                        elif suffix == ".score.json":
                            data["metrics"]["f1"] = 0.8
                        else:
                            data["C01"]["note"] += "!"
                        path.write_text(json.dumps(data), encoding="utf-8")
                        with self.subTest(file=path.name), self.assertRaisesRegex(ValueError, path.name):
                            replay(group)
                        shutil.copyfile(ROOT / "results" / path.name, path)

    def test_replay_checks_recalculated_score(self):
        with patch("score.calculate", return_value={"metrics": {"f1": 0.8}}):
            with self.assertRaisesRegex(ValueError, "复算结果"):
                replay("skill")

    def test_prepare_ignores_user_exclusions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / "xdg/git"
            config.mkdir(parents=True)
            (config / "ignore").write_bytes(b"README.md\nclient.py\n")
            out = root / "fixtures"
            with patch.dict(os.environ, {"XDG_CONFIG_HOME": str(config.parent)}):
                prepare.prepare(out)
            self.assertEqual((out / "prompt.md").read_bytes(), (ROOT / "prompt.md").read_bytes())
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1")
            for name, src in [("README.md", "contract.md"), ("client.py", "client.py")]:
                for revision in ("HEAD:", ":"):
                    data = subprocess.check_output(["git", "show", revision + name], cwd=out / "C03", env=env)
                    self.assertEqual(data, (ROOT / "cases/C03" / src).read_bytes())

    def test_prepare_failure_leaves_no_partial_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "fixtures"
            with patch.object(prepare, "git", side_effect=OSError("git failed")):
                with self.assertRaisesRegex(OSError, "git failed"):
                    prepare.prepare(out)
            self.assertFalse(out.exists())

    def test_case_missing_from_both_rubric_and_answers(self):
        gold = load(ROOT / "rubric.json")
        raw = load(ROOT / "results/skill.json")
        del gold["C05"], raw["C05"]
        with self.assertRaisesRegex(ValueError, "C05"):
            template(gold, raw)
        with self.assertRaisesRegex(ValueError, "C05"):
            score(gold, raw, {})

    def test_extra_rubric_case_is_rejected(self):
        gold = load(ROOT / "rubric.json")
        gold["nonexistent-case"] = {"bugs": []}
        with self.assertRaisesRegex(ValueError, "nonexistent-case"):
            template(gold, {})

    def test_report_links_to_frozen_inputs(self):
        report = (ROOT / "results/report.md").read_text("utf-8")
        manifest = load(ROOT / "results/manifest.json")
        revision = "b9fee5ee4d9450b9363671bc656f33f6f7576c1d"
        for name in ("prompt.md", "grading.md", "rubric.json"):
            path = "code-review-evals/" + name
            self.assertIn(path, manifest)
            self.assertIn(f"](https://github.com/dadada829/codex-code-review/blob/{revision}/{path})", report)
            self.assertNotIn(f"](../{name})", report)


class RubricValidation(unittest.TestCase):
    def setUp(self):
        self.gold = load(ROOT / "rubric.json")
        self.raw = {key: {"status": "ok", "findings": [], "note": "已检查"} for key in self.gold}

    def test_review_schema_and_repo_paths(self):
        finding = {"file": "src/wrong.py", "line": 100, "reason": "定位不匹配", "level": "P2"}
        self.raw["C01"]["findings"] = [finding]
        draft = template(self.gold, self.raw)
        draft["labels"]["C01"] = [self.gold["C01"]["bugs"][0]["id"]]
        self.assertEqual(score(self.gold, self.raw, draft)["counts"]["located"], 0)
        for change in [{"severity": "P0"}, *({"file": p} for p in (
                "../a", "src/../a", r"src\..\a", "C:/a", r"C:\a", "C:a", "/a", r"\\host\dir\a",
                ".", "dir/.", "dir/", "./C:/a", "a\0b"))]:
            self.raw["C01"]["findings"] = [{**finding, **change}]
            with self.subTest(change=change):
                for action in (lambda: template(self.gold, self.raw), lambda: score(self.gold, self.raw, {})):
                    with self.assertRaisesRegex(ValueError, "C01"):
                        action()
        self.raw["C01"] = {**self.raw["C01"], "findings": [], "extra": []}
        with self.assertRaisesRegex(ValueError, "C01"):
            template(self.gold, self.raw)

    def test_invalid_rubric_rejected_before_marking_and_scoring(self):
        bugs = self.gold["C03"]["bugs"]
        original = bugs[0]
        for field, value in [("level", "P9"), ("lines", [0]), ("lines", ["3"]), ("lines", []),
                             ("lines", [True]), ("file", " "), ("reason", ""), ("id", None),
                             ("id", "待裁定")]:
            with self.subTest(field=field, value=value):
                bugs[0] = {**original, field: value}
                with self.assertRaisesRegex(ValueError, "C03"):
                    template(self.gold, self.raw)
                with self.assertRaisesRegex(ValueError, "C03"):
                    score(self.gold, self.raw, {})
        bugs[:] = [original, original]
        with self.assertRaisesRegex(ValueError, "C03"):
            template(self.gold, self.raw)

    def test_rubric_locations_match_staged_files(self):
        bug = self.gold["C03"]["bugs"][0]
        for file, lines in [("missing.py", [1]), ("before.py", [1]), ("app.py", [2, 999]),
                            ("client.py", [999]), ("../app.py", [1])]:
            with self.subTest(file=file, lines=lines):
                bug.update(file=file, lines=lines)
                with self.assertRaisesRegex(ValueError, "C03"):
                    template(self.gold, self.raw)
                with self.assertRaisesRegex(ValueError, "C03"):
                    score(self.gold, self.raw, {})
        bug.update(file="client.py", lines=[5])
        template(self.gold, self.raw)


class Scoring(unittest.TestCase):
    def setUp(self):
        self.raw = load(ROOT / "results/skill.json")
        self.gold = load(ROOT / "results/rubric.v4.0.json")
        self.marks = load(ROOT / "results/skill.marks.json")

    def recalculate(self):
        draft = review_template(self.gold, self.raw)
        draft["labels"] = self.marks["labels"]
        return calculate(self.gold, self.raw, draft)

    def test_scoring_ignores_current_sample_line_numbers(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "cases", root / "cases")
            shutil.copytree(ROOT / "results", root / "results")
            shutil.copyfile(ROOT / "required_files.json", root / "required_files.json")
            (root / "cases/C03/staged.py").write_text(
                'def summarize(rows):\n    return sum(1 for _ in rows), [r["name"] for r in rows]\n',
                encoding="utf-8")
            current = load(ROOT / "rubric.json")
            current["C03"]["bugs"][0]["lines"] = [2]
            (root / "rubric.json").write_text(json.dumps(current), encoding="utf-8")
            with patch("score.HERE", root):
                self.assertEqual(self.recalculate(), load(root / "results/skill.score.json"))

    def test_recorded_runs(self):
        for group in ("baseline", "skill"):
            self.assertEqual(replay(group), load(ROOT / "results" / (group + ".score.json")))

    def test_duplicate_is_not_another_hit(self):
        self.raw["C05"]["findings"].append(self.raw["C05"]["findings"][0])
        self.marks["labels"]["C05"].append("quantity")
        stats = self.recalculate()["counts"]
        self.assertEqual((stats["tp"], stats["fp"], stats["fn"]), (5, 1, 0))

    def test_duplicate_cannot_cover_an_independent_cause(self):
        # 报告条数仍为两条，但重复数量错误不能抵消漏报的排序错误。
        case = self.raw["C05"]
        case["findings"][1] = {**case["findings"][0], "reason": "同一编号后写的数量覆盖前一笔。"}
        self.marks["labels"]["C05"][1] = "quantity"
        result = self.recalculate()
        self.assertEqual(result["cases"]["C05"], {
            "hits": ["quantity"], "missed": ["order"], "false_positive_numbers": [2]})
        stats = result["counts"]
        self.assertEqual((stats["tp"], stats["fp"], stats["fn"]), (4, 1, 1))

    def test_severity_disagreement_does_not_change_detection(self):
        examples = self.prompt_example()
        item = examples["R01"]["findings"][0]
        raw = {"R01": examples["R01"]}
        # 合成全部 16 种参考级别与报告级别组合，只验证评分器，不改变历史标注。
        for expected, level in product(("P0", "P1", "P2", "P3"), repeat=2):
            with self.subTest(expected=expected, reported=level):
                gold = {"R01": {"bugs": [{"id": "export", "file": item["file"],
                                          "lines": [item["line"]], "level": expected}]}}
                item["level"] = level
                marks = review_template(gold, raw)
                marks["labels"]["R01"] = ["export"]
                result = calculate(gold, raw, marks)
                self.assertEqual(result["metrics"]["level_agreement"], float(level == expected))
                self.assertEqual(result["metrics"]["f1"], 1)
                self.assertEqual(result["metrics"]["location_accuracy"], 1)

    def test_missed_and_false_alarm(self):
        self.raw["C02"]["findings"] = self.raw["C05"]["findings"][1:]
        self.marks["labels"]["C02"] = [None]
        self.raw["C05"]["findings"].pop()
        self.marks["labels"]["C05"].pop()
        result = self.recalculate()
        self.assertEqual(result["cases"]["C05"]["missed"], ["order"])
        self.assertEqual(result["metrics"]["f1"], 0.8)
        self.assertEqual(result["metrics"]["clean_false_positive_rate"], 0.25)

    def test_failure_is_not_a_clean_review(self):
        self.raw["C02"]["status"] = "failed"
        result = self.recalculate()
        self.assertIsNone(result["metrics"])
        self.assertEqual(result["counts"]["exact_cases"], 7)
        self.assertEqual(result["counts"]["failed"], ["C02"])

    def prompt_example(self):
        prompt = (ROOT / "prompt.md").read_text("utf-8")
        _, fence, block = prompt.partition("```json")
        self.assertTrue(fence, "提示词缺少完整的 JSON 示例")
        return json.loads(block.partition("```")[0], object_pairs_hook=unique_keys)

    def test_prompt_example_can_be_scored(self):
        reviews = self.prompt_example()
        gold = {"R01": {"bugs": [{"id": "early-return", "file": "export.py", "lines": [18], "level": "P2"}]},
                "R02": {"bugs": []}, "R03": {"bugs": []}}
        marks = review_template(gold, reviews)
        marks["labels"]["R01"] = ["early-return"]
        result = calculate(gold, reviews, marks)
        self.assertEqual(result["counts"]["failed"], ["R03"])
        self.assertEqual(result["counts"]["exact_cases"], 2)
        self.assertEqual(result["counts"]["located"], 1)
        self.assertEqual(result["counts"]["same_level"], 1)
        self.assertIsNone(result["metrics"])

    def test_failed_example_in_prompt(self):
        example = self.prompt_example()["R03"]
        self.assertEqual(example["status"], "failed")
        self.raw["C03"] = example
        self.marks["labels"]["C03"] = []
        result = self.recalculate()
        self.assertIsNone(result["metrics"])
        self.assertEqual(result["cases"]["C03"]["unassessed"], ["iterator"])
        example["findings"] = self.raw["C01"]["findings"]
        with self.assertRaisesRegex(ValueError, "C03"):
            review_template(self.gold, self.raw)

    def test_missing_case(self):
        del self.raw["C08"]
        with self.assertRaises(ValueError):
            self.recalculate()

    def test_pending_mark(self):
        with self.assertRaises(ValueError):
            calculate(self.gold, self.raw, review_template(self.gold, self.raw))

    def test_changed_answer(self):
        self.raw["C01"]["findings"][0]["line"] = 1
        with self.assertRaises(ValueError):
            calculate(self.gold, self.raw, self.marks)

    def test_no_findings(self):
        for key in self.raw:
            self.raw[key]["findings"] = []
            self.marks["labels"][key] = []
        stats = self.recalculate()
        self.assertEqual(stats["counts"]["fn"], 5)
        self.assertEqual(stats["metrics"]["recall"], 0)
        self.assertIsNone(stats["metrics"]["precision"])


if __name__ == "__main__":
    unittest.main()
