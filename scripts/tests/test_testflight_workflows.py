"""Exercise the delivery workflow shell with no Apple, GitHub or signing access."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
SHA = "a" * 40


def jobs(name):
    return yaml.safe_load((WORKFLOWS / f"{name}.yml").read_text())["jobs"]


def execute(body, event="push", **settings):
    # No external deployment tools are invoked even on failure or fall-through.
    stubs = r"""
python() {
  echo "python $*" >> calls
  case "$*" in
    scripts/source_versions.py*) echo '1.0.0' ;;
    *' --json observe '*) echo '{"triggered":false}'; return "$OBSERVE_RC" ;;
    *) return 99 ;;
  esac
}
gh() {
  echo "gh $*" >> calls
  case "$1" in
    api) echo "$TARGET_REF" ;;
    run) echo "$RUNS" ;;
    workflow) return 0 ;;
  esac
}
git() {
  if [ "$1" = log ]; then echo "$TARGET_REF"; fi
  return 0
}
"""
    env = dict(PATH=os.environ["PATH"], GITHUB_EVENT_NAME=event, GITHUB_OUTPUT="out",
               GITHUB_STEP_SUMMARY="summary", TARGET_REF=SHA, BRANCH_FOR_XC="develop",
               MODE="auto", OBSERVE_RC="0", REPO="fake/repo", VIS_RC="0", RUNS="[]",
               TESTFLIGHT_INTERNAL_GROUPS="Internal", TESTFLIGHT_REQUIRED_TESTERS="test@example.org",
               AUTO_HEAL="true")
    with tempfile.TemporaryDirectory() as temp:
        for name in ("out", "calls"):
            (Path(temp) / name).touch()
        run = subprocess.run(["bash", "-c", stubs + body], cwd=temp, env={**env, **settings},
                             capture_output=True, text=True)
        return run, (Path(temp) / "calls").read_text(), (Path(temp) / "out").read_text()


class TestFlightWorkflows(unittest.TestCase):
    def setUp(self):
        self.jobs = jobs("xcode-cloud-testflight")
        self.dispatch = next(s["run"] for s in self.jobs["xcode-cloud"]["steps"] if s.get("id") == "dispatch")
        self.watchdog = jobs("testflight-health-routine")["health-and-auto-heal"]["steps"][-1]["run"]

    def test_push_uses_only_guarded_observer_even_on_error(self):
        for rc in (0, 1, 5):
            with self.subTest(rc=rc):
                run, calls, out = execute(self.dispatch, OBSERVE_RC=str(rc))
                self.assertIn(f"observe --branch develop --commit-sha {SHA}", calls)
                self.assertIn("--recover-after 600 --timeout 2400", calls)
                self.assertIn("--verify-version 1.0.0 --verify-groups Internal --verify-testers test@example.org", calls)
                self.assertNotIn("bootstrap", calls)
                self.assertNotIn("trigger", calls)
                self.assertIn("need_fastlane_fallback=false", out)
                self.assertNotIn("need_fastlane_fallback=true", out)
                self.assertEqual(run.returncode, rc, run.stderr)
        self.assertIn("github.event_name == 'workflow_dispatch'", self.jobs["fastlane-testflight-push"]["if"])

    def test_manual_direct_and_pinned_builds_preserved(self):
        for settings in ({"MODE": "fastlane_direct"}, {"BRANCH_FOR_XC": SHA}):
            run, calls, out = execute(self.dispatch, "workflow_dispatch", **settings)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("need_fastlane_fallback=true", out)
            self.assertNotIn("observe", calls)

    def test_scheduled_audit_never_dispatches_recovery(self):
        for settings in ({"VIS_RC": "1"}, {"RUNS": '[{"conclusion":"failure"}]'}, {}):
            run, calls, _ = execute(self.watchdog, "schedule", **settings)
            self.assertNotIn("gh workflow run", calls)
            self.assertEqual(run.returncode, 1, run.stderr)

    def test_manual_recovery_respects_active_build(self):
        for active in (False, True):
            runs = '[{"status":"queued"}]' if active else '[]'
            run, calls, _ = execute(self.watchdog, "workflow_dispatch", RUNS=runs)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual("gh workflow run" in calls, not active)

    def test_separate_signoff_does_not_start_second_develop_upload(self):
        distribution = jobs("internal-distribution")
        self.assertIn("github.event_name == 'workflow_dispatch' || github.ref_name == 'main'",
                      distribution["ios-testflight-signoff"]["if"])
        self.assertIn("needs.ios-testflight-signoff.result == 'success'",
                      distribution["ios-testflight-internal"]["if"])

    def test_push_grants_only_read_access_for_the_branch_check(self):
        workflow = yaml.safe_load((WORKFLOWS / "xcode-cloud-testflight.yml").read_text())
        self.assertEqual(workflow["permissions"], {"contents": "read"})
        dispatch = next(s for s in self.jobs["xcode-cloud"]["steps"] if s.get("id") == "dispatch")
        self.assertEqual(dispatch["env"]["GH_TOKEN"], "${{ github.token }}")

    def test_cloud_preflight_warns_on_missing_configuration_without_logging_values(self):
        root = WORKFLOWS.parents[1]
        with tempfile.TemporaryDirectory() as temp:
            ios = Path(temp) / "native-ios"
            app = ios / "RandomTimer"
            app.mkdir(parents=True)
            entitlement = "RandomTimer.entitlements"
            (app / entitlement).write_bytes((root / "native-ios/RandomTimer" / entitlement).read_bytes())
            hook = root / "native-ios/ci_scripts/ci_post_clone.sh"
            env = dict(PATH=os.environ["PATH"], CI_PRIMARY_REPOSITORY_PATH=temp,
                       CI_BRANCH="develop", CI_COMMIT=SHA)
            for configured in (False, True):
                if configured:
                    env.update(POSTHOG_API_KEY="private-marker", GOOGLE_SERVICE_INFO_PLIST="private-marker")
                result = subprocess.run(["bash", str(hook)], env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                output = result.stdout + result.stderr
                self.assertNotIn("private-marker", output)
                for name in ("GoogleService-Info.plist", "POSTHOG_API_KEY"):
                    self.assertEqual(f"warning: {name}" in output, not configured)
