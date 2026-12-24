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
        self.next_page = xcode_cloud.APP_STORE_CONNECT_API + "/ciWorkflows/wf-1/buildRuns?cursor=older"
        self.discovery_calls = 0
        self.discovery_pages: list[dict[str, Any]] = []
        self.pending_details = 0
        self.branch_attrs = {
            "name": "develop", "canonicalName": "refs/heads/develop", "kind": "BRANCH", "isDeleted": False,
        }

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
        if path == "/ciWorkflows/wf-1/buildRuns" or path == self.next_page:
            self.discovery_calls += 1
            if self.discovery_pages:
                return self.discovery_pages.pop(0)
            if self.discovery_calls == 1:
                return {"data": []}  # Apple may enqueue its run after GitHub Actions starts.
            return {"data": [self.push_run]}
        if path == "/ciBuildRuns/run-99":
            if params and params.get("include") == "sourceBranchOrTag,workflow":
                if self.pending_details:
                    self.pending_details -= 1
                    return {"data": {"id": "run-99", "attributes": {"executionProgress": "PENDING"}}}
                return {
                    "data": {
                        **self.push_run,
                        "relationships": {
                            "workflow": {"data": {"id": self.workflow_id}},
                            "sourceBranchOrTag": {"data": {"id": "ref-develop"}},
                        },
                    },
                    "included": [
                        {"type": "scmGitReferences", "id": "ref-develop", "attributes": {"canonicalName": self.ref}}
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
            if self.run_build_in_group:
                return [{"id": "build-459"}, {"id": "build-501"}]
            return [{"id": "build-459"}]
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
                    "attributes": self.branch_attrs,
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

    def _recover(self, client, *, head=PUSH_SHA, **env):
        push = {
            "GITHUB_EVENT_NAME": "push", "GITHUB_RUN_ATTEMPT": "1",
            "GITHUB_REPOSITORY": "IgorGanapolsky/Random-Timer",
            "GITHUB_REF": "refs/heads/develop", "GITHUB_SHA": PUSH_SHA,
        }
        now = [0]

        def advance(seconds):
            now[0] += seconds

        with (
            patch.dict(os.environ, {**push, **env}),
            patch.object(xcode_cloud.ASCClient, "from_env", return_value=client),
            patch.object(xcode_cloud.time, "sleep", side_effect=advance),
            patch.object(xcode_cloud.time, "monotonic", side_effect=lambda: now[0]),
            patch.object(subprocess, "check_output", return_value=head) as gh,
            patch.object(xcode_cloud, "_emit") as emit,
        ):
            if isinstance(head, list):
                gh.side_effect = head
            code = xcode_cloud.main([
                "--json", "observe", "--branch", "develop", "--commit-sha", PUSH_SHA,
                "--timeout", "2400", "--recover-after", "600", "--verify-version", "1.3.62",
            ])
        return code, emit.call_args.args[0], gh

    def _missed_push(self):
        client = FakeASCClient(existing_workflow=True)
        client.push_run["attributes"]["startReason"] = "MANUAL"
        client.discovery_pages = [{"data": []}] * 32  # 0 through 600 seconds, then final check
        return client

    def test_recovery_adopts_manual_or_last_moment_start_without_post(self):
        for empty_reads in (0, 31):
            client = self._missed_push()
            client.discovery_pages = client.discovery_pages[:empty_reads]
            code, result, _ = self._recover(client)
            self.assertEqual(code, EXIT_OK, result)
            self.assertFalse(result["triggered"])
            self.assertEqual(client.requests, [])

    def test_recovery_posts_once_after_grace_then_verifies_specific_run(self):
        client = self._missed_push()
        client.pending_details = 2
        code, result, gh = self._recover(client)
        self.assertEqual(code, EXIT_OK, result)
        self.assertTrue(result["triggered"])
        self.assertEqual(result["testflight_verification"]["build_id"], "build-501")
        self.assertEqual(client.discovery_calls, 32)
        self.assertIn("repos/IgorGanapolsky/Random-Timer/git/ref/heads/develop", gh.call_args.args[0])
        self.assertEqual(len(client.requests), 1)
        method, path, payload = client.requests[0]
        self.assertEqual((method, path), ("POST", "/ciBuildRuns"))
        rel = payload["data"]["relationships"]
        self.assertEqual(rel["sourceBranchOrTag"]["data"]["id"], "ref-develop")
        self.assertEqual(rel["workflow"]["data"]["id"], "wf-1")

    def test_recovery_scans_past_other_completed_commits_before_creating(self):
        client = self._missed_push()
        other = {"id": "older", "attributes": {
            "executionProgress": "COMPLETE", "sourceCommit": {"commitSha": "e" * 40},
        }}
        client.discovery_pages[-1] = {"data": [other], "links": {"next": client.next_page}}
        code, result, _ = self._recover(client)
        self.assertEqual(code, EXIT_OK, result)
        self.assertFalse(result["triggered"])
        self.assertEqual(client.requests, [])

    def test_invalid_recovery_scope_or_grace_fails_before_request(self):
        for branch, grace in (("main", 600), ("develop", 0), ("develop", 1800)):
            client = FakeASCClient(existing_workflow=True)
            code, _ = xcode_cloud.observe_push(
                client, branch=branch, commit_sha=PUSH_SHA, verify_marketing_version="1.3.62", recover_after=grace,
            )
            self.assertEqual(code, EXIT_ERROR)
            self.assertEqual(client.discovery_calls, 0)
            self.assertEqual(client.requests, [])

    def test_recovery_requires_original_push_context_and_live_head(self):
        for key, value in (
            ("GITHUB_EVENT_NAME", "workflow_dispatch"), ("GITHUB_RUN_ATTEMPT", "2"),
            ("GITHUB_REPOSITORY", "fork/Random-Timer"), ("GITHUB_REF", "refs/tags/develop"),
            ("GITHUB_SHA", "b" * 40), ("head", "c" * 40), ("head", [PUSH_SHA, "e" * 40]),
        ):
            with self.subTest(key=key):
                client = self._missed_push()
                code, _, _ = self._recover(client, **{key: value})
                self.assertEqual(code, EXIT_ERROR)
                self.assertEqual(client.requests, [])

    def test_recovery_blocks_ambiguous_or_busy_apple_state_and_tags(self):
        for case in ("tag", "deleted", "active", "unknown", "malformed", "pr", "wrong_workflow", "wrong_branch"):
            with self.subTest(case=case):
                client = self._missed_push()
                run = client.push_run
                if case == "tag":
                    client.branch_attrs["canonicalName"] = "refs/tags/develop"
                elif case == "deleted":
                    client.branch_attrs["isDeleted"] = True
                elif case == "malformed":
                    client.discovery_pages[-1] = {}
                else:
                    if case == "active":
                        run["attributes"].update(executionProgress="RUNNING", sourceCommit={"commitSha": "c" * 40})
                    elif case == "unknown":
                        run["attributes"]["sourceCommit"] = None
                    elif case == "pr":
                        run["attributes"]["isPullRequestBuild"] = True
                    elif case == "wrong_workflow":
                        client.workflow_id = "other"
                    else:
                        client.ref = "refs/heads/main"
                    client.discovery_pages[-1] = {"data": [run]}
                code, _, _ = self._recover(client)
                self.assertEqual(code, EXIT_ERROR)
                self.assertEqual(client.requests, [])

    def test_recovery_hides_gh_failures_and_does_not_trigger(self):
        client = self._missed_push()
        failure = subprocess.CalledProcessError(1, "redaction-probe", stderr=b"redaction-probe")
        code, result, gh = self._recover(client, head=[failure])
        self.assertEqual(code, EXIT_ERROR)
        self.assertEqual(result, {"error": "github_develop_head_unavailable"})
        self.assertEqual(gh.call_args.kwargs["stderr"], subprocess.DEVNULL)
        self.assertEqual(client.requests, [])

    def test_recovery_never_retries_an_uncertain_post_or_verifies_wrong_run(self):
        for case in ("timeout", "workflow", "branch", "sha", "pr", "stuck_queue"):
            with self.subTest(case=case):
                client = self._missed_push()
                if case == "stuck_queue":
                    client.pending_details = 100
                elif case == "workflow":
                    client.workflow_id = "other"
                elif case == "branch":
                    client.ref = "refs/heads/main"
                elif case == "sha":
                    client.push_run["attributes"]["sourceCommit"] = {"commitSha": "d" * 40}
                elif case == "pr":
                    client.push_run["attributes"]["isPullRequestBuild"] = True
                with patch.object(client, "request", wraps=client.request) as post:
                    if case == "timeout":
                        post.side_effect = TimeoutError()
                    code, _, _ = self._recover(client)
                self.assertEqual(code, EXIT_ERROR)
                self.assertEqual(post.call_count, 1)
                self.assertEqual(client.poll_calls, 0)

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
