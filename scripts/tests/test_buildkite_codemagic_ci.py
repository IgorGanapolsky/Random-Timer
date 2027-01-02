"""Contract tests for Buildkite (mac-local $0) and Codemagic (250 min/mo M2 free tier) configs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Iterator
import unittest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILDKITE_PATH = REPO_ROOT / ".buildkite" / "pipeline.yml"
CODEMAGIC_PATH = REPO_ROOT / "codemagic.yaml"


def iter_buildkite_executable_steps(steps: list[Any]) -> Iterator[dict[str, Any]]:
    """Yield every executable Buildkite step, handling `command`, `commands`, and nested group steps."""
    for step in steps:
        if not isinstance(step, dict):
            continue
        if "command" in step or "commands" in step:
            yield step
        nested = step.get("steps")
        if isinstance(nested, list):
            yield from iter_buildkite_executable_steps(nested)


def workflow_scripts_blob(wf: dict[str, Any]) -> str:
    parts: list[str] = []
    for entry in wf.get("scripts") or []:
        if isinstance(entry, dict):
            parts.append(str(entry.get("script") or ""))
        elif isinstance(entry, str):
            parts.append(entry)
    return "\n".join(parts)


class BuildkiteCodemagicContractTests(unittest.TestCase):
    def test_buildkite_helper_detects_commands_alias_and_nested_group_steps(self) -> None:
        sample = [
            {"label": "top", "command": "echo hi", "agents": {"queue": "mac-local"}},
            {
                "group": "nested",
                "steps": [
                    {"label": "alias", "commands": ["echo a", "echo b"]},
                ],
            },
        ]
        found = list(iter_buildkite_executable_steps(sample))
        self.assertEqual([s["label"] for s in found], ["top", "alias"])

    def test_buildkite_pipeline_pins_every_step_to_self_hosted_mac_local(self) -> None:
        self.assertTrue(BUILDKITE_PATH.is_file(), ".buildkite/pipeline.yml must exist")
        data = yaml.safe_load(BUILDKITE_PATH.read_text(encoding="utf-8"))
        exec_steps = list(iter_buildkite_executable_steps(data.get("steps") or []))
        self.assertGreaterEqual(len(exec_steps), 4)
        keys = {step.get("key") for step in exec_steps}
        self.assertIn("ios-usb-install-iphone", keys)
        self.assertTrue((REPO_ROOT / "scripts" / "shell" / "install-ios-usb.sh").is_file())
        for step in exec_steps:
            agents = step.get("agents") or {}
            self.assertEqual(agents.get("queue"), "mac-local", step.get("label"))
            self.assertEqual(agents.get("os"), "macos", step.get("label"))
            self.assertEqual(agents.get("arch"), "arm64", step.get("label"))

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

    def test_codemagic_ios_fast_verify_actually_runs_unit_tests(self) -> None:
        data = yaml.safe_load(CODEMAGIC_PATH.read_text(encoding="utf-8"))
        blob = workflow_scripts_blob(data["workflows"]["ios-fast-verify"])
        self.assertIn("build-for-testing", blob)
        self.assertIn("test-without-building", blob)
        self.assertIn("-only-testing:RandomTimerTests", blob)

    def test_codemagic_ios_release_requires_signoff_telemetry_and_build_bump(self) -> None:
        data = yaml.safe_load(CODEMAGIC_PATH.read_text(encoding="utf-8"))
        wf = data["workflows"]["ios-release-testflight"]
        asc = (wf.get("publishing") or {}).get("app_store_connect") or {}
        self.assertIs(asc.get("submit_to_testflight"), False)
        self.assertIs(asc.get("submit_to_app_store"), False)
        blob = workflow_scripts_blob(wf)
        self.assertIn("internal-signoff/testflight", blob)
        self.assertIn("GoogleService-Info.plist", blob)
        self.assertIn("POSTHOG_API_KEY", blob)
        self.assertIn("get-latest-testflight-build-number", blob)
        self.assertIn("CURRENT_PROJECT_VERSION", blob)

    def test_codemagic_android_release_requires_signoff_keystore_firebase_and_version_code(self) -> None:
        data = yaml.safe_load(CODEMAGIC_PATH.read_text(encoding="utf-8"))
        wf = data["workflows"]["android-release-play"]
        blob = workflow_scripts_blob(wf)
        self.assertIn("internal-signoff/firebase", blob)
        self.assertIn("ANDROID_KEYSTORE_BASE64", blob)
        self.assertIn("KEYSTORE_PATH=/tmp/release.keystore", blob)
        self.assertIn("native-android/app/google-services.json", blob)
        self.assertIn("POSTHOG_API_KEY", blob)
        self.assertIn("compute_android_release_version_code.py", blob)
        self.assertIn("-PciVersionCode=", blob)


if __name__ == "__main__":
    unittest.main()
