"""通过真实 Git 仓库和命令行检查收集结果。"""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "code-review/scripts/collect_changes.py"


class CollectorTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.repo = self.home / "测试 repo"
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_CEILING_DIRECTORIES=str(self.home.parent.resolve()),
                        GIT_AUTHOR_NAME="Fixture", GIT_COMMITTER_NAME="Fixture",
                        GIT_AUTHOR_EMAIL="test@example.invalid", GIT_COMMITTER_EMAIL="test@example.invalid")
        self.git("init", "-q", "-b", "main", str(self.repo), cwd=self.home)

    def git(self, *args, cwd=None, stdin=None):
        data = subprocess.check_output(["git", *args], cwd=cwd or self.repo, env=self.env, input=stdin)
        return data.decode("utf-8").strip()

    def commit(self, path="app.py", text="original\n"):
        (self.repo / path).write_text(text, encoding="utf-8")
        self.git("add", "--", path)
        self.git("commit", "-qm", "fixture")
        return self.git("rev-parse", "HEAD")

    def collect(self, *args, repo=None, error=0, **env):
        result = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", str(SCRIPT), "--repo", str(repo or self.repo), "--scope", *args],
            cwd=self.home, env={**self.env, **env}, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, error, result)
        if error:
            self.assertEqual(result.stdout, "")
            self.assertTrue(result.stderr.strip())
            self.assertNotIn("Traceback", result.stderr)
            return result.stderr
        return json.loads(result.stdout)

    def test_foreign_git_environment(self):
        self.commit()
        other = self.home / "other"
        self.git("clone", "-q", str(self.repo), str(other))
        (self.repo / "app.py").write_text("staged\n", encoding="utf-8")
        self.git("add", "app.py")
        index = (self.repo / ".git/index").read_bytes()
        for env in ({"GIT_DIR": str(other / ".git")},
                    {"GIT_DIR": str(other / ".git"), "GIT_WORK_TREE": str(other)},
                    {"GIT_INDEX_FILE": str(other / ".git/index")},
                    {"GIT_COMMON_DIR": str(other / ".git"), "GIT_OBJECT_DIRECTORY": str(other / ".git/objects")}):
            with self.subTest(env=env):
                result = self.collect("staged", **env)
                self.assertTrue(self.repo.samefile(result["repo"]))
                self.assertEqual(result["changes"], [{"layer": "staged", "status": "M", "path": "app.py"}])
        self.assertEqual(index, (self.repo / ".git/index").read_bytes())

    def test_ambiguous_ref(self):
        first = self.commit()
        self.git("branch", "release")
        last = self.commit("next.py")
        self.git("tag", "release")
        self.git("config", "core.warnAmbiguousRefs", "false")
        for args in [("branch", "--base", "release"), ("commit", "--head", "release"),
                     ("branch", "--base", "main", "--head", "release"),
                     ("repository", "--head", "release")]:
            with self.subTest(args=args):
                self.assertIn("release", self.collect(*args, error=1))
        data = self.collect("branch", "--base", "refs/heads/release", "--head", "refs/tags/release")
        self.assertEqual((data["merge_base"], data["head"]), (first, last))
        self.assertEqual([x["path"] for x in data["changes"]], ["next.py"])

    def test_trace_output_is_not_an_ambiguous_ref(self):
        head = self.commit()
        self.assertEqual(self.collect("commit", GIT_TRACE="1")["head"], head)

    def test_shallow_boundary_and_real_root(self):
        first = self.commit()
        self.commit("extra.py")
        shallow = self.home / "shallow"
        self.git("clone", "-q", "--depth=1", "--no-local", str(self.repo), str(shallow))
        self.assertIn("父提交", self.collect("commit", repo=shallow, error=1))
        self.assertEqual(len(self.collect("repository", repo=shallow)["changes"]), 2)
        self.git("fetch", "-q", "--unshallow", cwd=shallow)
        self.assertEqual([x["path"] for x in self.collect("commit", repo=shallow)["changes"]], ["extra.py"])
        root = self.collect("commit", "--head", first)
        self.assertIsNone(root["parent"])
        self.assertEqual(root["changes"], [{"layer": "commit", "status": "A", "path": "app.py"}])

    def test_repository_snapshot(self):
        first = self.commit()
        self.assertEqual(self.collect("all")["changes"], [])
        self.assertEqual([x["path"] for x in self.collect("repository")["changes"]], ["app.py"])
        sub = self.repo / "子 目录"
        sub.mkdir()
        head = self.commit("子 目录/新 文件.py")
        self.git("rm", "-q", "app.py")
        (self.repo / "local.py").write_text("local", encoding="utf-8")
        data = self.collect("repository", repo=sub)
        self.assertEqual(data["head"], head)
        self.assertEqual({x["path"] for x in data["changes"]}, {"app.py", "子 目录/新 文件.py"})
        self.assertTrue(all(x["layer"] == "repository" for x in data["changes"]))
        earlier = self.collect("repository", "--head", first)
        self.assertEqual([x["path"] for x in earlier["changes"]], ["app.py"])

    def test_unborn_repository(self):
        self.collect("repository", error=1)
        (self.repo / "before.txt").write_text("hello", encoding="utf-8")
        self.git("add", "before.txt")
        report = self.collect("staged")
        self.assertEqual(report["changes"][0]["status"], "A")
        self.assertIsNone(report["head"])
        self.assertEqual(report["index_entries"][0]["oid"], self.git("rev-parse", ":before.txt"))

    def test_index_evidence_survives_restage(self):
        self.commit("app.py", "x = 1\n")
        base = self.commit("client.py", "caller\n")
        (self.repo / "app.py").write_bytes(b"x = 2\n")
        self.git("add", "app.py")
        report = self.collect("staged")
        self.assertEqual(report["head"], base)
        token = report["snapshot"]
        extra = self.collect("staged", "--expect-snapshot", token, "--index-path", "client.py")
        entries = {item["path"]: item["oid"] for item in extra["index_entries"]}
        self.assertEqual(self.git("cat-file", "blob", entries["client.py"]), "caller")
        (self.repo / "app.py").write_bytes(b"x = 3\n")
        self.assertEqual(self.collect("unstaged")["snapshot"], token)
        self.git("add", "app.py")
        self.assertEqual(self.git("cat-file", "blob", entries["app.py"]), "x = 2")
        newer = self.collect("staged")
        self.assertEqual(newer["changes"], report["changes"])
        self.assertNotEqual(newer["snapshot"], token)
        self.assertIn("重新收集", self.collect("staged", "--expect-snapshot", token, error=1))
        self.git("commit", "-qm", "move HEAD only")
        self.collect("all", "--expect-snapshot", newer["snapshot"], error=1)

    def test_intent_to_add_is_not_a_staged_blob(self):
        self.commit()
        (self.repo / "empty.py").write_bytes(b"")
        self.git("add", "-N", "empty.py")
        intent = self.collect("staged", "--index-path", "empty.py")
        self.assertEqual(intent["changes"], [])
        self.assertEqual(intent["index_entries"], [])
        self.assertEqual(intent["intent_to_add"], [{"path": "empty.py"}])
        unstaged = self.collect("all")
        self.assertEqual(unstaged["changes"], [{"layer": "unstaged", "status": "A", "path": "empty.py"}])
        self.assertEqual(unstaged["snapshot"], intent["snapshot"])
        self.git("add", "empty.py")
        self.collect("staged", "--expect-snapshot", intent["snapshot"], error=1)
        added = self.collect("staged")
        self.assertEqual(added["index_entries"][0]["oid"], self.git("rev-parse", ":empty.py"))
        self.git("rm", "--cached", "-q", "empty.py")
        self.git("add", "-N", "empty.py")
        self.collect("all", "--expect-snapshot", added["snapshot"], error=1)

    def test_index_path_normalization_and_missing(self):
        (self.repo / "src").mkdir()
        self.commit("src/client.py")
        token = self.collect("staged")["snapshot"]
        paths = ["./src/client.py", "src/./client.py"]
        if os.name == "nt":
            paths.append(r".\src\client.py")
        for path in paths:
            report = self.collect("staged", "--expect-snapshot", token, "--index-path", path,
                                  "--index-path", "absent.py")
            self.assertEqual([e["path"] for e in report["index_entries"]], ["src/client.py"])
            self.assertEqual(report["missing_index_paths"], ["absent.py"])
            self.assertTrue(report["warnings"])
        self.collect("staged", "--index-path", "../outside", error=2)

    def test_index_path_hex_unchanged_caller(self):
        self.commit()
        oid = self.git("rev-parse", "HEAD:app.py")
        caller = b"legacy/\xb1\xa8.py"
        self.git("update-index", "-z", "--index-info",
                 stdin=b"100644 " + oid.encode("ascii") + b"\t" + caller + b"\0")
        self.git("commit", "-qm", "legacy caller")
        (self.repo / "app.py").write_bytes(b"changed\n")
        self.git("add", "app.py")
        first = self.collect("staged")
        missing = b"legacy/\xff.py"
        report = self.collect("staged", "--expect-snapshot", first["snapshot"],
                              "--index-path-hex", caller.hex().upper(), "--index-path", "./app.py",
                              "--index-path-hex", missing.hex())
        self.assertEqual(report["changes"], first["changes"])
        self.assertEqual(report["missing_index_paths_hex"], [missing.hex()])
        self.assertTrue(report["warnings"])
        self.assertEqual(len(report["index_entries"]), 2)
        legacy = next(e for e in report["index_entries"] if e["path"] is None)
        self.assertEqual((legacy["path_hex"], legacy["oid"]), (caller.hex(), oid))
        self.assertEqual(self.git("cat-file", "blob", legacy["oid"]), "original")

    def test_index_path_hex_validation(self):
        for value in ("", "ff0", "gg", "00", b"../x".hex(), b"/x".hex(), b"x/../y".hex()):
            with self.subTest(value=value):
                self.collect("staged", "--index-path-hex", value, error=2)
        self.collect("repository", "--index-path-hex", "ff", error=2)

    def test_index_rename_and_deletion(self):
        self.commit()
        self.git("mv", "app.py", "renamed.py")
        report = self.collect("staged")
        self.assertEqual(report["changes"][0]["old_path"], "app.py")
        self.assertEqual([e["path"] for e in report["index_entries"]], ["renamed.py"])
        self.assertEqual(report["index_entries"][0]["oid"], self.git("rev-parse", report["head"] + ":app.py"))
        self.git("commit", "-qm", "rename")
        self.git("rm", "-q", "renamed.py")
        removed = self.collect("staged")
        self.assertEqual(removed["changes"][0]["status"], "D")
        self.assertEqual(removed["index_entries"], [])
        self.assertEqual(self.git("show", removed["head"] + ":renamed.py"), "original")

    def test_bare_revision_scopes(self):
        first = self.commit()
        tip = self.commit("other.py")
        bare = self.home / "mirror.git"
        self.git("clone", "--bare", "-q", str(self.repo), str(bare))
        data = self.collect("repository", repo=bare)
        self.assertEqual(data["head"], tip)
        self.assertEqual([x["path"] for x in data["changes"]], ["app.py", "other.py"])
        for args in [("commit",), ("branch", "--base", first)]:
            self.assertEqual([x["path"] for x in self.collect(*args, repo=bare)["changes"]], ["other.py"])
        for scope in ("all", "staged", "unstaged"):
            self.assertIn("工作区", self.collect(scope, repo=bare, error=1))

    def test_layers_untracked_and_ignored(self):
        self.commit()
        self.commit(".gitignore", "*.tmp\n")
        path = self.repo / "app.py"
        old = path.read_bytes()
        path.write_bytes(b"staged\n")
        self.git("add", "app.py")
        path.write_bytes(old)
        (self.repo / "ignore.tmp").write_bytes(b"tmp")
        (self.repo / "new.txt").write_bytes(b"new")
        changes = self.collect("all")["changes"]
        self.assertEqual([(c["layer"], c["path"]) for c in changes],
                         [("staged", "app.py"), ("unstaged", "app.py"), ("untracked", "new.txt")])
        self.assertEqual(self.collect("unstaged")["changes"], [changes[1]])

    def test_merge_first_parent_and_branch_divergence(self):
        first = self.commit()
        self.git("checkout", "-qb", "topic")
        self.git("mv", "app.py", "renamed.py")
        self.git("commit", "-qm", "rename")
        self.git("checkout", "-q", "main")
        parent = self.commit("main.txt")
        branch = self.collect("branch", "--base", "main", "--head", "topic")
        self.assertEqual(branch["merge_base"], first)
        self.git("merge", "-q", "--no-ff", "topic", "-m", "merge")
        merged = self.collect("commit")
        self.assertEqual(merged["parent"], parent)
        for result in (branch, merged):
            self.assertEqual(result["changes"], [
                {"layer": result["scope"], "status": "R", "old_path": "app.py", "path": "renamed.py"}])

    def test_ignored_submodule_pointer(self):
        old = self.commit()
        new = self.commit("next.py")
        self.git("clone", "-q", str(self.repo), str(self.repo / "dep"))
        self.git("update-index", "--add", "--cacheinfo", f"160000,{old},dep")
        base = self.commit(".gitmodules", '[submodule "dep"]\n\tpath = dep\n\turl = ./dep\n\tignore = all\n')
        self.assertEqual(self.collect("unstaged")["changes"],
                         [{"layer": "unstaged", "status": "M", "path": "dep"}])
        self.git("update-index", "--cacheinfo", f"160000,{new},dep")
        for scope in ("all", "staged"):
            with self.subTest(scope=scope):
                self.assertEqual(self.collect(scope)["changes"],
                                 [{"layer": "staged", "status": "M", "path": "dep"}])
        self.git("commit", "-qm", "update gitlink")
        for args in [("commit",), ("branch", "--base", base)]:
            with self.subTest(scope=args[0]):
                self.assertEqual(self.collect(*args)["changes"],
                                 [{"layer": args[0], "status": "M", "path": "dep"}])

    def test_replaced_commit_uses_original_tree_and_parent(self):
        first = self.commit()
        head = self.commit("next.py")
        self.git("replace", head, first)
        self.assertEqual(self.git("ls-tree", "--name-only", head), "app.py")
        snapshot = self.collect("repository", "--head", head)
        self.assertEqual([x["path"] for x in snapshot["changes"]], ["app.py", "next.py"])
        change = self.collect("commit", "--head", head)
        self.assertEqual(change["parent"], first)
        self.assertEqual(change["changes"], [{"layer": "commit", "status": "A", "path": "next.py"}])
        self.assertEqual(self.collect("branch", "--base", first)["merge_base"], first)

    def test_grafts_do_not_change_branch_base_or_relative_revisions(self):
        first = self.commit()
        self.git("checkout", "-qb", "topic")
        topic = self.commit("topic.py")
        self.git("checkout", "-q", "main")
        main = self.commit("main.py")
        grafts = self.repo / ".git/info/grafts"
        grafts.parent.mkdir(exist_ok=True)
        fake = f"{main} {topic}\n".encode("ascii")
        grafts.write_bytes(fake)
        with self.subTest(scope="branch"):
            result = self.collect("branch", "--base", "main", "--head", "topic")
            self.assertEqual(result["merge_base"], first)
            self.assertEqual(result["changes"], [{"layer": "branch", "status": "A", "path": "topic.py"}])
        for scope, revision in (("repository", "HEAD^"), ("commit", "HEAD~1")):
            with self.subTest(scope=scope):
                result = self.collect(scope, "--head", revision)
                self.assertEqual(result["head"], first)
                self.assertEqual([item["path"] for item in result["changes"]], ["app.py"])
        self.assertEqual(grafts.read_bytes(), fake)

    def test_partial_clone_does_not_download_tree(self):
        self.commit()
        self.git("config", "uploadpack.allowFilter", "true")
        partial = self.home / "partial"
        self.git("clone", "-qn", "--no-local", "--filter=tree:0", str(self.repo), str(partial))
        tree = self.git("rev-parse", "HEAD^{tree}")

        def missing():
            return self.git("rev-list", "--objects", "--all", "--missing=print", cwd=partial).splitlines()

        self.assertIn("?" + tree, missing())
        self.collect("repository", repo=partial, error=1, GIT_NO_LAZY_FETCH="0")
        self.assertIn("?" + tree, missing())
        self.git("cat-file", "-p", tree, cwd=partial)
        self.assertEqual(self.collect("repository", repo=partial)["changes"][0]["path"], "app.py")

    def test_non_utf8_paths_and_rename(self):
        self.commit()
        blob = self.git("rev-parse", "HEAD:app.py").encode("ascii")
        raw = b"legacy-\xb1\xa8\xb1\xed.py"

        def make_tree(path):
            entries = [b"100644 blob " + blob + b"\t" + name + b"\0" for name in (b"app.py", path)]
            return self.git("mktree", "-z", stdin=b"".join(entries))

        head = self.git("commit-tree", make_tree(raw), "-m", "legacy")
        for scope in ("repository", "commit"):
            with self.subTest(scope=scope):
                report = self.collect(scope, "--head", head)
                self.assertTrue(report["warnings"])
                normal, legacy = report["changes"]
                self.assertEqual(normal["path"], "app.py")
                self.assertIsNone(legacy["path"])
                self.assertEqual(bytes.fromhex(legacy["path_hex"]), raw)
        renamed = self.git("commit-tree", make_tree(b"new.py"), "-p", head, "-m", "rename")
        report = self.collect("commit", "--head", renamed)
        self.assertTrue(report["warnings"])
        self.assertEqual(report["changes"], [{"layer": "commit", "status": "R", "path": "new.py",
                                              "old_path": None, "old_path_hex": raw.hex()}])

    def test_shallow_branch_hides_newer_merge_base(self):
        root = self.commit()
        common = self.commit(text="common\n")
        self.git("checkout", "-qb", "topic")
        self.commit(text="original\n")
        self.git("checkout", "-q", "main")
        self.commit("one.py")
        self.commit("two.py")
        self.git("checkout", "-qb", "other", root)
        self.commit("other.py")
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "other", "-m", "merge")
        clone = self.home / "shallow"
        self.git("clone", "-q", "--no-local", "--depth=3", "--no-single-branch",
                 str(self.repo), str(clone))
        args = ("branch", "--base", "origin/main", "--head", "origin/topic")
        self.assertEqual(self.git("merge-base", "origin/main", "origin/topic", cwd=clone), root)
        self.assertIn("浅克隆", self.collect(*args, repo=clone, error=1))
        self.assertEqual(self.collect("branch", "--base", common, "--head", "origin/topic",
                                      repo=clone)["merge_base"], common)
        self.git("fetch", "-q", "--unshallow", cwd=clone)
        result = self.collect(*args, repo=clone)
        self.assertEqual(result["merge_base"], common)
        self.assertEqual(result["changes"], [{"layer": "branch", "status": "M", "path": "app.py"}])

    def test_multiple_merge_bases(self):
        root = self.commit()
        a = self.commit("a.py")
        self.git("checkout", "-qb", "other", root)
        b = self.commit("b.py")
        self.git("merge", "-q", "--no-ff", a, "-m", "merge B A")
        other = self.git("commit-tree", "HEAD^{tree}", "-p", a, "-p", b, "-m", "merge A B")
        error = self.collect("branch", "--base", other, error=1)
        self.assertIn(a, error)
        self.assertIn(b, error)

    def test_same_size_and_mtime_still_compares_content(self):
        self.commit()
        self.git("config", "core.trustctime", "false")
        self.git("config", "core.checkStat", "minimal")
        path = self.repo / "app.py"
        stamp = (1000000000, 1000000000)
        path.write_bytes(b"x = 1\n")
        os.utime(path, stamp)
        self.git("add", "app.py")
        staged = self.collect("staged")
        index = self.repo / ".git/index"
        before = index.read_bytes(), index.stat().st_mtime_ns
        path.write_bytes(b"x = 2\n")
        os.utime(path, stamp)
        for scope in ("unstaged", "all"):
            with self.subTest(scope=scope):
                report = self.collect(scope, "--expect-snapshot", staged["snapshot"])
                expected = staged["changes"] if scope == "all" else []
                self.assertEqual(report["changes"], expected + [
                    {"layer": "unstaged", "status": "M", "path": "app.py"}])
                self.assertEqual(report["index_entries"], staged["index_entries"])
                self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)

    def test_content_check_preserves_git_conversions_and_intent(self):
        self.commit(".gitattributes", "*.py text eol=crlf\n")
        self.commit("app.py", "x = 1\n")
        (self.repo / "app.py").write_bytes(b"x = 1\r\n")
        (self.repo / "new.py").write_bytes(b"")
        self.git("add", "-N", "new.py")
        self.git("update-index", "--split-index")
        report = self.collect("all")
        self.assertEqual(report["changes"], [{"layer": "unstaged", "status": "A", "path": "new.py"}])
        self.assertEqual(report["intent_to_add"], [{"path": "new.py"}])
        self.assertEqual(report["index_entries"], [])

    def test_filter_named_unspecified_only_matches_explicit_attributes(self):
        self.commit()
        self.commit("reset.txt")
        self.commit("actual.txt")
        self.commit(".gitattributes", "app.py diff=unspecified\n*.txt filter=unspecified\nreset.txt !filter\n")
        self.git("config", "filter.unspecified.clean", "echo ran >marker && cat")
        (self.repo / "app.py").write_bytes(b"ordinary change\n")
        (self.repo / "actual.txt").write_bytes(b"filtered change\n")
        for scope in ("all", "unstaged"):
            with self.subTest(scope=scope):
                report = self.collect(scope)
                self.assertEqual(report["unverified"], [{"reason": "filter", "path": "actual.txt"}])
                self.assertEqual([item["path"] for item in report["changes"]], ["actual.txt", "app.py"])
                self.assertFalse((self.repo / "marker").exists())

    def test_boolean_filter_attributes_can_collide_with_driver_names(self):
        self.commit()
        self.commit("a.txt")
        self.commit("b.txt")
        self.commit("c.txt")
        self.commit("d.txt")
        self.commit(".gitattributes", "a.txt filter\nb.txt -filter\nc.txt filter=set\nd.txt filter=unset\n")
        self.assertNotIn("unverified", self.collect("all"))
        for name in ("set", "unset"):
            self.git("config", f"filter.{name}.clean", "echo ran >marker && cat")
        for scope in ("all", "unstaged"):
            report = self.collect(scope)
            self.assertEqual(report["unverified"], [
                {"reason": "filter-ambiguous", "path": path, "value": value}
                for path, value in (("a.txt", "set"), ("b.txt", "unset"),
                                    ("c.txt", "set"), ("d.txt", "unset"))])
            self.assertTrue(report["warnings"])
            self.assertFalse((self.repo / "marker").exists())

    def test_optional_filter_without_command_needs_no_warning(self):
        self.commit()
        self.commit(".gitattributes", "app.py filter=demo\n")
        self.git("config", "filter.demo.required", "false")
        for scope in ("all", "unstaged"):
            with self.subTest(scope=scope):
                report = self.collect(scope)
                self.assertEqual(report["changes"], [])
                self.assertNotIn("unverified", report)
                self.assertNotIn("warnings", report)
        (self.repo / "app.py").write_bytes(b"changed\n")
        report = self.collect("all")
        self.assertEqual(report["changes"], [{"layer": "unstaged", "status": "M", "path": "app.py"}])
        self.assertNotIn("unverified", report)

    def test_filter_uses_effective_commands_and_required_value(self):
        self.commit()
        self.commit(".gitattributes", "app.py filter=demo\n")
        self.git("config", "filter.demo.required", "yes")
        self.git("config", "--add", "filter.demo.required", "off")
        self.git("config", "filter.demo.clean", "echo ran >marker && cat")
        (self.repo / "app.py").write_bytes(b"changed\n")
        pending = [{"reason": "filter", "path": "app.py"}]
        self.assertEqual(self.collect("all")["unverified"], pending)
        self.git("config", "--add", "filter.demo.clean", "")
        self.assertNotIn("unverified", self.collect("unstaged"))
        self.git("config", "filter.demo.process", "echo ran >marker && exit 1")
        self.assertEqual(self.collect("unstaged")["unverified"], pending)
        self.assertFalse((self.repo / "marker").exists())
        self.git("config", "filter.demo.process", "")
        self.git("config", "--add", "filter.demo.required", "on")
        self.assertEqual(self.collect("all")["unverified"], pending)

    def test_required_filter_without_command(self):
        self.commit()
        self.commit("other.py")
        self.commit(".gitattributes", "app.py filter=demo\n")
        self.git("config", "filter.demo.required", "true")
        for name in ("app.py", "other.py"):
            (self.repo / name).write_bytes(b"changed\n")
        for scope in ("unstaged", "all"):
            with self.subTest(scope=scope):
                report = self.collect(scope)
                self.assertEqual(report["unverified"], [{"reason": "filter", "path": "app.py"}])
                self.assertTrue(report["warnings"])
                self.assertEqual([item["path"] for item in report["changes"]], ["app.py", "other.py"])
        self.assertEqual(self.git("config", "filter.demo.required"), "true")

    def test_nested_repository_is_an_unverified_boundary(self):
        self.commit()
        nested = self.repo / "nested"
        self.git("clone", "-q", str(self.repo), str(nested))
        (nested / "inside.py").write_bytes(b"inside\n")
        (self.repo / "outside.py").write_bytes(b"outside\n")
        report = self.collect("all")
        self.assertEqual(report["unverified"], [{"reason": "nested-repository", "path": "nested/"}])
        self.assertTrue(report["warnings"])
        self.assertEqual([item["path"] for item in report["changes"]], ["nested/", "outside.py"])
        self.assertNotIn("unverified", self.collect("unstaged"))

    def test_hidden_index_paths(self):
        self.commit()
        self.commit("skip.py")
        self.git("update-index", "--assume-unchanged", "app.py")
        self.git("update-index", "--skip-worktree", "skip.py")
        for name in ("app.py", "skip.py"):
            (self.repo / name).write_bytes(b"local change\n")
        original = (self.repo / ".git/index").read_bytes()
        for scope in ("all", "unstaged"):
            result = self.collect(scope)
            self.assertTrue(result["warnings"])
            self.assertEqual({item["path"]: item["reason"] for item in result["unverified"]},
                             {"app.py": "assume-unchanged", "skip.py": "skip-worktree"})
        self.assertNotIn("unverified", self.collect("staged"))
        self.assertEqual((self.repo / ".git/index").read_bytes(), original)

    def test_worktree_filters_are_not_run(self):
        self.commit()
        self.commit("plain.py")
        self.commit(".gitattributes", "app.py filter=demo\n")
        marker = self.repo / "marker"
        self.git("config", "filter.demo.clean", "echo ran >marker && cat")
        self.git("config", "filter.demo.required", "true")
        (self.repo / "app.py").write_bytes(b"changed\n")
        (self.repo / "plain.py").write_bytes(b"plain change\n")
        for scope in ("all", "unstaged"):
            result = self.collect(scope)
            self.assertFalse(marker.exists())
            self.assertIn("plain.py", [item["path"] for item in result["changes"]])
            self.assertIn({"path": "app.py", "reason": "filter"}, result["unverified"])
            self.assertTrue(result["warnings"])
            self.git("config", "filter.demo.process", "echo ran >marker && exit 1")

    def test_filter_name_with_equals(self):
        self.commit()
        self.commit(".gitattributes", "app.py filter=demo=foo\n")
        marker = self.repo / "marker"
        self.git("config", "filter.demo=foo.required", "true")
        (self.repo / "app.py").write_bytes(b"changed\n")
        for setting, command in [("clean", "echo ran >marker && cat"),
                                 ("process", "echo ran >marker && exit 1")]:
            self.git("config", "filter.demo=foo." + setting, command)
            for scope in ("unstaged", "all"):
                report = self.collect(scope)
                self.assertFalse(marker.exists())
                self.assertIn({"reason": "filter", "path": "app.py"}, report["unverified"])
                self.assertIn({"layer": "unstaged", "status": "M", "path": "app.py"}, report["changes"])

    def test_documented_diffs_use_raw_content(self):
        self.commit()
        self.commit(".gitattributes", "app.py diff=summary\n")
        self.git("config", "diff.summary.textconv", "echo converted >marker && echo same #")
        (self.repo / "app.py").write_bytes(b"changed\n")
        self.git("add", "app.py")
        doc = (SCRIPT.parents[1] / "SKILL.md").read_text("utf-8")
        commands = re.findall(r"\x60git (diff [^\x60]*|show --root [^\x60]*)\x60", doc)
        self.assertTrue(commands)
        for command in commands:
            self.assertIn("--no-ext-diff", command.split())
            self.assertIn("--no-textconv", command.split())
        self.assertNotIn("git show :", doc)
        self.assertNotIn("git diff --cached", doc)
        oid = self.collect("staged")["index_entries"][0]["oid"]
        self.assertEqual(self.git("cat-file", "blob", oid), "changed")
        self.assertFalse((self.repo / "marker").exists())

    def test_worktree_review_preserves_index_and_next_add(self):
        self.commit(".gitattributes", "*.py filter=uppercase\n")
        for name in ("control.py", "all.py", "unstaged.py"):
            self.commit(name, "lower\n")
        self.git("config", "filter.uppercase.clean", "tr a-z A-Z")
        index = self.repo / ".git/index"
        for scope in ("control", "all", "unstaged"):
            name = scope + ".py"
            os.utime(self.repo / name, (1000000000, 1000000000))
            if scope != "control":
                before = index.read_bytes(), index.stat().st_mtime_ns
                report = self.collect(scope)
                self.assertIn({"reason": "filter", "path": name}, report["unverified"])
                with self.subTest(scope=scope, check="index"):
                    self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
            self.git("add", "--", name)
            with self.subTest(scope=scope, check="add"):
                self.assertEqual(self.git("show", ":" + name), "LOWER")

    def test_split_index_conversion_never_runs_filters(self):
        self.commit()
        self.commit(".gitattributes", "app.py filter=demo=foo\n")
        self.git("config", "core.splitIndex", "true")
        self.git("update-index", "--split-index")
        # 文件与索引的时间戳相同，Git 在转换索引时可能重新比较内容。
        stamp = (self.repo / "app.py").stat().st_mtime_ns
        index = self.repo / ".git/index"
        os.utime(index, ns=(stamp, stamp))
        marker = self.repo / "marker"
        self.git("config", "filter.demo=foo.clean", "echo ran >marker && cat")
        self.git("config", "filter.demo=foo.required", "true")
        before = index.read_bytes(), index.stat().st_mtime_ns
        for scope in ("staged", "unstaged", "all"):
            result = self.collect(scope)
            self.assertFalse(marker.exists(), scope)
            self.assertEqual(result["changes"], [])
            if scope != "staged":
                self.assertIn({"reason": "filter", "path": "app.py"}, result["unverified"])
            self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)

    def test_split_index_files_are_untouched(self):
        self.commit()
        self.git("config", "core.splitIndex", "true")
        self.git("update-index", "--split-index")
        (self.repo / "app.py").write_bytes(b"modified\n")
        (self.repo / "new.py").write_bytes(b"new\n")
        gitdir = self.repo / ".git"
        for shared in gitdir.glob("sharedindex.*"):
            os.utime(shared, (1000000000, 1000000000))

        def snapshot():
            return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in gitdir.glob("*index*")}

        original = snapshot()
        self.assertTrue(any(name.startswith("sharedindex.") for name in original))
        self.assertEqual(self.collect("staged")["changes"], [])
        report = self.collect("all", "--index-path", "app.py")
        changes = report["changes"]
        self.assertEqual(self.git("cat-file", "blob", report["index_entries"][0]["oid"]), "original")
        self.assertEqual([(c["layer"], c["path"]) for c in changes],
                         [("unstaged", "app.py"), ("untracked", "new.py")])
        self.assertEqual(snapshot(), original)

    def test_unrelated_shared_indexes_are_not_copied(self):
        self.commit()
        gitdir = self.repo / ".git"
        (gitdir / "sharedindex.backup").mkdir()
        (gitdir / ("sharedindex." + "a" * 40)).mkdir()
        self.assertEqual(self.collect("staged")["changes"], [])
        self.git("update-index", "--split-index")
        self.assertEqual(self.collect("all")["changes"], [])

    def test_linked_worktree_index(self):
        self.commit()
        linked = self.home / "linked"
        self.git("worktree", "add", "-q", "--detach", str(linked))
        (linked / "app.py").write_bytes(b"staged in linked worktree\n")
        self.git("add", "app.py", cwd=linked)
        os.utime(linked / "app.py", (1000000000, 1000000000))
        index = Path(self.git("rev-parse", "--path-format=absolute", "--git-path", "index", cwd=linked))
        before = index.read_bytes()
        result = self.collect("all", repo=linked)
        self.assertEqual(result["changes"], [{"layer": "staged", "status": "M", "path": "app.py"}])
        self.assertEqual(index.read_bytes(), before)

    def test_temp_directory_inside_repository(self):
        self.commit()
        temp_env = {"TEMP": str(self.repo), "TMP": str(self.repo), "TMPDIR": str(self.repo)}
        self.assertEqual(self.collect("all", **temp_env)["changes"], [])
        result = subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "test_collect_changes.CollectorTests.test_invalid_selection"],
            cwd=Path(__file__).resolve().parent, capture_output=True,
            env={**self.env, **temp_env},
        )
        self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))

    def test_invalid_selection(self):
        self.commit()
        self.collect("branch", error=2)
        self.collect("repository", "--base", "main", error=2)
        self.collect("unstaged", "--head", "HEAD", error=2)
        self.collect("commit", "--head", "missing", error=1)
        self.collect("all", repo=self.home, error=1)
