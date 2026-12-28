#!/usr/bin/env python3
"""App Store Connect Xcode Cloud + TestFlight automation CLI for Random Timer.

Allows any agent or CI runner with App Store Connect API credentials to:
  - inspect live Xcode Cloud + TestFlight state (`status`)
  - idempotently create/update the automatic TestFlight Xcode Cloud workflow (`bootstrap`)
  - trigger an on-demand Xcode Cloud build on any branch (`trigger`)
  - observe Apple's automatic build of an exact pushed commit (`observe`)
  - wait for build completion and verify Internal TestFlight visibility (`wait`)
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Optional

_ASC_DIR = str(Path(__file__).resolve().parent)
_SCRIPTS_DIR = str(Path(__file__).resolve().parent.parent)
for _p in (_ASC_DIR, _SCRIPTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from asc_client import ASCClient, AscClientError
from ensure_internal_distribution import TestFlightInternalDistributor

DEFAULT_BUNDLE_ID = "com.igorganapolsky.randomtimer"
DEFAULT_REPO_OWNER = "IgorGanapolsky"
DEFAULT_REPO_NAME = "Random-Timer"
DEFAULT_WORKFLOW_NAME = "Random Timer - Auto TestFlight (develop)"
DEFAULT_CONTAINER_PATH = "native-ios/RandomTimer.xcodeproj"
DEFAULT_SCHEME = "RandomTimer"
DEFAULT_BRANCH = "develop"
DEFAULT_INTERNAL_GROUP = "Internal Testers"
DEFAULT_REQUIRED_TESTER = "iganapolsky@gmail.com"

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_SCM_NOT_LINKED = 3
EXIT_POST_ACTION_REQUIRED = 4


def _extract_diagnostic_log_lines(download_url: str, *, max_lines: int = 30) -> list[str]:
    if not download_url.startswith("https://"):
        return []
    try:
        with urllib.request.urlopen(download_url, timeout=20) as resp:
            raw = resp.read(20 * 1024 * 1024)
    except (urllib.error.URLError, TimeoutError, OSError):
        return []

    pattern = re.compile(r"(\[xcode-cloud\]|Crashlytics|Bundled GoogleService-Info\.plist|GoogleService-Info\.plist not present|error:|ERROR:)")
    matches: list[str] = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            for name in sorted(zf.namelist()):
                if not name.endswith((".log", ".txt")):
                    continue
                with zf.open(name) as fh:
                    text = fh.read(5 * 1024 * 1024).decode("utf-8", errors="replace")
                for line in text.splitlines():
                    if pattern.search(line):
                        matches.append(line.strip()[:240])
                        if len(matches) >= max_lines:
                            return matches
    except (zipfile.BadZipFile, OSError, KeyError):
        return []
    return matches


def _fetch_run_diagnostics(client: ASCClient, build_run_id: str) -> dict[str, Any]:
    """Fetch non-secret action statuses, ciIssues, and filtered log excerpts for a build run."""
    actions_summary: list[dict[str, Any]] = []
    try:
        actions = client.get(f"/ciBuildRuns/{build_run_id}/actions", params={"limit": 10}).get("data", [])
    except (AscClientError, AssertionError, KeyError, TypeError):
        return {}

    for act in actions:
        act_id = str(act.get("id") or "")
        attrs = act.get("attributes") or {}
        entry: dict[str, Any] = {
            "id": act_id,
            "name": attrs.get("name"),
            "action_type": attrs.get("actionType"),
            "execution_progress": attrs.get("executionProgress"),
            "completion_status": attrs.get("completionStatus"),
            "issue_counts": attrs.get("issueCounts"),
            "issues": [],
            "log_highlights": [],
        }
        if act_id:
            try:
                issues = client.get(f"/ciBuildActions/{act_id}/issues", params={"limit": 20}).get("data", [])
                for iss in issues:
                    ia = iss.get("attributes") or {}
                    entry["issues"].append(
                        {
                            "issue_type": ia.get("issueType"),
                            "category": ia.get("category"),
                            "message": str(ia.get("message") or "")[:300],
                        }
                    )
            except (AscClientError, AssertionError, KeyError, TypeError):
                pass
            try:
                artifacts = client.get(f"/ciBuildActions/{act_id}/artifacts", params={"limit": 20}).get("data", [])
                for art in artifacts:
                    aa = art.get("attributes") or {}
                    if aa.get("fileType") == "LOG_BUNDLE" and aa.get("downloadUrl"):
                        entry["log_highlights"] = _extract_diagnostic_log_lines(str(aa["downloadUrl"]))
                        break
            except (AscClientError, AssertionError, KeyError, TypeError):
                pass
        actions_summary.append(entry)

    return {"build_run_id": build_run_id, "actions": actions_summary}


def _workflow_has_testflight_delivery(workflow_attrs: dict[str, Any]) -> bool:
    """Return True when the Xcode Cloud workflow delivers iOS archives to TestFlight.

    Apple's public App Store Connect REST API does not include UI-configured
    ``postActions`` on ``CiWorkflow.Attributes``. Instead, TestFlight-eligible
    workflows expose an iOS ``ARCHIVE`` action whose ``buildDistributionAudience``
    is ``INTERNAL_ONLY`` or ``APP_STORE_ELIGIBLE`` (and we also accept explicit
    ``postActions`` if Apple exposes them).
    """
    post_actions = workflow_attrs.get("postActions")
    if isinstance(post_actions, list):
        for post_action in post_actions:
            if not isinstance(post_action, dict):
                continue
            if post_action.get("testFlightInternalTesting") or post_action.get("testFlightExternalTesting"):
                return True
            action_type = str(post_action.get("actionType") or post_action.get("type") or "").upper()
            if "TESTFLIGHT" in action_type:
                return True

    actions = workflow_attrs.get("actions")
    if isinstance(actions, list):
        for action in actions:
            if not isinstance(action, dict):
                continue
            action_type = str(action.get("actionType") or "").upper()
            platform = str(action.get("platform") or "").upper()
            audience = str(action.get("buildDistributionAudience") or "").upper()
            if action_type == "ARCHIVE" and platform == "IOS" and audience in {"INTERNAL_ONLY", "APP_STORE_ELIGIBLE"}:
                return True
    return False


def _get_app(client: ASCClient, bundle_id: str) -> dict[str, Any]:
    apps = client.get("/apps", params={"filter[bundleId]": bundle_id}).get("data", [])
    if not apps:
        raise RuntimeError(f"No App Store Connect app found for bundleId={bundle_id}")
    return apps[0]


def _get_ci_product_for_app(client: ASCClient, app_id: str) -> Optional[dict[str, Any]]:
    try:
        resp = client.get(f"/apps/{app_id}/ciProduct")
        data = resp.get("data")
        if isinstance(data, dict) and data.get("id"):
            return data
    except AscClientError as exc:
        if "HTTP 404" not in str(exc):
            raise

    products = client.get_all(
        "/ciProducts",
        params={"filter[app]": app_id, "limit": 50},
    )
    return products[0] if products else None


def _find_scm_repository(
    client: ASCClient,
    *,
    owner: str,
    repo_name: str,
    ci_product_id: Optional[str] = None,
) -> Optional[dict[str, Any]]:
    if ci_product_id:
        try:
            primary = client.get(f"/ciProducts/{ci_product_id}/primaryRepositories").get("data", [])
            for item in primary:
                attrs = item.get("attributes") or {}
                if (
                    str(attrs.get("ownerName") or "").lower() == owner.lower()
                    and str(attrs.get("repositoryName") or "").lower() == repo_name.lower()
                ):
                    return item
            if primary:
                return primary[0]
        except AscClientError:
            pass

    repos = client.get_all("/scmRepositories", params={"limit": 200})
    for item in repos:
        attrs = item.get("attributes") or {}
        if (
            str(attrs.get("ownerName") or "").lower() == owner.lower()
            and str(attrs.get("repositoryName") or "").lower() == repo_name.lower()
        ):
            return item
    return None


def _select_xcode_and_macos(client: ASCClient) -> tuple[dict[str, Any], dict[str, Any]]:
    xcode_versions = client.get_all("/ciXcodeVersions", params={"limit": 50})
    if not xcode_versions:
        raise RuntimeError("No ciXcodeVersions returned by App Store Connect")

    def _xcode_rank(item: dict[str, Any]) -> tuple[int, str]:
        attrs = item.get("attributes") or {}
        name = str(attrs.get("name") or "")
        version = str(attrs.get("version") or "")
        lower = name.lower()
        if "latest release" in lower:
            return (3, version)
        if "beta" not in lower and "rc" not in lower:
            return (2, version)
        return (1, version)

    xcode = max(xcode_versions, key=_xcode_rank)
    macos_versions = client.get_all(f"/ciXcodeVersions/{xcode['id']}/macOsVersions", params={"limit": 50})
    if not macos_versions:
        macos_versions = client.get_all("/ciMacOsVersions", params={"limit": 50})
    if not macos_versions:
        raise RuntimeError(f"No compatible ciMacOsVersions found for Xcode {xcode['id']}")

    def _macos_rank(item: dict[str, Any]) -> tuple[int, str]:
        attrs = item.get("attributes") or {}
        name = str(attrs.get("name") or "")
        version = str(attrs.get("version") or "")
        lower = name.lower()
        if "latest release" in lower:
            return (3, version)
        if "beta" not in lower:
            return (2, version)
        return (1, version)

    macos = max(macos_versions, key=_macos_rank)
    return xcode, macos


def build_workflow_payload(
    *,
    workflow_name: str,
    branch: str,
    scheme: str,
    container_file_path: str,
    product_id: str,
    repository_id: str,
    repository_type: str = "scmRepositories",
    xcode_version_id: str,
    macos_version_id: str,
    workflow_id: Optional[str] = None,
) -> dict[str, Any]:
    """Build an Apple App Store Connect CiWorkflow create/update request payload."""
    attributes: dict[str, Any] = {
        "name": workflow_name,
        "description": (
            f"Auto-build and distribute Random Timer to TestFlight Internal Testers "
            f"whenever {branch} updates or an agent triggers a build."
        ),
        "containerFilePath": container_file_path,
        "isEnabled": True,
        "isLockedForEditing": False,
        "clean": False,
        "branchStartCondition": {
            "source": {
                "isAllMatch": False,
                "patterns": [{"pattern": branch, "isPrefix": False}],
            },
            "filesAndFoldersRule": {
                "mode": "START_IF_ANY_FILE_MATCHES",
                "matchers": [
                    {"directory": "native-ios", "fileExtension": None, "fileName": None},
                    {"directory": "content/pro_audio", "fileExtension": None, "fileName": None},
                ],
            },
            "autoCancel": True,
        },
        "actions": [
            {
                "name": "Archive - iOS TestFlight Internal",
                "actionType": "ARCHIVE",
                "platform": "IOS",
                "scheme": scheme,
                "isRequiredToPass": True,
                "buildDistributionAudience": "INTERNAL_ONLY",
                "testConfiguration": None,
            }
        ],
    }

    relationships: dict[str, Any] = {
        "xcodeVersion": {"data": {"type": "ciXcodeVersions", "id": xcode_version_id}},
        "macOsVersion": {"data": {"type": "ciMacOsVersions", "id": macos_version_id}},
    }

    data: dict[str, Any] = {
        "type": "ciWorkflows",
        "attributes": attributes,
        "relationships": relationships,
    }

    if workflow_id:
        data["id"] = workflow_id
    else:
        relationships["product"] = {"data": {"type": "ciProducts", "id": product_id}}
        relationships["repository"] = {"data": {"type": repository_type, "id": repository_id}}

    return {"data": data}


def inspect_status(
    client: ASCClient,
    *,
    bundle_id: str = DEFAULT_BUNDLE_ID,
    repo_owner: str = DEFAULT_REPO_OWNER,
    repo_name: str = DEFAULT_REPO_NAME,
    workflow_name: str = DEFAULT_WORKFLOW_NAME,
) -> dict[str, Any]:
    app = _get_app(client, bundle_id)
    app_id = str(app["id"])
    setup_url = f"https://appstoreconnect.apple.com/apps/{app_id}/ci/workflows"

    builds_payload = client.get(
        "/builds",
        params={
            "filter[app]": app_id,
            "include": "preReleaseVersion",
            "sort": "-uploadedDate",
            "limit": 5,
            "fields[builds]": "version,processingState,uploadedDate,preReleaseVersion",
            "fields[preReleaseVersions]": "version",
        },
    )
    pre_versions = {
        item["id"]: (item.get("attributes") or {}).get("version")
        for item in builds_payload.get("included", [])
        if item.get("type") == "preReleaseVersions"
    }
    recent_builds = []
    for b in builds_payload.get("data", []):
        attrs = b.get("attributes") or {}
        rel_id = ((b.get("relationships") or {}).get("preReleaseVersion", {}).get("data") or {}).get("id")
        recent_builds.append(
            {
                "id": b.get("id"),
                "marketing_version": pre_versions.get(rel_id),
                "build_number": attrs.get("version"),
                "processing_state": attrs.get("processingState"),
                "uploaded_date": attrs.get("uploadedDate"),
            }
        )

    groups = client.get_all(f"/apps/{app_id}/betaGroups", params={"limit": 50})
    beta_groups = [
        {
            "id": g.get("id"),
            "name": (g.get("attributes") or {}).get("name"),
            "is_internal": bool((g.get("attributes") or {}).get("isInternalGroup")),
        }
        for g in groups
    ]

    ci_product = _get_ci_product_for_app(client, app_id)
    ci_product_id = str(ci_product["id"]) if ci_product else None
    scm_repo = _find_scm_repository(
        client,
        owner=repo_owner,
        repo_name=repo_name,
        ci_product_id=ci_product_id,
    )

    workflows: list[dict[str, Any]] = []
    matching_workflow: Optional[dict[str, Any]] = None
    recent_runs: list[dict[str, Any]] = []

    if ci_product_id:
        raw_workflows = client.get_all(f"/ciProducts/{ci_product_id}/workflows", params={"limit": 50})
        for wf in raw_workflows:
            attrs = wf.get("attributes") or {}
            entry = {
                "id": wf.get("id"),
                "name": attrs.get("name"),
                "is_enabled": bool(attrs.get("isEnabled")),
                "container_file_path": attrs.get("containerFilePath"),
                "has_testflight_post_action": _workflow_has_testflight_delivery(attrs),
            }
            workflows.append(entry)
            if str(attrs.get("name") or "").strip().lower() == workflow_name.strip().lower():
                matching_workflow = entry

        try:
            raw_runs = client.get(
                f"/ciProducts/{ci_product_id}/buildRuns",
                params={"sort": "-number", "limit": 5},
            ).get("data", [])
            for run in raw_runs:
                attrs = run.get("attributes") or {}
                recent_runs.append(
                    {
                        "id": run.get("id"),
                        "number": attrs.get("number"),
                        "execution_progress": attrs.get("executionProgress"),
                        "completion_status": attrs.get("completionStatus"),
                        "created_date": attrs.get("createdDate"),
                    }
                )
        except AscClientError:
            pass

    scm_linked = ci_product is not None and scm_repo is not None
    xcode_cloud_ready = (
        scm_linked
        and matching_workflow is not None
        and bool(matching_workflow.get("is_enabled"))
        and bool(matching_workflow.get("has_testflight_post_action"))
    )

    reason = "ready"
    if not ci_product:
        reason = "ci_product_not_initialized_in_app_store_connect"
    elif not scm_repo:
        reason = "github_repository_not_linked_in_xcode_cloud"
    elif not matching_workflow:
        reason = "workflow_not_created_yet"
    elif not matching_workflow.get("is_enabled"):
        reason = "workflow_disabled"
    elif not matching_workflow.get("has_testflight_post_action"):
        reason = "testflight_distribution_post_action_missing"

    latest_run_diagnostics: dict[str, Any] | None = None
    if recent_runs and recent_runs[0].get("id"):
        diag = _fetch_run_diagnostics(client, str(recent_runs[0]["id"]))
        if diag:
            latest_run_diagnostics = diag

    return {
        "app_id": app_id,
        "bundle_id": bundle_id,
        "setup_url": setup_url,
        "scm_linked": scm_linked,
        "xcode_cloud_ready": xcode_cloud_ready,
        "reason": reason,
        "ci_product": {"id": ci_product_id, "name": (ci_product.get("attributes") or {}).get("name")}
        if ci_product
        else None,
        "scm_repository": {
            "id": scm_repo.get("id"),
            "type": scm_repo.get("type", "scmRepositories"),
            "owner": (scm_repo.get("attributes") or {}).get("ownerName"),
            "name": (scm_repo.get("attributes") or {}).get("repositoryName"),
        }
        if scm_repo
        else None,
        "workflows": workflows,
        "matching_workflow": matching_workflow,
        "recent_build_runs": recent_runs,
        "latest_run_diagnostics": latest_run_diagnostics,
        "beta_groups": beta_groups,
        "recent_testflight_builds": recent_builds,
    }


def bootstrap_workflow(
    client: ASCClient,
    *,
    bundle_id: str = DEFAULT_BUNDLE_ID,
    repo_owner: str = DEFAULT_REPO_OWNER,
    repo_name: str = DEFAULT_REPO_NAME,
    workflow_name: str = DEFAULT_WORKFLOW_NAME,
    branch: str = DEFAULT_BRANCH,
    scheme: str = DEFAULT_SCHEME,
    container_file_path: str = DEFAULT_CONTAINER_PATH,
) -> tuple[int, dict[str, Any]]:
    status = inspect_status(
        client,
        bundle_id=bundle_id,
        repo_owner=repo_owner,
        repo_name=repo_name,
        workflow_name=workflow_name,
    )
    if not status["scm_linked"]:
        return (
            EXIT_SCM_NOT_LINKED,
            {
                "action": "bootstrap",
                "bootstrapped": False,
                "reason": status["reason"],
                "setup_url": status["setup_url"],
                "instructions": (
                    "Xcode Cloud requires a one-time GitHub App OAuth grant in App Store Connect "
                    f"({status['setup_url']}). Once linked, re-run bootstrap to create the workflow automatically."
                ),
                "status": status,
            },
        )

    ci_product_id = status["ci_product"]["id"]
    repo_id = status["scm_repository"]["id"]
    repo_type = status["scm_repository"]["type"]
    xcode, macos = _select_xcode_and_macos(client)

    existing = status["matching_workflow"]
    if existing:
        if (
            existing.get("is_enabled")
            and existing.get("has_testflight_post_action")
            and str(existing.get("container_file_path") or "") == container_file_path
        ):
            return (
                EXIT_OK,
                {
                    "action": "verified",
                    "bootstrapped": True,
                    "ready_for_auto_delivery": True,
                    "has_testflight_post_action": True,
                    "workflow_id": existing.get("id"),
                    "workflow_name": workflow_name,
                    "branch": branch,
                    "xcode_version": (xcode.get("attributes") or {}).get("name"),
                    "macos_version": (macos.get("attributes") or {}).get("name"),
                    "setup_url": status["setup_url"],
                    "instructions": "",
                },
            )
        payload = build_workflow_payload(
            workflow_name=workflow_name,
            branch=branch,
            scheme=scheme,
            container_file_path=container_file_path,
            product_id=ci_product_id,
            repository_id=repo_id,
            repository_type=repo_type,
            xcode_version_id=str(xcode["id"]),
            macos_version_id=str(macos["id"]),
            workflow_id=str(existing["id"]),
        )
        updated = client.request("PATCH", f"/ciWorkflows/{existing['id']}", payload=payload)
        wf_data = updated.get("data") or existing
        wf_attrs = wf_data.get("attributes") or {}
        has_tf_post_action = bool(existing.get("has_testflight_post_action")) or _workflow_has_testflight_delivery(wf_attrs)
        return (
            EXIT_OK if has_tf_post_action else EXIT_POST_ACTION_REQUIRED,
            {
                "action": "updated",
                "bootstrapped": True,
                "ready_for_auto_delivery": has_tf_post_action,
                "has_testflight_post_action": has_tf_post_action,
                "workflow_id": wf_data.get("id"),
                "workflow_name": workflow_name,
                "branch": branch,
                "xcode_version": (xcode.get("attributes") or {}).get("name"),
                "macos_version": (macos.get("attributes") or {}).get("name"),
                "setup_url": status["setup_url"],
                "instructions": ""
                if has_tf_post_action
                else (
                    "Add a 'TestFlight Internal Testing' post-action to this workflow in App Store Connect "
                    f"({status['setup_url']}) so Xcode Cloud delivers archives directly to Internal Testers."
                ),
            },
        )

    payload = build_workflow_payload(
        workflow_name=workflow_name,
        branch=branch,
        scheme=scheme,
        container_file_path=container_file_path,
        product_id=ci_product_id,
        repository_id=repo_id,
        repository_type=repo_type,
        xcode_version_id=str(xcode["id"]),
        macos_version_id=str(macos["id"]),
    )
    created = client.request("POST", "/ciWorkflows", payload=payload)
    wf_data = created.get("data") or {}
    has_tf_post_action = _workflow_has_testflight_delivery(wf_data.get("attributes") or {})
    return (
        EXIT_OK if has_tf_post_action else EXIT_POST_ACTION_REQUIRED,
        {
            "action": "created",
            "bootstrapped": True,
            "ready_for_auto_delivery": has_tf_post_action,
            "has_testflight_post_action": has_tf_post_action,
            "workflow_id": wf_data.get("id"),
            "workflow_name": workflow_name,
            "branch": branch,
            "xcode_version": (xcode.get("attributes") or {}).get("name"),
            "macos_version": (macos.get("attributes") or {}).get("name"),
            "setup_url": status["setup_url"],
            "instructions": ""
            if has_tf_post_action
            else (
                "Workflow created. Apple's public ASC API does not create TestFlight post-actions; "
                f"add 'TestFlight Internal Testing' post-action once in {status['setup_url']}. "
                "Until then, auto mode uses direct Fastlane TestFlight push."
            ),
        },
    )


def _find_git_reference_id(client: ASCClient, repo_id: str, branch: str) -> Optional[str]:
    refs = client.get_all(f"/scmRepositories/{repo_id}/gitReferences", params={"limit": 200})
    target = branch.strip()
    for ref in refs:
        attrs = ref.get("attributes") or {}
        if str(attrs.get("name") or "") == target or str(attrs.get("canonicalName") or "") == f"refs/heads/{target}":
            return str(ref["id"])
    return None


def trigger_build(
    client: ASCClient,
    *,
    bundle_id: str = DEFAULT_BUNDLE_ID,
    repo_owner: str = DEFAULT_REPO_OWNER,
    repo_name: str = DEFAULT_REPO_NAME,
    workflow_name: str = DEFAULT_WORKFLOW_NAME,
    workflow_id: Optional[str] = None,
    branch: str = DEFAULT_BRANCH,
    clean: bool = False,
) -> tuple[int, dict[str, Any]]:
    status = inspect_status(
        client,
        bundle_id=bundle_id,
        repo_owner=repo_owner,
        repo_name=repo_name,
        workflow_name=workflow_name,
    )
    if not status["scm_linked"]:
        return (
            EXIT_SCM_NOT_LINKED,
            {
                "action": "trigger",
                "triggered": False,
                "reason": status["reason"],
                "setup_url": status["setup_url"],
            },
        )

    resolved_wf_id = workflow_id
    if not resolved_wf_id:
        match = status["matching_workflow"] or (status["workflows"][0] if status["workflows"] else None)
        if not match:
            return (
                EXIT_ERROR,
                {
                    "action": "trigger",
                    "triggered": False,
                    "reason": "no_xcode_cloud_workflow_found",
                    "setup_url": status["setup_url"],
                },
            )
        resolved_wf_id = str(match["id"])

    relationships: dict[str, Any] = {
        "workflow": {"data": {"type": "ciWorkflows", "id": resolved_wf_id}},
    }

    repo_id = status["scm_repository"]["id"]
    git_ref_id = _find_git_reference_id(client, repo_id, branch)
    if git_ref_id:
        relationships["sourceBranchOrTag"] = {
            "data": {"type": "scmGitReferences", "id": git_ref_id}
        }

    payload: dict[str, Any] = {
        "data": {
            "type": "ciBuildRuns",
            "attributes": {"clean": clean},
            "relationships": relationships,
        }
    }
    created = client.request("POST", "/ciBuildRuns", payload=payload)
    run_data = created.get("data") or {}
    attrs = run_data.get("attributes") or {}
    return (
        EXIT_OK,
        {
            "action": "triggered",
            "triggered": True,
            "build_run_id": run_data.get("id"),
            "build_number": attrs.get("number"),
            "execution_progress": attrs.get("executionProgress"),
            "workflow_id": resolved_wf_id,
            "branch": branch,
            "setup_url": status["setup_url"],
        },
    )


def _verify_specific_run_build(
    client: ASCClient,
    *,
    build_run_id: str,
    groups: list[str],
    required_testers: list[str],
    deadline: float,
    poll_interval_seconds: int,
) -> dict[str, Any]:
    """Wait for the exact build uploaded by this Xcode Cloud run to become VALID and visible."""
    distributor = TestFlightInternalDistributor(client=client)
    app_id = distributor._get_app_id()
    app_groups = distributor._groups_for_app(app_id)

    valid_since: Optional[float] = None
    while True:
        builds = client.get(
            f"/ciBuildRuns/{build_run_id}/builds",
            params={"limit": 10, "fields[builds]": "version,processingState,uploadedDate,expired"},
        ).get("data", [])

        if builds:
            build = builds[0]
            build_id = str(build["id"])
            attrs = build.get("attributes") or {}
            build_number = str(attrs.get("version", "?"))
            processing_state = str(attrs.get("processingState") or "UNKNOWN")

            if processing_state == "INVALID":
                return {
                    "passed": False,
                    "status": "INVALID",
                    "build_id": build_id,
                    "build_number": build_number,
                    "details": f"Build {build_number} ({build_id}) from Xcode Cloud run {build_run_id} is INVALID.",
                }

            if processing_state == "VALID":
                # processingState stays VALID after Apple expires a build, so require expired is False
                # on this exact run build. Expiry never clears, so do not poll.
                expired = attrs.get("expired")
                if expired is not False:
                    reason = (
                        "is EXPIRED (expired=true)"
                        if expired is True
                        else f"did not report its expiry state (expired={expired!r})"
                    )
                    return {
                        "passed": False,
                        "status": "EXPIRED" if expired is True else "EXPIRY_UNKNOWN",
                        "build_id": build_id,
                        "build_number": build_number,
                        "details": (
                            f"Xcode Cloud build {build_number} ({build_id}) from run {build_run_id} is VALID but "
                            f"{reason}; refusing to certify it as installable."
                        ),
                    }
                if valid_since is None:
                    valid_since = time.monotonic()
                missing_groups: list[str] = []
                missing_testers: list[str] = []
                verified_groups: list[str] = []
                pending_group_name: Optional[str] = None
                for group_name in groups:
                    group = app_groups.get(group_name)
                    if not group:
                        missing_groups.append(group_name)
                        continue
                    group_id = str(group["id"])
                    if not bool((group.get("attributes") or {}).get("isInternalGroup")):
                        return {
                            "passed": False,
                            "status": "NOT_INTERNAL_GROUP",
                            "build_id": build_id,
                            "build_number": build_number,
                            "details": (
                                f"TestFlight group '{group_name}' is not an internal group; refusing to certify "
                                f"Xcode Cloud build {build_number} ({build_id}) for internal testers."
                            ),
                        }
                    group_builds = distributor._group_builds(group_id)
                    if build_id not in {str(row.get("id")) for row in group_builds}:
                        pending_group_name = group_name
                        break
                    # The exact run build ID's own group row must be VALID and expired is False.
                    selected_rows = [row for row in group_builds if str(row.get("id")) == build_id]
                    if not all(
                        (row.get("attributes") or {}).get("processingState") == "VALID"
                        and (row.get("attributes") or {}).get("expired") is False
                        for row in selected_rows
                    ):
                        row_states = ", ".join(
                            "processingState={ps}, expired={ex!r}".format(
                                ps=(row.get("attributes") or {}).get("processingState", "UNKNOWN"),
                                ex=(row.get("attributes") or {}).get("expired"),
                            )
                            for row in selected_rows
                        )
                        return {
                            "passed": False,
                            "status": "NOT_INSTALLABLE_IN_GROUP",
                            "build_id": build_id,
                            "build_number": build_number,
                            "details": (
                                f"Xcode Cloud build {build_number} ({build_id}) is attached to TestFlight group "
                                f"'{group_name}' but its own group row is not an unexpired VALID build "
                                f"({row_states})."
                            ),
                        }
                    testers = distributor._group_tester_emails(group_id)
                    missing = [e for e in required_testers if e.lower() not in testers]
                    if missing:
                        missing_testers.append(f"{group_name}: {', '.join(missing)}")
                    verified_groups.append(group_name)

                if pending_group_name is not None:
                    group_deadline = min(deadline, valid_since + 180)
                    if poll_interval_seconds > 0 and time.monotonic() < group_deadline:
                        time.sleep(poll_interval_seconds)
                        continue
                    return {
                        "passed": False,
                        "status": "NOT_IN_GROUP",
                        "build_id": build_id,
                        "build_number": build_number,
                        "details": (
                            f"Xcode Cloud build {build_number} ({build_id}) is VALID "
                            f"but missing from TestFlight group '{pending_group_name}'."
                        ),
                    }

                if missing_groups:
                    return {
                        "passed": False,
                        "status": "MISSING_GROUP",
                        "build_id": build_id,
                        "build_number": build_number,
                        "details": "Missing TestFlight groups: " + ", ".join(missing_groups),
                    }
                if missing_testers:
                    return {
                        "passed": False,
                        "status": "MISSING_TESTERS",
                        "build_id": build_id,
                        "build_number": build_number,
                        "details": "Missing required testers: " + "; ".join(missing_testers),
                    }
                return {
                    "passed": True,
                    "status": "VISIBLE",
                    "build_id": build_id,
                    "build_number": build_number,
                    "details": (
                        f"Exact Xcode Cloud build {build_number} ({build_id}) from run {build_run_id} "
                        f"is VALID, not expired, and visible in {', '.join(verified_groups)}."
                    ),
                }

        if time.monotonic() >= deadline:
            return {
                "passed": False,
                "status": "TIMEOUT",
                "details": f"Timed out waiting for Xcode Cloud run {build_run_id} build to reach TestFlight VALID state.",
            }
        time.sleep(poll_interval_seconds)


def wait_for_build_run(
    client: ASCClient,
    *,
    build_run_id: str,
    timeout_seconds: int = 1800,
    poll_interval_seconds: int = 20,
    verify_marketing_version: str = "",
    verify_groups: Optional[list[str]] = None,
    verify_testers: Optional[list[str]] = None,
) -> tuple[int, dict[str, Any]]:
    deadline = time.monotonic() + timeout_seconds
    last_attrs: dict[str, Any] = {}

    while True:
        resp = client.get(f"/ciBuildRuns/{build_run_id}")
        data = resp.get("data") or {}
        last_attrs = data.get("attributes") or {}
        progress = str(last_attrs.get("executionProgress") or "UNKNOWN")
        completion = str(last_attrs.get("completionStatus") or "")

        if progress == "COMPLETE":
            succeeded = completion == "SUCCEEDED"
            result: dict[str, Any] = {
                "build_run_id": build_run_id,
                "build_number": last_attrs.get("number"),
                "execution_progress": progress,
                "completion_status": completion,
                "succeeded": succeeded,
            }
            if succeeded and verify_marketing_version:
                result["testflight_verification"] = _verify_specific_run_build(
                    client,
                    build_run_id=build_run_id,
                    groups=verify_groups or [DEFAULT_INTERNAL_GROUP],
                    required_testers=verify_testers or [DEFAULT_REQUIRED_TESTER],
                    deadline=deadline,
                    poll_interval_seconds=poll_interval_seconds,
                )
                if not result["testflight_verification"].get("passed"):
                    return EXIT_ERROR, result
            diag = _fetch_run_diagnostics(client, build_run_id)
            if diag:
                result["diagnostics"] = diag
            return (EXIT_OK if succeeded else EXIT_ERROR), result

        if time.monotonic() >= deadline:
            return (
                EXIT_ERROR,
                {
                    "build_run_id": build_run_id,
                    "execution_progress": progress,
                    "completion_status": completion,
                    "succeeded": False,
                    "reason": "timeout",
                },
            )
        time.sleep(poll_interval_seconds)


def _find_push_run(client: ASCClient, workflow_id: str, branch: str, commit_sha: str) -> Optional[str]:
    """Find the latest native branch build. Manual runs and PRs can share the same SHA."""
    runs = client.get(
        f"/ciWorkflows/{workflow_id}/buildRuns", params={"sort": "-number", "limit": 50}
    )
    for run in runs.get("data", []):
        attrs = run.get("attributes") or {}
        if (
            not run.get("id")
            or attrs.get("startReason") != "GIT_REF_CHANGE"
            or attrs.get("isPullRequestBuild") is not False
            or (attrs.get("sourceCommit") or {}).get("commitSha") != commit_sha
        ):
            continue
        # Relationship links alone do not identify a branch. Request the Git reference.
        detail = client.get(f"/ciBuildRuns/{run['id']}", params={"include": "sourceBranchOrTag,workflow"})
        data = detail.get("data") or {}
        rel = data.get("relationships") or {}
        workflow = (rel.get("workflow") or {}).get("data") or {}
        ref = (rel.get("sourceBranchOrTag") or {}).get("data") or {}
        if data.get("id") != run["id"] or workflow.get("id") != workflow_id or not ref.get("id"):
            continue
        if any(
            item.get("type") == "scmGitReferences"
            and item.get("id") == ref["id"]
            and (item.get("attributes") or {}).get("canonicalName") == f"refs/heads/{branch}"
            for item in detail.get("included") or []
        ):
            return str(run["id"])
    return None


def observe_push(
    client: ASCClient,
    *,
    branch: str,
    commit_sha: str,
    verify_marketing_version: str,
    verify_groups: Optional[list[str]] = None,
    verify_testers: Optional[list[str]] = None,
    timeout_seconds: int = 1800,
    poll_interval_seconds: int = 20,
    bundle_id: str = DEFAULT_BUNDLE_ID,
    repo_owner: str = DEFAULT_REPO_OWNER,
    repo_name: str = DEFAULT_REPO_NAME,
    workflow_name: str = DEFAULT_WORKFLOW_NAME,
) -> tuple[int, dict[str, Any]]:
    """Spend one timeout budget on discovery and TestFlight verification, without creating a build."""
    if not re.fullmatch(r"[a-fA-F0-9]{40}", commit_sha) or not branch.strip() or not verify_marketing_version.strip():
        return EXIT_ERROR, {"reason": "branch_full_commit_sha_and_version_required"}
    deadline = time.monotonic() + timeout_seconds
    status = inspect_status(
        client, bundle_id=bundle_id, repo_owner=repo_owner, repo_name=repo_name, workflow_name=workflow_name
    )
    workflow = status["matching_workflow"] or {}
    if not status["xcode_cloud_ready"] or not workflow.get("id"):
        return EXIT_ERROR, {"reason": status["reason"], "triggered": False}

    result = {
        "action": "observe",
        "triggered": False,
        "workflow_id": workflow["id"],
        "branch": branch,
        "commit_sha": commit_sha.lower(),
    }
    while True:
        run_id = _find_push_run(client, workflow["id"], branch, commit_sha.lower())
        remaining = deadline - time.monotonic()
        if run_id:
            code, verification = wait_for_build_run(
                client,
                build_run_id=run_id,
                timeout_seconds=max(0, int(remaining)),
                poll_interval_seconds=poll_interval_seconds,
                verify_marketing_version=verify_marketing_version,
                verify_groups=verify_groups,
                verify_testers=verify_testers,
            )
            result.update(verification)
            # The command is logged on public runners. Keep tester identities out of its output.
            result.get("testflight_verification", {}).pop("details", None)
            if code != EXIT_OK:
                return code, {**result, "succeeded": False}
            # The build's version field is its build number. Check the marketing version separately.
            build_id = verification["testflight_verification"]["build_id"]
            version = client.get(f"/builds/{build_id}/preReleaseVersion").get("data") or {}
            result["observed_version"] = (version.get("attributes") or {}).get("version")
            if result["observed_version"] != verify_marketing_version:
                return EXIT_ERROR, {**result, "succeeded": False, "reason": "marketing_version_mismatch"}
            return EXIT_OK, result
        if remaining <= 0 or poll_interval_seconds <= 0:
            return EXIT_ERROR, {**result, "reason": "matching_push_run_not_found"}
        time.sleep(min(poll_interval_seconds, remaining))


def _parse_args(argv: Optional[list[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Manage Random Timer Xcode Cloud workflows and TestFlight builds via App Store Connect API."
    )
    parser.add_argument("--bundle-id", default=DEFAULT_BUNDLE_ID)
    parser.add_argument("--repo-owner", default=DEFAULT_REPO_OWNER)
    parser.add_argument("--repo-name", default=DEFAULT_REPO_NAME)
    parser.add_argument("--workflow-name", default=DEFAULT_WORKFLOW_NAME)
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output")

    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status", help="Inspect Xcode Cloud and TestFlight readiness")

    p_boot = sub.add_parser("bootstrap", help="Create or update the automatic TestFlight Xcode Cloud workflow")
    p_boot.add_argument("--branch", default=DEFAULT_BRANCH)
    p_boot.add_argument("--scheme", default=DEFAULT_SCHEME)
    p_boot.add_argument("--container-file-path", default=DEFAULT_CONTAINER_PATH)

    p_trig = sub.add_parser("trigger", help="Trigger an immediate Xcode Cloud build")
    p_trig.add_argument("--branch", default=DEFAULT_BRANCH)
    p_trig.add_argument("--workflow-id", default="")
    p_trig.add_argument("--clean", action="store_true")
    p_trig.add_argument("--wait", action="store_true")
    p_trig.add_argument("--timeout", type=int, default=1800)
    p_trig.add_argument("--verify-version", default="")
    p_trig.add_argument("--verify-groups", default=DEFAULT_INTERNAL_GROUP)
    p_trig.add_argument("--verify-testers", default=DEFAULT_REQUIRED_TESTER)

    p_observe = sub.add_parser("observe", help="Verify the native push build without starting another build")
    p_observe.add_argument("--branch", required=True)
    p_observe.add_argument("--commit-sha", required=True)
    p_observe.add_argument("--timeout", type=int, default=1800)
    p_observe.add_argument("--verify-version", required=True)
    p_observe.add_argument("--verify-groups", default=DEFAULT_INTERNAL_GROUP)
    p_observe.add_argument("--verify-testers", default=DEFAULT_REQUIRED_TESTER)

    p_wait = sub.add_parser("wait", help="Wait for an existing Xcode Cloud build run to complete")
    p_wait.add_argument("--build-run-id", required=True)
    p_wait.add_argument("--timeout", type=int, default=1800)
    p_wait.add_argument("--verify-version", default="")
    p_wait.add_argument("--verify-groups", default=DEFAULT_INTERNAL_GROUP)
    p_wait.add_argument("--verify-testers", default=DEFAULT_REQUIRED_TESTER)

    return parser.parse_args(argv)


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        print(json.dumps(payload, indent=2, sort_keys=True))
    else:
        print(json.dumps(payload, indent=2, sort_keys=True))


def main(argv: Optional[list[str]] = None) -> int:
    args = _parse_args(argv)
    try:
        client = ASCClient.from_env(timeout=30)
        if args.command == "status":
            result = inspect_status(
                client,
                bundle_id=args.bundle_id,
                repo_owner=args.repo_owner,
                repo_name=args.repo_name,
                workflow_name=args.workflow_name,
            )
            _emit(result, args.json)
            return EXIT_OK if result["xcode_cloud_ready"] else EXIT_SCM_NOT_LINKED

        if args.command == "bootstrap":
            code, result = bootstrap_workflow(
                client,
                bundle_id=args.bundle_id,
                repo_owner=args.repo_owner,
                repo_name=args.repo_name,
                workflow_name=args.workflow_name,
                branch=args.branch,
                scheme=args.scheme,
                container_file_path=args.container_file_path,
            )
            _emit(result, args.json)
            return code

        if args.command == "trigger":
            code, result = trigger_build(
                client,
                bundle_id=args.bundle_id,
                repo_owner=args.repo_owner,
                repo_name=args.repo_name,
                workflow_name=args.workflow_name,
                workflow_id=args.workflow_id or None,
                branch=args.branch,
                clean=args.clean,
            )
            if code == EXIT_OK and args.wait and result.get("build_run_id"):
                wait_code, wait_result = wait_for_build_run(
                    client,
                    build_run_id=str(result["build_run_id"]),
                    timeout_seconds=args.timeout,
                    verify_marketing_version=args.verify_version,
                    verify_groups=[g.strip() for g in args.verify_groups.split(",") if g.strip()],
                    verify_testers=[t.strip() for t in args.verify_testers.split(",") if t.strip()],
                )
                result["wait"] = wait_result
                code = wait_code
            _emit(result, args.json)
            return code

        if args.command == "observe":
            code, result = observe_push(
                client,
                bundle_id=args.bundle_id,
                repo_owner=args.repo_owner,
                repo_name=args.repo_name,
                workflow_name=args.workflow_name,
                branch=args.branch,
                commit_sha=args.commit_sha,
                timeout_seconds=args.timeout,
                verify_marketing_version=args.verify_version,
                verify_groups=[g.strip() for g in args.verify_groups.split(",") if g.strip()],
                verify_testers=[t.strip() for t in args.verify_testers.split(",") if t.strip()],
            )
            _emit(result, args.json)
            return code

        if args.command == "wait":
            code, result = wait_for_build_run(
                client,
                build_run_id=args.build_run_id,
                timeout_seconds=args.timeout,
                verify_marketing_version=args.verify_version,
                verify_groups=[g.strip() for g in args.verify_groups.split(",") if g.strip()],
                verify_testers=[t.strip() for t in args.verify_testers.split(",") if t.strip()],
            )
            _emit(result, args.json)
            return code

        return EXIT_ERROR
    except Exception as exc:
        _emit({"error": str(exc)}, args.json)
        return EXIT_ERROR


if __name__ == "__main__":
    raise SystemExit(main())
