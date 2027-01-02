"""Contract tests for Linear Code and Linear Reviews repository configuration."""

from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class LinearCodeConfigTest(unittest.TestCase):
    def test_gitattributes_defines_linear_review_groups(self) -> None:
        path = ROOT / ".gitattributes"
        self.assertTrue(path.is_file(), ".gitattributes must exist for Linear Reviews file grouping")
        content = path.read_text(encoding="utf-8")
        for attr in (
            "review-test",
            "review-documentation",
            "review-agent-guidance",
            "review-localization",
            "review-assets",
        ):
            self.assertIn(attr, content)

    def test_review_md_encodes_billing_and_security_guardrails(self) -> None:
        path = ROOT / "REVIEW.md"
        self.assertTrue(path.is_file(), "REVIEW.md must exist for Linear Code and Linear Review")
        content = path.read_text(encoding="utf-8")
        for required in ("ProManager.swift", "ProManager.kt", "test_workflow_security_contracts.py", "AGENT-<n>"):
            self.assertIn(required, content)

    def test_linear_code_repo_skill_exists_with_frontmatter(self) -> None:
        skill = ROOT / ".agents" / "skills" / "linear-code-revenue-sprint" / "SKILL.md"
        self.assertTrue(skill.is_file(), "Linear Code repo skill must exist under .agents/skills/")
        content = skill.read_text(encoding="utf-8")
        self.assertTrue(content.startswith("---\n"))
        self.assertIn("name: linear-code-revenue-sprint", content)
        self.assertIn("description:", content)


if __name__ == "__main__":
    unittest.main()
