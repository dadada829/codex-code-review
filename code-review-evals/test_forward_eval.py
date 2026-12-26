"""完整仓库评测的离线回归。只用临时仓库，不依赖第三方源码。"""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import forward_fixtures as fixtures
from forward_eval import draft, evaluate
from prepare import git


def write(path, obj):
    path.write_text(json.dumps(obj), "utf-8")


class FixtureTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.src = self.root / "click"
        self.out = self.root / "out"
        self.src.mkdir()
        git(self.src, "init", "-q", "-b", "main")
        (self.src / "caller.bin").write_bytes(b"\0\n\xff")
        for value in ("old", "bug", "fix"):
            (self.src / "logic.py").write_text(value, "utf-8")
            git(self.src, "add", ".")
            git(self.src, "commit", "-qm", "hidden " + value)
        refs = git(self.src, "rev-parse", "HEAD", "HEAD~1", "HEAD~2",
                   "HEAD~1^{tree}", "HEAD~2^{tree}").decode().split()
        self.case = dict(zip(("repair", "commit", "parent", "tree", "base_tree"), refs))
        self.case.update(project="click", bugs=[
            dict(id="a", level="P2", file="logic.py", lines=[1], reason="bad")])
        self.catalog = self.root / "cases.json"
        write(self.catalog, {"R01": self.case})
        (self.root / "task.md").write_text("review", "utf-8")
        context = patch.object(fixtures, "HERE", self.root)
        context.start()
        self.addCleanup(context.stop)

    def test_lifecycle_selection_round_trips_without_exposing_the_catalog(self):
        write(self.root / "lifecycle.json", {"R11": self.case})
        manifest = fixtures.prepare(self.root, self.out, suite="lifecycle")
        self.assertEqual(fixtures.verify(self.out), manifest)
        self.assertEqual({p.name for p in (self.out / "inputs").iterdir()}, {"task.md", "R11"})
        manifest["suite"] = "main"
        write(self.out / "manifest.json", manifest)
        with self.assertRaises(ValueError):
            fixtures.verify(self.out)

    def test_whole_trees_without_history_or_future(self):
        manifest = fixtures.prepare(self.root, self.out)
        self.assertEqual(fixtures.verify(self.out), manifest)
        repo = self.out / "inputs" / "R01"
        self.assertEqual(git(repo, "show", "HEAD:caller.bin"), b"\0\n\xff")
        self.assertEqual(git(repo, "show", "HEAD:logic.py"), b"bug")
        self.assertEqual(git(repo, "show", "HEAD^:logic.py"), b"old")
        objects = git(repo, "cat-file", "--batch-all-objects", "--batch-check").decode()
        self.assertEqual(objects.count(" commit "), 2)
        for ref in ("commit", "parent", "repair"):
            self.assertNotIn(self.case[ref], objects)
        self.assertNotIn(git(self.src, "rev-parse", "HEAD:logic.py").decode().strip(), objects)
        with self.assertRaises(FileExistsError):
            fixtures.prepare(self.root, self.out)
        git(repo, "remote", "add", "leak", "example.invalid")
        with self.assertRaises(ValueError):
            fixtures.verify(self.out)

    def test_source_or_annotation_mismatch_never_publishes(self):
        for field, value in (("parent", self.case["repair"]), ("tree", "1" * 40),
                             ("repair", self.case["parent"]),
                             ("bugs", [dict(self.case["bugs"][0], lines=[2])])):
            with self.subTest(field=field):
                write(self.catalog, {"R01": dict(self.case, **{field: value})})
                with self.assertRaises((ValueError, subprocess.CalledProcessError)):
                    fixtures.prepare(self.root, self.out)
                self.assertFalse(self.out.exists())

    def test_changed_brief_and_changed_labels_block_scoring(self):
        fixtures.prepare(self.root, self.out)
        brief = self.out / "inputs" / "task.md"
        brief.write_text("new", "utf-8")
        with self.assertRaises(ValueError):
            fixtures.verify(self.out)
        brief.write_text("review", "utf-8")
        self.case["bugs"][0]["level"] = "P3"
        write(self.catalog, {"R01": self.case})
        with self.assertRaises(ValueError):
            fixtures.verify(self.out)


class ScoringTest(unittest.TestCase):
    def setUp(self):
        self.main = fixtures.specification(False)
        self.answers = {k: dict(status="ok", findings=[], note="checked")
                        for k in self.main["cases"]}
        self.answers["R05"]["findings"] = [
            dict(file="src/pluggy/_manager.py", line=72, level="P2", reason="example"),
            dict(file="src/pluggy/_manager.py", line=83, level="P1", reason="example"),
        ]
        self.marks = draft(self.main, self.answers)
        self.marks["labels"]["R05"] = ["instance-function", "slot-function"]

    def score(self):
        return evaluate(self.main, self.answers, self.marks)

    def test_lifecycle_has_its_own_denominators(self):
        spec = fixtures.specification(False, suite="lifecycle")
        self.assertTrue(self.main["cases"].keys().isdisjoint(spec["cases"]))
        self.assertEqual(spec["task"], self.main["task"])
        answers = {k: dict(status="ok", findings=[], note="checked") for k in spec["cases"]}
        marks = draft(spec, answers)
        result = evaluate(spec, answers, marks)
        self.assertEqual(result["track"], "lifecycle")
        self.assertEqual(result["counts"]["clean_cases"], 2)
        self.assertEqual(result["counts"]["expected_bugs"], 7)
        self.assertEqual(result["counts"]["fn"], 7)
        self.assertNotIn("groups", result)
        with self.assertRaises(ValueError):
            evaluate(spec, answers, self.marks)

    def test_suite_cannot_select_an_arbitrary_path_or_mix_calibration(self):
        with self.assertRaises(ValueError):
            fixtures.specification(False, suite="../cases")
        with self.assertRaises(ValueError):
            fixtures.specification(True, suite="lifecycle")

    def test_original_tracks_keep_their_snapshot_ids(self):
        from score import fingerprint

        self.assertEqual(fingerprint(self.main),
                         "f57ab074abce76ce4d8c421f0bd0a7e30b3fd0019dd686b95dc5bb075a148c4e")
        self.assertEqual(fingerprint(fixtures.specification(True)),
                         "d621ef7a3275b5dd167b75b2feec3e7a6d33cb3a86bdf0acbaf783435bfe229a")

    def test_calibration_separate_and_levels_scenario_specific(self):
        other = fixtures.specification(True)
        self.assertEqual(list(other["cases"]), ["R05"])
        self.assertNotIn(other["cases"]["R05"]["calibration"]["context"], self.main["task"])
        self.assertEqual([b["level"] for b in other["cases"]["R05"]["bugs"]], ["P1", "P2"])
        answers = {"R05": self.answers["R05"]}
        with self.assertRaises(ValueError):
            evaluate(other, answers, self.marks)
        labels = draft(other, answers)
        labels["labels"]["R05"] = self.marks["labels"]["R05"]
        result = evaluate(other, answers, labels)
        self.assertEqual(result["track"], "calibration")
        self.assertEqual(result["metrics"]["level_agreement"], 0)
        self.assertIsNone(result["metrics"]["clean_false_positive_rate"])

    def test_invalid_ids_lines_and_duplicate_roots(self):
        for change in ({"lines": [True]}, {"level": "P4"}, {"file": "../outside"}):
            cases = deepcopy(self.main["cases"])
            cases["R05"]["bugs"][0].update(change)
            with self.assertRaises(ValueError):
                fixtures.validate(cases)
        for key in ("../R01", "R07"):
            with self.assertRaises(ValueError):
                fixtures.validate(dict(cases, **{key: cases["R01"]}))
        cases = deepcopy(self.main["cases"])
        cases["R05"]["bugs"] *= 2
        with self.assertRaises(ValueError):
            fixtures.validate(cases)

    def test_counts_by_exposure_and_unknown_cost(self):
        result = self.score()
        self.assertEqual(result["counts"]["expected_bugs"], 4)
        self.assertEqual(result["counts"]["clean_cases"], 3)
        self.assertEqual(result["metrics"]["recall"], 0.5)
        self.assertEqual(result["metrics"]["level_agreement"], 0.5)
        self.assertEqual(result["groups"]["previously_seen"]["counts"]["cases"], 2)
        self.assertEqual(result["groups"]["new_projects"]["counts"]["cases"], 4)
        self.assertIsNone(result["usage"]["input_tokens"])
        self.assertIsNone(result["repairs"]["pass_rate"])
        self.assertEqual(result["repairs"]["unverified"], 2)

    def test_verified_repairs_require_evidence_and_exclude_duplicates(self):
        checks = self.marks["repairs"]["R05"]
        checks[0] = {"status": "passed", "evidence": ""}
        with self.assertRaises(ValueError):
            self.score()
        checks[0]["evidence"] = "before red, after green, control green"
        self.assertEqual(self.score()["repairs"]["coverage"], 0.5)
        checks[1] = {"status": "failed", "evidence": "still red"}
        self.assertEqual(self.score()["repairs"]["pass_rate"], 0.5)
        for mark in ("instance-function", None):
            self.marks["labels"]["R05"][1] = mark
            with self.assertRaises(ValueError):
                self.score()
        checks[1] = None
        self.assertEqual(self.score()["repairs"]["unverified"], 0)

    def test_usage_rejects_missing_source_or_invalid_numbers(self):
        usage = self.marks["usage"]
        usage["elapsed_seconds"] = 2.8
        with self.assertRaises(ValueError):
            self.score()
        usage.update(source="host log", input_tokens=300, output_tokens=0)
        self.assertEqual(self.score()["usage"], usage)
        for key, value in (("input_tokens", -1), ("output_tokens", 0.1),
                           ("elapsed_seconds", True), ("elapsed_seconds", float("nan"))):
            with patch.dict(usage, {key: value}), self.assertRaises(ValueError):
                self.score()

    def test_failure_does_not_become_a_clean_answer(self):
        self.answers["R01"]["status"] = "failed"
        with self.assertRaises(ValueError):
            self.score()
        labels = self.marks["labels"]
        self.marks = draft(self.main, self.answers)
        self.marks["labels"] = labels
        result = self.score()
        self.assertIsNone(result["metrics"])
        self.assertIsNone(result["repairs"]["coverage"])
        self.assertIsNone(result["groups"]["new_projects"]["metrics"])


if __name__ == "__main__":
    unittest.main()
