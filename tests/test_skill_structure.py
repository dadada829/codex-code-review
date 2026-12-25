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
