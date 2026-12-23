"""Unit tests for Xcode Cloud + TestFlight automation and ci_scripts."""

from __future__ import annotations

import os
import plistlib
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.asc.xcode_cloud import (
    DEFAULT_WORKFLOW_NAME,
    EXIT_ERROR,
    EXIT_OK,
    EXIT_POST_ACTION_REQUIRED,
    EXIT_SCM_NOT_LINKED,
    bootstrap_workflow,
    build_workflow_payload,
    inspect_status,
    trigger_build,
    wait_for_build_run,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


class FakeASCClient:
    def __init__(
        self,
        *,
        linked: bool = True,
        existing_workflow: bool = False,
        has_post_action: bool = True,
        run_build_in_group: bool = True,
    ) -> None:
        self.linked = linked
        self.existing_workflow = existing_workflow
        self.has_post_action = has_post_action
        self.run_build_in_group = run_build_in_group
        self.requests: list[tuple[str, str, Any]] = []
        self.poll_calls = 0

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if path == "/apps":
            return {"data": [{"id": "6740000001", "attributes": {"bundleId": "com.igorganapolsky.randomtimer"}}]}
        if path == "/builds":
            return {
                "data": [
                    {
                        "id": "build-459",
                        "attributes": {
                            "version": "459",
                            "processingState": "VALID",
                            "uploadedDate": "2026-12-22T01:00:00Z",
                        },
                        "relationships": {"preReleaseVersion": {"data": {"id": "prv-1"}}},
                    }
                ],
                "included": [
                    {"id": "prv-1", "type": "preReleaseVersions", "attributes": {"version": "1.3.62"}}
                ],
            }
        if path == "/apps/6740000001/ciProduct":
            if not self.linked:
                return {"data": None}
            return {"data": {"id": "prod-1", "type": "ciProducts", "attributes": {"name": "Random Timer"}}}
        if path == "/ciProducts/prod-1/primaryRepositories":
            return {
                "data": [
                    {
                        "id": "repo-1",
                        "type": "scmRepositories",
                        "attributes": {"ownerName": "IgorGanapolsky", "repositoryName": "Random-Timer"},
                    }
                ]
            }
        if path == "/ciProducts/prod-1/buildRuns":
            return {"data": []}
        if path == "/ciBuildRuns/run-99":
            self.poll_calls += 1
            if self.poll_calls == 1:
                return {"data": {"id": "run-99", "attributes": {"number": 501, "executionProgress": "RUNNING"}}}
            return {
                "data": {
                    "id": "run-99",
                    "attributes": {
                        "number": 501,
                        "executionProgress": "COMPLETE",
                        "completionStatus": "SUCCEEDED",
                    },
                }
            }
        if path == "/ciBuildRuns/run-99/builds":
            return {
                "data": [
                    {
                        "id": "build-501",
                        "attributes": {
                            "version": "501",
                            "processingState": "VALID",
                            "uploadedDate": "2026-12-22T02:00:00Z",
                        },
                    }
                ]
            }
        raise AssertionError(f"Unexpected GET {path}")

    def get_all(self, path: str, *, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        if path == "/apps/6740000001/betaGroups":
            return [
                {
                    "id": "grp-1",
                    "attributes": {"name": "Internal Testers", "isInternalGroup": True},
                }
            ]
        if path == "/betaGroups/grp-1/builds":
            if self.run_build_in_group:
                return [{"id": "build-459"}, {"id": "build-501"}]
            return [{"id": "build-459"}]
        if path == "/betaGroups/grp-1/betaTesters":
            return [{"attributes": {"email": "iganapolsky@gmail.com"}}]
        if path == "/ciProducts":
            return []
        if path == "/ciProducts/prod-1/primaryRepositories":
            return self.get(path)["data"]
        if path == "/ciProducts/prod-1/workflows":
            if not self.existing_workflow:
                return []
            post_actions = [{"testFlightInternalTesting": {"betaGroups": ["grp-1"]}}] if self.has_post_action else []
            return [
                {
                    "id": "wf-1",
                    "attributes": {
                        "name": DEFAULT_WORKFLOW_NAME,
                        "isEnabled": True,
                        "containerFilePath": "native-ios/RandomTimer.xcodeproj",
                        "postActions": post_actions,
                    },
                }
            ]
        if path == "/ciXcodeVersions":
            return [
                {"id": "xc-beta", "attributes": {"name": "Xcode 27 Beta", "version": "27.0"}},
                {"id": "xc-latest", "attributes": {"name": "Latest Release (Xcode 26.5)", "version": "26.5"}},
            ]
        if path == "/ciXcodeVersions/xc-latest/macOsVersions":
            return [{"id": "mac-latest", "attributes": {"name": "Latest Release (macOS 26)", "version": "26.0"}}]
        if path == "/scmRepositories/repo-1/gitReferences":
            return [
                {
                    "id": "ref-develop",
                    "attributes": {"name": "develop", "canonicalName": "refs/heads/develop"},
                }
            ]
        raise AssertionError(f"Unexpected GET_ALL {path}")

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.requests.append((method, path, payload))
        if method == "POST" and path == "/ciWorkflows":
            return {"data": {"id": "wf-created", "type": "ciWorkflows", "attributes": {"postActions": []}}}
        if method == "PATCH" and path == "/ciWorkflows/wf-1":
            post_actions = [{"testFlightInternalTesting": {"betaGroups": ["grp-1"]}}] if self.has_post_action else []
            return {"data": {"id": "wf-1", "type": "ciWorkflows", "attributes": {"postActions": post_actions}}}
        if method == "POST" and path == "/ciBuildRuns":
            return {
                "data": {
                    "id": "run-99",
                    "type": "ciBuildRuns",
                    "attributes": {"number": 501, "executionProgress": "PENDING"},
                }
            }
        raise AssertionError(f"Unexpected {method} {path}")


class XcodeCloudTests(unittest.TestCase):
    def test_payload_uses_internal_testing_and_develop_branch(self) -> None:
        payload = build_workflow_payload(
            workflow_name=DEFAULT_WORKFLOW_NAME,
            branch="develop",
            scheme="RandomTimer",
            container_file_path="native-ios/RandomTimer.xcodeproj",
            product_id="prod-1",
            repository_id="repo-1",
            xcode_version_id="xc-1",
            macos_version_id="mac-1",
        )
        data = payload["data"]
        self.assertEqual(data["type"], "ciWorkflows")
        self.assertEqual(data["attributes"]["containerFilePath"], "native-ios/RandomTimer.xcodeproj")
        self.assertEqual(data["attributes"]["actions"][0]["buildDistributionAudience"], "INTERNAL_TESTING")
        self.assertEqual(data["attributes"]["branchStartCondition"]["source"]["patterns"][0]["pattern"], "develop")
        self.assertEqual(data["relationships"]["repository"]["data"]["type"], "scmRepositories")

    def test_bootstrap_returns_not_linked_when_scm_missing(self) -> None:
        client = FakeASCClient(linked=False)
        code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_SCM_NOT_LINKED)
        self.assertFalse(result["bootstrapped"])
        self.assertIn("appstoreconnect.apple.com/apps/6740000001/ci/workflows", result["setup_url"])
        self.assertEqual(result["reason"], "ci_product_not_initialized_in_app_store_connect")
        self.assertIn("native-ios/RandomTimer.xcodeproj", result["instructions"])
        self.assertIn("Cloud > Get Started", result["instructions"])
        self.assertEqual(client.requests, [])

    def test_bootstrap_requires_a_matching_primary_repository(self) -> None:
        other = {"id": "other", "attributes": {"ownerName": "Other", "repositoryName": "Random-Timer"}}
        for repos in ([], [other]):
            with self.subTest(repos=repos):
                client = FakeASCClient(existing_workflow=True)
                original = client.get_all

                def get_all(path: str, **kwargs: Any) -> list[dict[str, Any]]:
                    if path.endswith("/primaryRepositories"):
                        return repos
                    return original(path, **kwargs)

                with patch.object(client, "get_all", side_effect=get_all):
                    code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
                self.assertEqual(code, EXIT_SCM_NOT_LINKED)
                self.assertEqual(result["reason"], "github_repository_not_linked_in_xcode_cloud")
                self.assertIn("IgorGanapolsky/Random-Timer", result["instructions"])
                self.assertFalse(result["status"]["xcode_cloud_ready"])
                self.assertEqual(client.requests, [])

    def test_external_and_unreported_post_actions_do_not_prove_internal_delivery(self) -> None:
        client = FakeASCClient(existing_workflow=True)
        original = client.get_all
        for actions, expected in (
            ([{"testFlightExternalTesting": {"betaGroups": ["other"]}}], "missing"),
            ([{"actionType": "TESTFLIGHT_EXTERNAL_TESTING"}], "missing"),
            (None, "unverified"),
        ):
            with self.subTest(actions=actions):
                def get_all(path: str, **kwargs: Any) -> list[dict[str, Any]]:
                    result = original(path, **kwargs)
                    if path.endswith("/workflows"):
                        attrs = result[0]["attributes"]
                        if actions is None:
                            del attrs["postActions"]
                        else:
                            attrs["postActions"] = actions
                    return result

                with patch.object(client, "get_all", side_effect=get_all):
                    status = inspect_status(client)  # type: ignore[arg-type]
                self.assertFalse(status["xcode_cloud_ready"])
                self.assertEqual(status["reason"], f"testflight_distribution_post_action_{expected}")

    def test_bootstrap_does_not_reuse_a_removed_post_action(self) -> None:
        client = FakeASCClient(existing_workflow=True)
        response = {"data": {"id": "wf-1", "attributes": {"postActions": []}}}
        with patch.object(client, "request", return_value=response):
            code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_POST_ACTION_REQUIRED)
        self.assertFalse(result["ready_for_auto_delivery"])

    def test_bootstrap_creates_workflow_and_requires_post_action(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=False)
        code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_POST_ACTION_REQUIRED)
        self.assertTrue(result["bootstrapped"])
        self.assertFalse(result["has_testflight_post_action"])
        self.assertEqual(result["action"], "created")
        self.assertEqual(result["workflow_id"], "wf-created")
        self.assertEqual(client.requests[0][0], "POST")
        self.assertEqual(client.requests[0][1], "/ciWorkflows")

    def test_bootstrap_updates_existing_workflow_with_post_action_idempotently(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=True)
        code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(result["ready_for_auto_delivery"])
        self.assertEqual(result["action"], "updated")
        self.assertEqual(client.requests[0][0], "PATCH")
        self.assertEqual(client.requests[0][1], "/ciWorkflows/wf-1")

    def test_trigger_and_wait_verifies_exact_run_build(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=True, run_build_in_group=True)
        code, trig = trigger_build(client, branch="develop")  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(trig["triggered"])
        self.assertEqual(trig["build_run_id"], "run-99")

        wait_code, wait_res = wait_for_build_run(
            client,  # type: ignore[arg-type]
            build_run_id="run-99",
            timeout_seconds=60,
            poll_interval_seconds=0,
            verify_marketing_version="1.3.62",
            verify_groups=["Internal Testers"],
            verify_testers=["iganapolsky@gmail.com"],
        )
        self.assertEqual(wait_code, EXIT_OK)
        self.assertTrue(wait_res["succeeded"])
        self.assertEqual(wait_res["testflight_verification"]["build_id"], "build-501")
        self.assertTrue(wait_res["testflight_verification"]["passed"])

    def test_wait_fails_when_only_older_build_is_in_group(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=True, run_build_in_group=False)
        wait_code, wait_res = wait_for_build_run(
            client,  # type: ignore[arg-type]
            build_run_id="run-99",
            timeout_seconds=60,
            poll_interval_seconds=0,
            verify_marketing_version="1.3.62",
            verify_groups=["Internal Testers"],
            verify_testers=["iganapolsky@gmail.com"],
        )
        self.assertEqual(wait_code, EXIT_ERROR)
        self.assertFalse(wait_res["testflight_verification"]["passed"])
        self.assertEqual(wait_res["testflight_verification"]["status"], "NOT_IN_GROUP")

    def test_status_reports_post_action_missing_when_absent(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=False)
        status = inspect_status(client)  # type: ignore[arg-type]
        self.assertFalse(status["xcode_cloud_ready"])
        self.assertEqual(status["reason"], "testflight_distribution_post_action_missing")

    def test_status_reports_ready_when_workflow_and_post_action_exist(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=True)
        status = inspect_status(client)  # type: ignore[arg-type]
        self.assertTrue(status["xcode_cloud_ready"])
        self.assertEqual(status["reason"], "ready")


class CiScriptsTests(unittest.TestCase):
    def test_ci_scripts_exist_are_executable_and_valid_bash(self) -> None:
        ci_dir = REPO_ROOT / "native-ios" / "ci_scripts"
        for name in ("ci_post_clone.sh", "ci_pre_xcodebuild.sh", "ci_post_xcodebuild.sh"):
            script = ci_dir / name
            self.assertTrue(script.is_file(), f"Missing {script}")
            mode = script.stat().st_mode
            self.assertTrue(bool(mode & stat.S_IXUSR), f"{script} must be executable")
            check = subprocess.run(["bash", "-n", str(script)], capture_output=True, text=True)
            self.assertEqual(check.returncode, 0, check.stderr)

    def test_ci_post_clone_is_monotonic_across_base_boundary_and_writes_project_notes(self) -> None:
        def _run_with_build(build_num: str) -> tuple[str, str]:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                ios = root / "native-ios"
                (ios / "ci_scripts").mkdir(parents=True)
                (ios / "RandomTimer.xcodeproj").mkdir(parents=True)
                (ios / "RandomTimer").mkdir(parents=True)
                (ios / "RandomTimerWidget").mkdir(parents=True)

                for name in ("ci_post_clone.sh", "ci_pre_xcodebuild.sh", "ci_post_xcodebuild.sh"):
                    shutil.copy2(REPO_ROOT / "native-ios" / "ci_scripts" / name, ios / "ci_scripts" / name)
                shutil.copy2(
                    REPO_ROOT / "native-ios" / "RandomTimer.xcodeproj" / "project.pbxproj",
                    ios / "RandomTimer.xcodeproj" / "project.pbxproj",
                )
                shutil.copy2(
                    REPO_ROOT / "native-ios" / "RandomTimer" / "RandomTimer.entitlements",
                    ios / "RandomTimer" / "RandomTimer.entitlements",
                )
                shutil.copy2(
                    REPO_ROOT / "native-ios" / "RandomTimer" / "Info.plist",
                    ios / "RandomTimer" / "Info.plist",
                )
                shutil.copy2(
                    REPO_ROOT / "native-ios" / "RandomTimerWidget" / "Info.plist",
                    ios / "RandomTimerWidget" / "Info.plist",
                )

                env = {
                    **os.environ,
                    "CI_PRIMARY_REPOSITORY_PATH": str(root),
                    "CI_BUILD_NUMBER": build_num,
                    "CI_BRANCH": "develop",
                    "CI_COMMIT": "abcdef123456",
                }
                res1 = subprocess.run(
                    ["bash", str(ios / "ci_scripts" / "ci_post_clone.sh")],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res1.returncode, 0, res1.stdout + res1.stderr)
                res2 = subprocess.run(
                    ["bash", str(ios / "ci_scripts" / "ci_pre_xcodebuild.sh")],
                    env=env,
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(res2.returncode, 0, res2.stdout + res2.stderr)

                pbx = (ios / "RandomTimer.xcodeproj" / "project.pbxproj").read_text(encoding="utf-8")
                notes = (ios / "TestFlight" / "WhatToTest.en-US.txt").read_text(encoding="utf-8")
                return pbx, notes

        pbx_499, notes_499 = _run_with_build("499")
        self.assertIn("CURRENT_PROJECT_VERSION = 999;", pbx_499)
        self.assertIn("Xcode Cloud Build #499", notes_499)

        pbx_500, notes_500 = _run_with_build("500")
        self.assertIn("CURRENT_PROJECT_VERSION = 1000;", pbx_500)
        self.assertIn("Xcode Cloud Build #500", notes_500)

    def test_ci_post_clone_rejects_unprovisioned_pcc_entitlement(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ios = root / "native-ios"
            (ios / "ci_scripts").mkdir(parents=True)
            (ios / "RandomTimer.xcodeproj").mkdir(parents=True)
            (ios / "RandomTimer").mkdir(parents=True)
            shutil.copy2(REPO_ROOT / "native-ios" / "ci_scripts" / "ci_post_clone.sh", ios / "ci_scripts" / "ci_post_clone.sh")
            shutil.copy2(
                REPO_ROOT / "native-ios" / "RandomTimer.xcodeproj" / "project.pbxproj",
                ios / "RandomTimer.xcodeproj" / "project.pbxproj",
            )
            (ios / "RandomTimer" / "RandomTimer.entitlements").write_bytes(
                plistlib.dumps(
                    {
                        "com.apple.security.application-groups": ["group.com.iganapolsky.randomtimer"],
                        "com.apple.developer.private-cloud-compute": True,
                    }
                )
            )
            env = {**os.environ, "CI_PRIMARY_REPOSITORY_PATH": str(root)}
            res = subprocess.run(
                ["bash", str(ios / "ci_scripts" / "ci_post_clone.sh")],
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertNotEqual(res.returncode, 0)
            self.assertIn("com.apple.developer.private-cloud-compute", res.stdout + res.stderr)


if __name__ == "__main__":
    unittest.main()
