"""检查技能入口及运行时需要的资源，无需安装第三方依赖。"""
from pathlib import Path
import re
import unittest


SKILL = Path(__file__).resolve().parents[1] / "code-review"


class SkillStructureTests(unittest.TestCase):
    def test_skill_metadata(self):
        text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        prefix, metadata, body = text.split("---\n", 2)
        self.assertEqual(prefix, "")
        self.assertIn("name: " + SKILL.name, metadata.splitlines())
        self.assertRegex(metadata, r"(?m)^description: \S")
        self.assertTrue(body.strip())

    def test_implicit_dispatch_has_a_joint_review_route(self):
        # 入口要在同一场景里指向两份指南，分别出现在资源清单里还不够。
        text = (SKILL / "SKILL.md").read_text("utf-8")
        targets = {"references/call-chain.md", "references/correctness.md"}
        routes = [row for row in text.splitlines() if row.startswith("|")
                  and targets <= set(re.findall(r"\]\(([^)]+)\)", row))]
        self.assertTrue(routes, "缺少同时检查调用链与取值规则的入口")
        clues = " ".join(row.split("|")[1] for row in routes)
        self.assertRegex(clues, "注册|分发|发现|回调")
        self.assertRegex(clues, "绑定|成员|属性|取值")

    def test_public_examples_and_interrupted_shutdown_route_to_guides(self):
        rows = (SKILL / "SKILL.md").read_text("utf-8").splitlines()
        for guide, trigger in (("correctness", "文档|示例"),
                               ("state-consistency", "超时"), ("state-consistency", "外部取消")):
            with self.subTest(guide=guide, trigger=trigger):
                clues = [row.split("|")[1] for row in rows if row.startswith("|")
                         and f"](references/{guide}.md)" in row]
                self.assertRegex(" ".join(clues), trigger)

    def test_retained_work_routes_to_state_and_performance(self):
        text = (SKILL / "SKILL.md").read_text("utf-8")
        guides = {"references/state-consistency.md", "references/performance.md"}
        clues = [row.split("|")[1] for row in text.splitlines() if row.startswith("|")
                 and guides <= set(re.findall(r"\]\(([^)]+)\)", row))]
        self.assertRegex(" ".join(clues), "任务|回调|上下文", "缺少异步对象存活时间的联合检查入口")

    def test_review_and_standalone_prompt_share_severity_rules(self):
        # 评测任务会复制到独立仓库，审查者可能没有加载 Skill。
        def rules(path):
            rows = re.findall(r"^\| (P[0-3]) \| ([^|\n]+) \|", path.read_text("utf-8"), re.MULTILINE)
            self.assertEqual([level for level, _ in rows], ["P0", "P1", "P2", "P3"], path)
            return dict(rows)

        self.assertEqual(rules(SKILL / "references/severity.md"),
                         rules(SKILL.parent / "code-review-evals/prompt.md"))

    def test_links_and_required_resources(self):
        body = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        links = set(re.findall(r"\]\(([^)]+)\)", body))
        required = {"scripts/collect_changes.py", "assets/report-template.md"}
        required.update("references/" + name + ".md" for name in
                        ("architecture", "call-chain", "correctness", "git-evidence", "git-exceptions", "git-index",
                         "maintainability", "performance", "repository-pages", "security", "severity",
                         "state-consistency", "testing"))
        self.assertFalse(required - links, required - links)
        for doc in SKILL.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", doc.read_text(encoding="utf-8")):
                if "://" in link or link.startswith("#"):
                    continue
                with self.subTest(doc=doc.name, link=link):
                    path = (doc.parent / link.split("#")[0]).resolve()
                    self.assertIn(SKILL.resolve(), path.parents)
                    self.assertTrue(path.read_text(encoding="utf-8").strip())
