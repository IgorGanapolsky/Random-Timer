#!/usr/bin/env python3
"""App Store Connect Xcode Cloud + TestFlight automation CLI for Random Timer.

Allows any agent or CI runner with App Store Connect API credentials to:
  - inspect live Xcode Cloud + TestFlight state (`status`)
  - idempotently create/update the automatic TestFlight Xcode Cloud workflow (`bootstrap`)
  - trigger an on-demand Xcode Cloud build on any branch (`trigger`)
  - wait for build completion and verify Internal TestFlight visibility (`wait`)
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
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
                "buildDistributionAudience": "INTERNAL_TESTING",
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
    xcode_cloud_ready = scm_linked and matching_workflow is not None and bool(matching_workflow.get("is_enabled"))

    reason = "ready"
    if not ci_product:
        reason = "ci_product_not_initialized_in_app_store_connect"
    elif not scm_repo:
        reason = "github_repository_not_linked_in_xcode_cloud"
    elif not matching_workflow:
        reason = "workflow_not_created_yet"
    elif not matching_workflow.get("is_enabled"):
        reason = "workflow_disabled"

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
        return (
            EXIT_OK,
            {
                "action": "updated",
                "bootstrapped": True,
                "workflow_id": wf_data.get("id"),
                "workflow_name": workflow_name,
                "branch": branch,
                "xcode_version": (xcode.get("attributes") or {}).get("name"),
                "macos_version": (macos.get("attributes") or {}).get("name"),
                "setup_url": status["setup_url"],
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
    return (
        EXIT_OK,
        {
            "action": "created",
            "bootstrapped": True,
            "workflow_id": wf_data.get("id"),
            "workflow_name": workflow_name,
            "branch": branch,
            "xcode_version": (xcode.get("attributes") or {}).get("name"),
            "macos_version": (macos.get("attributes") or {}).get("name"),
            "setup_url": status["setup_url"],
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
                distributor = TestFlightInternalDistributor(client=client)
                result["testflight_verification"] = distributor.ensure(
                    marketing_version=verify_marketing_version,
                    groups=verify_groups or [DEFAULT_INTERNAL_GROUP],
                    required_testers=verify_testers or [DEFAULT_REQUIRED_TESTER],
                )
                if not result["testflight_verification"].get("passed"):
                    return EXIT_ERROR, result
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
