"""Contract tests for Buildkite (mac-local $0) and Codemagic (250 min/mo M2 free tier) configs."""

from __future__ import annotations

from pathlib import Path
import unittest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILDKITE_PATH = REPO_ROOT / ".buildkite" / "pipeline.yml"
CODEMAGIC_PATH = REPO_ROOT / "codemagic.yaml"


class BuildkiteCodemagicContractTests(unittest.TestCase):
    def test_buildkite_pipeline_pins_every_step_to_self_hosted_mac_local(self) -> None:
        self.assertTrue(BUILDKITE_PATH.is_file(), ".buildkite/pipeline.yml must exist")
        data = yaml.safe_load(BUILDKITE_PATH.read_text(encoding="utf-8"))
        steps = data.get("steps") or []
        self.assertGreaterEqual(len(steps), 3)
        for step in steps:
            if not isinstance(step, dict) or "command" not in step:
                continue
            agents = step.get("agents") or {}
            self.assertEqual(agents.get("queue"), "mac-local")
            self.assertEqual(agents.get("os"), "macos")
            self.assertEqual(agents.get("arch"), "arm64")

    def test_codemagic_workflows_enforce_free_tier_m2_budget_guards(self) -> None:
        self.assertTrue(CODEMAGIC_PATH.is_file(), "codemagic.yaml must exist")
        data = yaml.safe_load(CODEMAGIC_PATH.read_text(encoding="utf-8"))
        workflows = data.get("workflows") or {}
        self.assertIn("ios-fast-verify", workflows)
        self.assertIn("ios-release-testflight", workflows)
        self.assertIn("android-release-play", workflows)
        for wf_name, wf in workflows.items():
            self.assertEqual(wf.get("instance_type"), "mac_mini_m2", wf_name)
            self.assertLessEqual(int(wf.get("max_build_duration", 999)), 25, wf_name)
            trig = wf.get("triggering") or {}
            self.assertTrue(trig.get("cancel_previous_builds"), wf_name)
            events = set(trig.get("events") or [])
            self.assertNotIn("push", events, f"{wf_name} must not auto-trigger on every push")
            self.assertNotIn("pull_request", events, f"{wf_name} must not auto-trigger on every PR")


if __name__ == "__main__":
    unittest.main()
