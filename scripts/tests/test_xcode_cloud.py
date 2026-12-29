"""Unit tests for Xcode Cloud + TestFlight automation and ci_scripts."""

from __future__ import annotations

import os
import plistlib
import re
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from scripts.asc import xcode_cloud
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
PUSH_SHA = "ab" * 20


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
        self.push_run: dict[str, Any] = {
            "id": "run-99",
            "attributes": {
                "sourceCommit": {"commitSha": PUSH_SHA},
                "isPullRequestBuild": False,
                "startReason": "GIT_REF_CHANGE",
            },
        }
        self.ref = "refs/heads/develop"
        self.workflow_id = "wf-1"
        self.discovery_calls = 0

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
        if path == "/ciWorkflows/wf-1/buildRuns":
            self.discovery_calls += 1
            if self.discovery_calls == 1:
                return {"data": []}  # Apple may enqueue its run after GitHub Actions starts.
            return {"data": [self.push_run]}
        if path == "/ciBuildRuns/run-99":
            if params and params.get("include") == "sourceBranchOrTag,workflow":
                return {
                    "data": {
                        **self.push_run,
                        "relationships": {
                            "workflow": {"data": {"id": self.workflow_id}},
                            "sourceBranchOrTag": {"data": {"id": "ref-1"}},
                        },
                    },
                    "included": [
                        {"type": "scmGitReferences", "id": "ref-1", "attributes": {"canonicalName": self.ref}}
                    ],
                }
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
                            "expired": False,
                        },
                    }
                ]
            }
        if path == "/builds/build-501/preReleaseVersion":
            return {"data": {"attributes": {"version": "1.3.62"}}}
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
            healthy = {"version": "501", "processingState": "VALID", "expired": False}
            if self.run_build_in_group:
                return [
                    {"id": "build-459", "attributes": {**healthy, "version": "459"}},
                    {"id": "build-501", "attributes": dict(healthy)},
                ]
            return [{"id": "build-459", "attributes": {**healthy, "version": "459"}}]
        if path == "/betaGroups/grp-1/betaTesters":
            return [{"attributes": {"email": "iganapolsky@gmail.com"}}]
        if path == "/ciProducts":
            return []
        if path == "/scmRepositories":
            if not self.linked:
                return []
            return [
                {
                    "id": "repo-1",
                    "type": "scmRepositories",
                    "attributes": {"ownerName": "IgorGanapolsky", "repositoryName": "Random-Timer"},
                }
            ]
        if path == "/ciProducts/prod-1/workflows":
            if not self.existing_workflow:
                return []
            actions = (
                [
                    {
                        "actionType": "ARCHIVE",
                        "platform": "IOS",
                        "scheme": "RandomTimer",
                        "buildDistributionAudience": "INTERNAL_ONLY",
                    }
                ]
                if self.has_post_action
                else [
                    {
                        "actionType": "ARCHIVE",
                        "platform": "IOS",
                        "scheme": "RandomTimer",
                        "buildDistributionAudience": "NONE",
                    }
                ]
            )
            return [
                {
                    "id": "wf-1",
                    "attributes": {
                        "name": DEFAULT_WORKFLOW_NAME,
                        "isEnabled": True,
                        "containerFilePath": "native-ios/RandomTimer.xcodeproj",
                        "actions": actions,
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
    def test_observe_waits_for_apple_push_and_verifies_exact_delivery_without_writes(self) -> None:
        client = FakeASCClient(existing_workflow=True)
        with (
            patch.object(xcode_cloud.ASCClient, "from_env", return_value=client),
            patch.object(xcode_cloud.time, "sleep"),
            patch.object(xcode_cloud, "_emit") as emit,
        ):
            code = xcode_cloud.main([
                "--json", "observe", "--branch", "develop", "--commit-sha", PUSH_SHA,
                "--timeout", "1800", "--verify-version", "1.3.62", "--verify-groups", "Internal Testers",
                "--verify-testers", "iganapolsky@gmail.com",
            ])
        result = emit.call_args.args[0]
        self.assertEqual(code, EXIT_OK, result)
        self.assertEqual(client.discovery_calls, 2)
        self.assertEqual(result["build_run_id"], "run-99")
        self.assertEqual(result["testflight_verification"]["build_id"], "build-501")
        self.assertEqual(client.requests, [])

    def test_observe_rejects_short_inputs_and_missing_or_wrong_versions(self) -> None:
        for sha, version in ((PUSH_SHA[:7], "1.3.62"), (PUSH_SHA, ""), (PUSH_SHA, "1.3.63")):
            with self.subTest(sha=sha, version=version):
                client = FakeASCClient(existing_workflow=True)
                client.discovery_calls = 1
                code, result = xcode_cloud.observe_push(
                    client, branch="develop", commit_sha=sha, verify_marketing_version=version,
                    timeout_seconds=30, poll_interval_seconds=0,
                )
                self.assertEqual(code, EXIT_ERROR)
                if version == "1.3.63":
                    self.assertEqual(result["reason"], "marketing_version_mismatch")
                    self.assertEqual(result["observed_version"], "1.3.62")
                self.assertEqual(client.requests, [])

    def test_observe_times_out_without_creating_a_build(self) -> None:
        client = FakeASCClient(existing_workflow=True)
        code, result = xcode_cloud.observe_push(
            client, branch="develop", commit_sha=PUSH_SHA, verify_marketing_version="1.3.62",
            timeout_seconds=0, poll_interval_seconds=0,
        )
        self.assertEqual(code, EXIT_ERROR)
        self.assertEqual(result["reason"], "matching_push_run_not_found")
        self.assertEqual(client.requests, [])

    def test_observe_never_adopts_a_different_commit_trigger_branch_or_workflow(self) -> None:
        for case in ("short", "other", "missing", "pr", "manual", "tag", "branch", "workflow"):
            with self.subTest(case=case):
                client = FakeASCClient(existing_workflow=True)
                client.discovery_calls = 1
                attrs = client.push_run["attributes"]
                if case in {"short", "other", "missing"}:
                    attrs["sourceCommit"] = {
                        "short": {"commitSha": PUSH_SHA[:7]}, "other": {"commitSha": "c" * 40}, "missing": None
                    }[case]
                elif case == "pr":
                    attrs["isPullRequestBuild"] = True
                elif case == "manual":
                    attrs["startReason"] = "MANUAL"
                elif case == "workflow":
                    client.workflow_id = "wf-unrelated"
                else:
                    client.ref = "refs/tags/develop" if case == "tag" else "refs/heads/main"
                code, _ = xcode_cloud.observe_push(
                    client, branch="develop", commit_sha=PUSH_SHA, verify_marketing_version="1.3.62",
                    timeout_seconds=0, poll_interval_seconds=0,
                )
                self.assertEqual(code, EXIT_ERROR)
                self.assertEqual(client.poll_calls, 0)
                self.assertEqual(client.requests, [])

    def test_observe_fails_closed_when_delivery_is_unproven(self) -> None:
        for options in ({"linked": False}, {"has_post_action": False}, {"run_build_in_group": False}):
            with self.subTest(options=options):
                client = FakeASCClient(existing_workflow=True, **options)
                client.discovery_calls = 1
                code, result = xcode_cloud.observe_push(
                    client, branch="develop", commit_sha=PUSH_SHA, verify_marketing_version="1.3.62",
                    timeout_seconds=30, poll_interval_seconds=0,
                )
                self.assertNotEqual(code, EXIT_OK)
                if "run_build_in_group" in options:
                    self.assertFalse(result["succeeded"])
                    self.assertEqual(result["testflight_verification"]["status"], "NOT_IN_GROUP")
                self.assertEqual(client.requests, [])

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
        self.assertEqual(data["attributes"]["actions"][0]["buildDistributionAudience"], "INTERNAL_ONLY")
        self.assertEqual(data["attributes"]["branchStartCondition"]["source"]["patterns"][0]["pattern"], "develop")
        self.assertEqual(data["relationships"]["repository"]["data"]["type"], "scmRepositories")

    def test_bootstrap_returns_not_linked_when_scm_missing(self) -> None:
        client = FakeASCClient(linked=False)
        code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_SCM_NOT_LINKED)
        self.assertFalse(result["bootstrapped"])
        self.assertIn("appstoreconnect.apple.com/apps/6740000001/ci/workflows", result["setup_url"])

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

    def test_bootstrap_verifies_existing_ready_workflow_without_destructive_patch(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=True)
        code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(result["ready_for_auto_delivery"])
        self.assertEqual(result["action"], "verified")
        self.assertEqual(client.requests, [])

    def test_bootstrap_patches_existing_workflow_missing_audience(self) -> None:
        client = FakeASCClient(linked=True, existing_workflow=True, has_post_action=False)
        code, result = bootstrap_workflow(client)  # type: ignore[arg-type]
        self.assertEqual(code, EXIT_POST_ACTION_REQUIRED)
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
    def test_watch_app_declares_background_modes_under_the_keys_apple_accepts(self) -> None:
        # Apple rejects "audio" in WKBackgroundModes (error 90362), and wrist taps
        # during a workout need it, so it belongs in UIBackgroundModes.
        path = REPO_ROOT / "native-ios/RandomTimerWatch/Info.plist"
        info = plistlib.loads(path.read_bytes())
        self.assertEqual(info["WKBackgroundModes"], ["workout-processing"])
        self.assertEqual(info["UIBackgroundModes"], ["audio"])

    def test_siri_and_shortcuts_texts_never_name_apple(self) -> None:
        # Apple rejects the upload (ITMS-90626) after its pre-upload validation has passed.
        checked = 0
        for source in (REPO_ROOT / "native-ios").rglob("*.swift"):
            code = source.read_text(encoding="utf-8")
            if "import AppIntents" not in code:
                continue
            for line in code[code.index("import AppIntents") :].splitlines():
                if line.lstrip().startswith("//"):
                    continue
                for text in re.findall(r'"([^"]*)"', line):
                    checked += 1
                    self.assertNotIn("apple", text.lower(), f"{source.name}: {text}")
        self.assertGreater(checked, 10)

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
                (ios / "RandomTimerWatch").mkdir(parents=True)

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
                shutil.copy2(
                    REPO_ROOT / "native-ios" / "RandomTimerWatch" / "Info.plist",
                    ios / "RandomTimerWatch" / "Info.plist",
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

    def test_hydrate_gcp_secrets_mints_jwt_writes_plist_injects_posthog_without_leaks(self) -> None:
        import base64
        import importlib.util
        import io
        import json
        import urllib.error

        spec = importlib.util.spec_from_file_location(
            "hydrate_gcp_secrets",
            REPO_ROOT / "native-ios" / "ci_scripts" / "hydrate_gcp_secrets.py",
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertIsNotNone(spec.loader)
        assert spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key_path = root / "test-sa.pem"
            subprocess.run(
                [
                    "openssl",
                    "genpkey",
                    "-algorithm",
                    "RSA",
                    "-pkeyopt",
                    "rsa_keygen_bits:2048",
                    "-out",
                    str(key_path),
                ],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            private_key = key_path.read_text(encoding="utf-8")
            sa = {
                "client_email": "rt-xc-secret-reader@test-proj.iam.gserviceaccount.com",
                "private_key": private_key,
                "project_id": "test-proj",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
            sa_b64 = base64.b64encode(json.dumps(sa).encode("utf-8")).decode("ascii")

            fake_plist = plistlib.dumps(
                {
                    "BUNDLE_ID": "com.igorganapolsky.randomtimer",
                    "GOOGLE_APP_ID": "1:99999:ios:abcdef123456",
                    "API_KEY": "AIzaSySUPER_PRIVATE_KEY_VALUE",
                }
            )
            fake_posthog = "phc_SuperSecretPostHogKey987"
            fake_token = "ya29.super-secret-oauth-token"

            plist_out = root / "RandomTimer" / "GoogleService-Info.plist"
            pbx_out = root / "project.pbxproj"
            shutil.copy2(REPO_ROOT / "native-ios" / "RandomTimer.xcodeproj" / "project.pbxproj", pbx_out)

            class _FakeResponse(io.BytesIO):
                def __enter__(self) -> "_FakeResponse":
                    return self

                def __exit__(self, *_args: object) -> None:
                    self.close()

            seen_urls: list[str] = []

            def fake_urlopen(req: Any, timeout: int = 30) -> _FakeResponse:
                seen_urls.append(req.full_url)
                if req.full_url == "https://oauth2.googleapis.com/token":
                    return _FakeResponse(json.dumps({"access_token": fake_token}).encode("utf-8"))
                if "random-timer-ios-google-service-info-plist" in req.full_url:
                    self.assertEqual(req.headers.get("Authorization"), f"Bearer {fake_token}")
                    return _FakeResponse(
                        json.dumps({"payload": {"data": base64.b64encode(fake_plist).decode("ascii")}}).encode("utf-8")
                    )
                if "random-timer-ios-posthog-api-key" in req.full_url:
                    self.assertEqual(req.headers.get("Authorization"), f"Bearer {fake_token}")
                    return _FakeResponse(
                        json.dumps({"payload": {"data": base64.b64encode(fake_posthog.encode()).decode("ascii")}}).encode("utf-8")
                    )
                raise AssertionError(f"Unexpected URL: {req.full_url}")

            captured = io.StringIO()
            with patch.object(mod.urllib.request, "urlopen", side_effect=fake_urlopen), patch("sys.stdout", captured):
                result = mod.hydrate(
                    plist_path=plist_out,
                    pbxproj_path=pbx_out,
                    env={"GCP_XCODE_CLOUD_SA_JSON_B64": sa_b64},
                )

            self.assertTrue(result["hydrated_plist"])
            self.assertTrue(result["hydrated_posthog"])
            self.assertEqual(result["posthog_entries"], 2)
            self.assertEqual(plist_out.read_bytes(), fake_plist)
            self.assertEqual(stat.S_IMODE(plist_out.stat().st_mode), 0o600)

            pbx_text = pbx_out.read_text(encoding="utf-8")
            self.assertEqual(pbx_text.count(f'POSTHOG_API_KEY = "{fake_posthog}";'), 2)
            self.assertNotIn('POSTHOG_API_KEY = "$(POSTHOG_API_KEY)";', pbx_text)

            # Verify zero secret bytes leaked to stdout
            stdout = captured.getvalue()
            for secret_value in (fake_posthog, fake_token, "AIzaSySUPER_PRIVATE_KEY_VALUE", "1:99999:ios:abcdef123456", private_key[:40]):
                self.assertNotIn(secret_value, stdout)

            # Verify fail-closed on HTTP error without leaking bearer token
            def fake_403(req: Any, timeout: int = 30) -> _FakeResponse:
                if req.full_url == "https://oauth2.googleapis.com/token":
                    return _FakeResponse(json.dumps({"access_token": fake_token}).encode("utf-8"))
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"secret error"))

            with patch.object(mod.urllib.request, "urlopen", side_effect=fake_403):
                with self.assertRaises(SystemExit) as ctx:
                    mod.hydrate(
                        plist_path=root / "missing.plist",
                        pbxproj_path=pbx_out,
                        env={"GCP_XCODE_CLOUD_SA_JSON_B64": sa_b64},
                    )
            self.assertIn("HTTP 403", str(ctx.exception))
            self.assertNotIn(fake_token, str(ctx.exception))



class _RunBuildExpiryClient(FakeASCClient):
    """Exact run build build-501 with configurable expiry on the run read and its group row."""

    run_expired: Any = False
    drop_run_expiry = False
    row_attrs: dict[str, Any] | None = None
    external_group = False

    def get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        payload = super().get(path, params)
        if path == "/ciBuildRuns/run-99/builds":
            self.run_fields = (params or {}).get("fields[builds]", "")
            attrs = payload["data"][0]["attributes"]
            if self.drop_run_expiry:
                attrs.pop("expired", None)
            else:
                attrs["expired"] = self.run_expired
        return payload

    def get_all(self, path: str, *, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        rows = super().get_all(path, params=params)
        if path == "/apps/6740000001/betaGroups" and self.external_group:
            rows[0]["attributes"]["isInternalGroup"] = False
        if path == "/betaGroups/grp-1/builds" and self.row_attrs is not None:
            for row in rows:
                if row["id"] == "build-501":
                    row["attributes"] = dict(self.row_attrs)
        return rows


def _verify_run(client: FakeASCClient) -> tuple[int, dict[str, Any]]:
    with patch.object(xcode_cloud.time, "sleep"):
        return wait_for_build_run(
            client,  # type: ignore[arg-type]
            build_run_id="run-99",
            timeout_seconds=60,
            poll_interval_seconds=0,
            verify_marketing_version="1.3.62",
            verify_groups=["Internal Testers"],
            verify_testers=["iganapolsky@gmail.com"],
        )


class XcodeCloudExpiryTests(unittest.TestCase):
    def _client(self, **overrides: Any) -> _RunBuildExpiryClient:
        client = _RunBuildExpiryClient(linked=True, existing_workflow=True, has_post_action=True)
        for key, value in overrides.items():
            setattr(client, key, value)
        return client

    def test_exact_run_build_valid_unexpired_attached_passes_and_requests_expiry(self) -> None:
        client = self._client()
        code, result = _verify_run(client)
        self.assertEqual(code, EXIT_OK, result)
        self.assertEqual(result["testflight_verification"]["build_id"], "build-501")
        self.assertIn("expired", client.run_fields.split(","))
        self.assertEqual(client.requests, [])

    def test_exact_run_build_expired_is_not_certified(self) -> None:
        client = self._client(run_expired=True)
        code, result = _verify_run(client)
        self.assertEqual(code, EXIT_ERROR)
        verification = result["testflight_verification"]
        self.assertFalse(verification["passed"])
        self.assertEqual(verification["status"], "EXPIRED")
        self.assertEqual(verification["build_id"], "build-501")
        self.assertEqual(client.requests, [])

    def test_exact_run_build_missing_expiry_is_not_certified(self) -> None:
        client = self._client(drop_run_expiry=True)
        code, result = _verify_run(client)
        self.assertEqual(code, EXIT_ERROR)
        self.assertEqual(result["testflight_verification"]["status"], "EXPIRY_UNKNOWN")

    def test_exact_run_build_expired_in_group_row_is_not_masked_by_other_build(self) -> None:
        client = self._client(row_attrs={"version": "501", "processingState": "VALID", "expired": True})
        code, result = _verify_run(client)
        self.assertEqual(code, EXIT_ERROR)
        verification = result["testflight_verification"]
        self.assertEqual(verification["status"], "NOT_INSTALLABLE_IN_GROUP")
        self.assertIn("expired=True", verification["details"])

    def test_exact_run_build_missing_group_row_expiry_is_not_certified(self) -> None:
        client = self._client(row_attrs={"version": "501", "processingState": "VALID"})
        code, result = _verify_run(client)
        self.assertEqual(code, EXIT_ERROR)
        self.assertEqual(result["testflight_verification"]["status"], "NOT_INSTALLABLE_IN_GROUP")

    def test_non_internal_group_is_rejected_without_writes(self) -> None:
        client = self._client(external_group=True)
        code, result = _verify_run(client)
        self.assertEqual(code, EXIT_ERROR)
        self.assertEqual(result["testflight_verification"]["status"], "NOT_INTERNAL_GROUP")
        self.assertEqual(client.requests, [])


if __name__ == "__main__":
    unittest.main()
