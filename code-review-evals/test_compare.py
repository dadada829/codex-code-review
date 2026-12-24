"""只运行自编样本。历史题的构建测试用微型本地文件，不依赖网络或第三方代码。"""
import asyncio
from pathlib import Path
import runpy
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch

from compare import DATA, compare, draft, evaluate, historical
from prepare import git
from score import load


def entry(key, version):
    folder = DATA / "cases" / key
    app = ModuleType("app")
    app.__dict__.update(runpy.run_path(str(folder / (version + ".py"))))
    with patch.dict(sys.modules, {"app": app}):
        return runpy.run_path(str(folder / "client.py"))["run"]


class CrossFile(unittest.TestCase):
    def test_transaction(self):
        for version, balance in (("before", 100), ("staged", 80)):
            run = entry("P01", version)
            self.assertEqual(run(99), balance)
            self.assertEqual(run(2), 80)

    def test_invalidation_by_caller(self):
        for version in ("before", "staged"):
            self.assertEqual(entry("P02", version)("new"), "new")

    def test_concurrent_reservations(self):
        for version, expected in (("before", (1, 0)), ("staged", (2, -1))):
            self.assertEqual(asyncio.run(entry("P03", version)()), expected)

    def test_retry(self):
        for version, expected in (("before", [7]), ("staged", [])):
            run = entry("P04", version)
            self.assertEqual(run(True), expected)
            self.assertEqual(run(False), [7])

    def test_cache_key(self):
        for version, second in (("before", "Thé"), ("staged", "Tea")):
            run = entry("P05", version)
            self.assertEqual(run(["en", "fr"]), ["Tea", second])
            self.assertEqual(run(["fr", "fr"]), ["Thé", "Thé"])

    def test_queue_restored(self):
        for version in ("before", "staged"):
            run = entry("P06", version)
            self.assertEqual(run(True), [11, 12])
            self.assertEqual(run(False), [12])


class PairedRun(unittest.TestCase):
    def test_reverse_patch_and_source_integrity(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            spec = {"fixed": "new", "parent": "old", "contract": "test", "blobs": {}}
            for rev in ("new", "old"):
                (root / rev).mkdir()
                path = root / rev / "code.py"
                path.write_bytes(rev.encode())
                spec["blobs"][rev] = {"code.py": git(root, "hash-object", "--no-filters", str(path)).decode().strip()}
            repo = root / "sample"
            historical(repo, root, spec)
            self.assertEqual(git(repo, "show", "HEAD:code.py"), b"new")
            self.assertEqual(git(repo, "show", ":code.py"), b"old")
            # 本地克隆和离线文件两条路径应产生完全相同的版本。
            git(repo, "commit", "-qm", "Other version")
            revisions = {name: git(repo, "rev-parse", ref).decode().strip()
                         for name, ref in (("new", "HEAD^"), ("old", "HEAD"))}
            clone_spec = dict(spec, fixed=revisions["new"], parent=revisions["old"],
                              blobs={rev: spec["blobs"][name] for name, rev in revisions.items()})
            historical(root / "copy", repo, clone_spec)
            self.assertEqual(git(root / "copy", "show", "HEAD:code.py"), b"new")
            self.assertEqual(git(root / "copy", "show", ":code.py"), b"old")
            (root / "old" / "code.py").write_bytes(b"other")
            with self.assertRaisesRegex(ValueError, "历史对象"):
                historical(root / "invalid", root, spec)

    def test_evidence_only_counts_unique_hits(self):
        gold = {"P01": load(DATA / "rubric.json")["P01"]}
        item = {"file": "app.py", "line": 3, "level": "P2", "reason": "test"}
        raw = {"P01": {"status": "ok", "findings": [item, item], "note": "test"}}
        marks = draft(gold, raw)
        marks["labels"]["P01"] = ["partial", "partial"]
        for bad in ([], [[0] * 4], [[None] * 4] * 2, [[True] * 4] * 2, [[2] * 4] * 2):
            marks["evidence"]["P01"] = bad
            with self.assertRaisesRegex(ValueError, "证据"):
                evaluate(gold, raw, marks)
        marks["evidence"]["P01"] = [[1, 1, 0, 1], [1] * 4]
        result = evaluate(gold, raw, marks)
        self.assertEqual(result["counts"]["fp"], 1)
        self.assertEqual(result["metrics"]["evidence_completeness"], 0)

    def test_failure_and_zero_denominators(self):
        gold = load(DATA / "rubric.json")
        raw = {key: {"status": "ok", "note": "test", "findings": []} for key in gold}
        raw["P02"]["status"] = "failed"
        results = compare(raw, draft(gold, raw))
        self.assertIsNone(results["all"]["metrics"])
        self.assertIsNone(results["custom"]["metrics"])
        rates = results["historical"]["metrics"]
        self.assertEqual(rates["recall"], 0)
        self.assertIsNone(rates["evidence_completeness"])
        self.assertIsNone(rates["clean_false_positive_rate"])

    def test_replay(self):
        folder = DATA / "results"
        for arm in ("a", "b"):
            result = compare(load(folder / (arm + ".json")), load(folder / (arm + ".marks.json")))
            self.assertEqual(result, load(folder / (arm + ".score.json")))
