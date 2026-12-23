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

    def test_links_and_required_resources(self):
        body = (SKILL / "SKILL.md").read_text(encoding="utf-8")
        links = set(re.findall(r"\]\(([^)]+)\)", body))
        required = {"scripts/collect_changes.py", "assets/report-template.md"}
        required.update("references/" + name + ".md" for name in
                        ("architecture", "correctness", "maintainability", "performance",
                         "security", "severity", "testing"))
        self.assertFalse(required - links, required - links)
        for link in links:
            if "://" in link or link.startswith("#"):
                continue
            with self.subTest(link=link):
                path = (SKILL / link.split("#")[0]).resolve()
                self.assertIn(SKILL.resolve(), path.parents)
                self.assertTrue(path.read_text(encoding="utf-8").strip())
