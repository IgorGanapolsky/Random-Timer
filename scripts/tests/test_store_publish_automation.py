"""Contract and unit tests for iOS store publish automation."""

from __future__ import annotations

import io
import json
import unittest
from contextlib import redirect_stderr
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[2]

from scripts.asc import asc_set_release_type as set_release_type_mod
from scripts.asc import asc_resolve_watcher_target as watcher_target
from scripts.asc import asc_submit_for_review as submit_mod
from scripts.asc.asc_client import AscClientError


class StorePublishAutomationContracts(unittest.TestCase):
    def test_store_release_watcher_prefers_in_flight_target_resolution(self):
        watcher = (ROOT / ".github/workflows/store-release-watcher.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("asc_resolve_watcher_target.py", watcher)
        self.assertIn("WAITING_FOR_REVIEW", watcher)
        self.assertIn("PENDING_DEVELOPER_RELEASE", watcher)

    def test_store_release_watcher_never_changes_the_app_store_release(self):
        watcher = (ROOT / ".github/workflows/store-release-watcher.yml").read_text(
            encoding="utf-8"
        )
        self.assertNotIn("asc_release_version.py", watcher)
        self.assertNotIn("asc_set_release_type.py", watcher)
        self.assertNotIn("AFTER_APPROVAL", watcher)

    def test_only_the_deliberate_workflow_releases_an_approved_version(self):
        callers = sorted(
            path.name
            for path in (ROOT / ".github/workflows").glob("*.yml")
            if "asc_release_version.py" in path.read_text(encoding="utf-8")
        )
        self.assertEqual(callers, ["ios-release-approved-version.yml"])
        workflow = (
            ROOT / ".github/workflows/ios-release-approved-version.yml"
        ).read_text(encoding="utf-8")
        self.assertIn("workflow_dispatch", workflow)
        self.assertNotIn("schedule:", workflow)
        self.assertIn("environment: production", workflow)

    def test_no_workflow_sets_automatic_release(self):
        for path in (ROOT / ".github/workflows").glob("*.yml"):
            with self.subTest(workflow=path.name):
                self.assertNotIn("AFTER_APPROVAL", path.read_text(encoding="utf-8"))

    def test_production_signoff_cannot_be_waived(self):
        workflow = (ROOT / ".github/workflows/native-release.yml").read_text(encoding="utf-8")
        self.assertNotIn("skip_production_signoff", workflow)
        self.assertNotIn("production-signoff-waive", workflow)
        jobs = yaml.safe_load(workflow)["jobs"]
        self.assertNotIn("if", jobs["require-production-signoff"])
        for name in ("ios-testflight", "android-release"):
            self.assertIn("require-production-signoff", jobs[name]["needs"])
            self.assertIn("needs.require-production-signoff.result == 'success'", jobs[name]["if"])

    def test_no_scheduled_workflow_starts_a_store_release(self):
        release = ("native-release.yml", "play-promote-to-production.yml", "ios-submit-review.yml")
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            source = path.read_text(encoding="utf-8")
            if "schedule:" not in source:
                continue
            for name in release:
                with self.subTest(workflow=path.name, release=name):
                    self.assertNotRegex(source, r"workflow run " + name.replace(".", r"\."))

    def test_submit_workflow_holds_a_version_that_is_already_in_review(self):
        workflow = (ROOT / ".github/workflows/ios-submit-review.yml").read_text(
            encoding="utf-8"
        )
        skip = workflow.index("skipping submit_review.")
        hold = workflow.index("asc_set_release_type.py")
        self.assertLess(hold, skip)
        self.assertIn("--release-type MANUAL", workflow)

    def test_store_release_watcher_skips_premature_release_watch_create(self):
        watcher = (ROOT / ".github/workflows/store-release-watcher.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("skip_create", watcher)
        self.assertIn("workflow_dispatch_input", watcher)
        self.assertIn("Skipping premature release-watch create", watcher)

    def test_store_release_watcher_passes_asc_states_to_hygiene(self):
        watcher = (ROOT / ".github/workflows/store-release-watcher.yml").read_text(
            encoding="utf-8"
        )
        self.assertIn("Collect ASC states for open release-watch issues", watcher)
        self.assertIn("asc_poll_version_state.py", watcher)
        self.assertIn("--asc-states", watcher)

    def test_docs_and_skills_describe_manual_release(self):
        for relative in (
            "docs/AUTONOMOUS_OPERATIONS.md",
            ".claude/skills/asc-after-approval-auto-release/SKILL.md",
            ".claude/skills/store-publish-100-automation/SKILL.md",
        ):
            with self.subTest(path=relative):
                text = (ROOT / relative).read_text(encoding="utf-8")
                self.assertIn("MANUAL", text)
                self.assertIn("Release mandate", text)


class AscWatcherTargetTests(unittest.TestCase):
    def test_prefers_highest_in_flight_over_develop_tip(self):
        versions = [
            {
                "attributes": {
                    "versionString": "1.3.60",
                    "appStoreState": "WAITING_FOR_REVIEW",
                }
            },
            {
                "attributes": {
                    "versionString": "1.3.59",
                    "appStoreState": "IN_REVIEW",
                }
            },
        ]
        result = watcher_target.pick_watcher_target(
            versions=versions, develop_tip="1.3.61"
        )
        self.assertEqual(result["target_version"], "1.3.60")
        self.assertEqual(result["reason"], "in_flight_highest")

    def test_falls_back_to_develop_tip_when_no_in_flight(self):
        versions = [
            {
                "attributes": {
                    "versionString": "1.3.58",
                    "appStoreState": "READY_FOR_SALE",
                }
            }
        ]
        result = watcher_target.pick_watcher_target(
            versions=versions, develop_tip="1.3.61"
        )
        self.assertEqual(result["target_version"], "1.3.61")
        self.assertEqual(result["reason"], "develop_tip_fallback")


def _version(release_type):
    return {
        "data": {
            "id": "ver1",
            "attributes": {"releaseType": release_type, "versionString": "1.3.60"},
        }
    }


class AscSetReleaseTypeTests(unittest.TestCase):
    def test_default_is_manual(self):
        self.assertEqual(set_release_type_mod.DEFAULT_RELEASE_TYPE, "MANUAL")

    def test_already_set_is_idempotent(self):
        client = Mock()
        client.get.return_value = _version("MANUAL")
        payload = set_release_type_mod.apply_release_type(client, version_id="ver1")
        self.assertFalse(payload["changed"])
        client.request.assert_not_called()

    def test_patches_automatic_release_to_manual_and_reads_it_back(self):
        client = Mock()
        client.get.side_effect = [_version("AFTER_APPROVAL"), _version("MANUAL")]
        payload = set_release_type_mod.apply_release_type(client, version_id="ver1")
        self.assertTrue(payload["changed"])
        self.assertEqual(payload["release_type"], "MANUAL")
        client.request.assert_called_once()
        patch_payload = client.request.call_args.kwargs["payload"]
        self.assertEqual(
            patch_payload["data"]["attributes"]["releaseType"], "MANUAL"
        )

    def test_fails_when_the_change_does_not_stick(self):
        client = Mock()
        client.get.return_value = _version("AFTER_APPROVAL")
        with self.assertRaises(AscClientError):
            set_release_type_mod.apply_release_type(client, version_id="ver1")

    def test_main_emits_json_for_version(self):
        client = Mock()
        with patch.object(set_release_type_mod, "ASCClient") as asc_client:
            asc_client.from_env.return_value = client
            with patch.object(set_release_type_mod, "get_app", return_value={"id": "app1"}):
                with patch.object(
                    set_release_type_mod,
                    "find_app_store_version_id",
                    return_value=("ver1", "WAITING_FOR_REVIEW"),
                ):
                    with patch.object(
                        set_release_type_mod,
                        "apply_release_type",
                        return_value={
                            "version_id": "ver1",
                            "prior_release_type": "AFTER_APPROVAL",
                            "release_type": "MANUAL",
                            "changed": True,
                        },
                    ):
                        with patch(
                            "sys.argv",
                            [
                                "asc_set_release_type.py",
                                "--version",
                                "1.3.60",
                                "--json",
                            ],
                        ):
                            buffer = io.StringIO()
                            with redirect_stdout(buffer):
                                code = set_release_type_mod.main()
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue().strip())
        self.assertEqual(payload["version"], "1.3.60")
        self.assertTrue(payload["changed"])


class SubmitHoldsForManualReleaseTests(unittest.TestCase):
    """Submitting must leave the version waiting for a person after approval."""

    def _run_main(self, *, state, apply, argv=("--build-number", "512"), attached="build1"):
        calls = []

        def record(name, result=None):
            def inner(*args, **kwargs):
                calls.append(name)
                return result

            return inner

        def record_apply(client, *, version_id, release_type):
            calls.append(f"release_type:{version_id}:{release_type}")
            return apply()

        def record_build(client, app_id, version, build_number=None):
            calls.append(f"build:{build_number}")
            return "build1"

        loc = {"id": "loc1", "attributes": {"supportUrl": "https://example.com"}}
        stubs = {
            "ASCClient": Mock(),
            "get_app": record("get_app", {"id": "app1"}),
            "verify_app_info": record("verify_app_info", {}),
            "verify_pricing": record("verify_pricing"),
            "find_or_create_app_store_version": record("find", ("ver1", state)),
            "verify_review_detail": record("verify_review_detail"),
            "ensure_background_audio_review_note": record("note"),
            "ensure_tester_unlock_review_note": record("tester_note"),
            "verify_age_rating": record("verify_age_rating"),
            "list_app_store_version_locale_codes": record("codes", ["en-US"]),
            "get_version_localization": record("loc", loc),
            "screenshot_counts": record("counts", {}),
            "verify_screenshots": record("verify_screenshots"),
            "select_valid_build_id": record_build,
            "attached_build_id": record("attached", attached),
            "attach_build": record("attach"),
            "submit_for_review": record("submit"),
            "apply_release_type": record_apply,
        }
        with patch.multiple(submit_mod, **stubs):
            with patch(
                "sys.argv", ["asc_submit_for_review.py", "--version", "1.3.60", *argv]
            ):
                with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                    try:
                        code = submit_mod.main()
                    except SystemExit as exc:
                        code = exc.code
        return code, calls

    def test_sets_manual_release_before_submitting(self):
        code, calls = self._run_main(
            state="PREPARE_FOR_SUBMISSION", apply=lambda: {"changed": True}
        )
        self.assertEqual(code, 0)
        self.assertLess(
            calls.index("release_type:ver1:MANUAL"), calls.index("submit")
        )

    def test_does_not_submit_when_manual_release_cannot_be_set(self):
        def refuse():
            raise AscClientError("refused")

        code, calls = self._run_main(state="PREPARE_FOR_SUBMISSION", apply=refuse)
        self.assertNotEqual(code, 0)
        self.assertNotIn("submit", calls)

    def test_holds_a_version_that_is_already_in_review(self):
        for state in ("WAITING_FOR_REVIEW", "IN_REVIEW"):
            with self.subTest(state=state):
                code, calls = self._run_main(
                    state=state, apply=lambda: {"changed": True}
                )
                self.assertEqual(code, 0)
                self.assertIn("release_type:ver1:MANUAL", calls)
                self.assertNotIn("submit", calls)

    def test_dry_run_changes_nothing(self):
        for state in ("PREPARE_FOR_SUBMISSION", "WAITING_FOR_REVIEW", "IN_REVIEW"):
            with self.subTest(state=state):
                code, calls = self._run_main(
                    state=state,
                    apply=lambda: {"changed": True},
                    argv=("--dry-run",),
                )
                self.assertEqual(code, 0)
                self.assertNotIn("release_type:ver1:MANUAL", calls)
                self.assertNotIn("submit", calls)
                self.assertNotIn("tester_note", calls)

    def test_does_not_submit_without_the_tested_build_number(self):
        code, calls = self._run_main(
            state="PREPARE_FOR_SUBMISSION", apply=lambda: {"changed": True}, argv=()
        )
        self.assertNotEqual(code, 0)
        self.assertNotIn("attach", calls)
        self.assertNotIn("submit", calls)

    def test_submits_the_named_build(self):
        code, calls = self._run_main(
            state="PREPARE_FOR_SUBMISSION", apply=lambda: {"changed": True}
        )
        self.assertEqual(code, 0)
        self.assertIn("build:512", calls)
        self.assertLess(calls.index("attach"), calls.index("submit"))

    def test_recreating_a_submission_refuses_another_attached_build(self):
        argv = ("--build-number", "512", "--attach-subscriptions")
        for attached, submitted in (("build1", True), ("other", False)):
            with self.subTest(attached=attached):
                code, calls = self._run_main(
                    state="WAITING_FOR_REVIEW",
                    apply=lambda: {"changed": True},
                    argv=argv,
                    attached=attached,
                )
                self.assertEqual(code == 0, submitted)
                self.assertEqual("submit" in calls, submitted)


class TestedBuildSelectionTests(unittest.TestCase):
    """The mandate covers one exact build, so a newer upload must not replace it."""

    def _select(self, build_number, *, state="VALID"):
        def build(number, processing):
            return {
                "id": f"id-{number}",
                "attributes": {"version": number, "processingState": processing},
                "relationships": {
                    "preReleaseVersion": {"data": {"type": "preReleaseVersions", "id": "p"}}
                },
            }

        client = Mock()
        client.request.return_value = {
            "data": [build("513", "VALID"), build("512", state)],
            "included": [
                {"type": "preReleaseVersions", "id": "p", "attributes": {"version": "1.3.64"}}
            ],
        }
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return submit_mod.select_valid_build_id(
                client, "app1", "1.3.64", build_number=build_number
            )

    def test_picks_the_named_build_over_a_newer_one(self):
        self.assertEqual(self._select("512"), "id-512")

    def test_stops_when_the_named_build_is_missing_or_not_valid(self):
        with self.assertRaises(SystemExit):
            self._select("400")
        with self.assertRaises(SystemExit):
            self._select("512", state="INVALID")

    def test_release_workflows_name_the_build(self):
        for name, key in (
            ("ios-submit-review.yml", "build_number"),
            ("native-release.yml", "ios_build_number"),
        ):
            with self.subTest(workflow=name):
                source = (ROOT / ".github/workflows" / name).read_text(encoding="utf-8")
                self.assertIn(f"IOS_BUILD_NUMBER: ${{{{ inputs.{key} }}}}", source)
                self.assertIn("build_number=build_number", source)
                self.assertIn('--build-number "$IOS_BUILD_NUMBER"', source)


class PromoteTestedAndroidBuildTests(unittest.TestCase):
    """Google Play gets the uploaded bundle that was tested, after both sign-offs."""

    def _jobs(self):
        return yaml.safe_load(
            (ROOT / ".github/workflows/play-promote-to-production.yml").read_text(encoding="utf-8")
        )["jobs"]

    def _script(self, job):
        return "\n".join(step.get("run", "") for step in self._jobs()[job]["steps"])

    def test_promotion_waits_for_both_signoffs(self):
        jobs = self._jobs()
        proof = self._script("internal-proof")
        self.assertIn("commits/${COMMIT}/status", proof)
        self.assertIn("scripts/internal_signoff_gate.py --platform android", proof)
        self.assertEqual(jobs["production-signoff"]["environment"], "production-signoff")
        self.assertEqual(jobs["production-signoff"]["needs"], ["internal-proof"])
        self.assertEqual(jobs["promote"]["needs"], ["production-signoff"])
        for job in jobs.values():
            self.assertNotIn("if", job)

    def test_promotion_records_the_release_on_the_tested_commit(self):
        jobs = self._jobs()
        self.assertEqual(jobs["record-release"]["needs"], ["promote"])
        script = self._script("record-release")
        self.assertIn('git tag -a "$TAG" "$COMMIT"', script)
        self.assertIn('gh release create "$TAG"', script)
        self.assertNotIn("GITHUB_SHA", script)

    def test_promotion_triggers_the_public_read_back(self):
        source = (ROOT / ".github/workflows/public-store-version-readback.yml").read_text(encoding="utf-8")
        self.assertIn("Play Promote Internal to Production", source)

    def test_promotion_never_builds(self):
        source = (ROOT / ".github/workflows/play-promote-to-production.yml").read_text(encoding="utf-8")
        self.assertNotIn("gradlew", source)

    def test_publish_skill_uses_promotion_for_google_play(self):
        skill = (ROOT / ".claude/skills/store-publish-100-automation/SKILL.md").read_text(encoding="utf-8")
        row = next(line for line in skill.splitlines() if line.startswith("| Google Play production"))
        self.assertIn("play-promote-to-production.yml", row)


if __name__ == "__main__":
    unittest.main()
