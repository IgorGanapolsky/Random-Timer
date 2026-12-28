#!/usr/bin/env python3
"""Ensure internal TestFlight/Firebase builds are actually visible to testers."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
import sys
from pathlib import Path
from typing import Any
from urllib.parse import quote

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
_ASC_DIR = str(Path(__file__).resolve().parent / "asc")
for _p in (_SCRIPTS_DIR, _ASC_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from asc_client import ASCClient, AscClientError
from pem_env import load_google_play_service_account_dict
from repo_dotenv import load_repo_dotenv

load_repo_dotenv(Path(__file__).resolve().parent.parent)

IOS_BUNDLE_ID = "com.igorganapolsky.randomtimer"
FIREBASE_SCOPE = ("https://www.googleapis.com/auth/cloud-platform",)
ELIGIBLE_INTERNAL_BETA_STATES = frozenset({"IN_BETA_TESTING"})


def _csv(raw: str) -> list[str]:
    return [item.strip() for item in raw.split(",") if item.strip()]


def _error(details: str) -> dict[str, Any]:
    return {"passed": False, "status": "ERROR", "details": details}


def _parse_iso8601_utc(raw: Any) -> datetime | None:
    if not isinstance(raw, str) or not raw.strip():
        return None
    normalized = raw.strip()
    if normalized.endswith("Z"):
        normalized = normalized[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def _expiration_date_error(raw: Any, *, now_utc: datetime) -> str | None:
    if not isinstance(raw, str) or not raw.strip():
        return f"missing expirationDate ({raw!r})"
    parsed = _parse_iso8601_utc(raw)
    if parsed is None:
        return f"unparseable expirationDate ({raw!r})"
    if parsed <= now_utc:
        return f"expirationDate {raw} is in the past (now={now_utc.isoformat()})"
    return None


class TestFlightInternalDistributor:
    def __init__(
        self,
        bundle_id: str = IOS_BUNDLE_ID,
        client: ASCClient | None = None,
        *,
        now_provider: Any | None = None,
    ):
        self.bundle_id = bundle_id
        self.client = client or ASCClient.from_env()
        self._now_provider = now_provider or (lambda: datetime.now(timezone.utc))

    def _get_app_id(self) -> str:
        apps = self.client.get("/apps", params={"filter[bundleId]": self.bundle_id}).get("data", [])
        if not apps:
            raise RuntimeError(f"No App Store Connect app found for bundle id '{self.bundle_id}'")
        return apps[0]["id"]

    def _groups_for_app(self, app_id: str) -> dict[str, dict[str, Any]]:
        groups = self.client.get_all(f"/apps/{app_id}/betaGroups", params={"limit": "200"})
        return {group["attributes"]["name"]: group for group in groups}

    def _builds_for_version(
        self, app_id: str, marketing_version: str
    ) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
        """Builds for the marketing version, newest upload first, plus included buildBetaDetails."""
        payload = self.client.get(
            "/builds",
            params={
                "filter[app]": app_id,
                "include": "preReleaseVersion,buildBetaDetail",
                "sort": "-uploadedDate",
                "limit": 50,
                "fields[builds]": "version,processingState,uploadedDate,expired,expirationDate,preReleaseVersion,buildBetaDetail",
                "fields[preReleaseVersions]": "version",
                "fields[buildBetaDetails]": "internalBuildState",
            },
        )
        included = payload.get("included", [])
        pre_release_versions = {
            item["id"]: item.get("attributes", {}).get("version")
            for item in included
            if item.get("type") == "preReleaseVersions"
        }
        beta_details = {
            item["id"]: item.get("attributes", {})
            for item in included
            if item.get("type") == "buildBetaDetails"
        }
        matches: list[dict[str, Any]] = []
        for build in payload.get("data", []):
            pre_rel = (
                build.get("relationships", {})
                .get("preReleaseVersion", {})
                .get("data")
            )
            pre_rel_id = pre_rel.get("id") if isinstance(pre_rel, dict) else None
            if pre_release_versions.get(pre_rel_id) == marketing_version:
                matches.append(build)
        if not matches:
            raise RuntimeError(f"No TestFlight build found for marketing version {marketing_version}")
        return matches, beta_details

    def _latest_build_for_version(self, app_id: str, marketing_version: str) -> dict[str, Any]:
        builds, _ = self._builds_for_version(app_id, marketing_version)
        return builds[0]

    @staticmethod
    def _internal_beta_state_for_build(
        build: dict[str, Any], beta_details: dict[str, dict[str, Any]]
    ) -> str | None:
        detail_rel = (
            build.get("relationships", {})
            .get("buildBetaDetail", {})
            .get("data")
        )
        detail_id = detail_rel.get("id") if isinstance(detail_rel, dict) else None
        attrs = beta_details.get(detail_id) if detail_id else None
        if attrs is None:
            attrs = beta_details.get(build.get("id"))
        if not isinstance(attrs, dict):
            return None
        state = attrs.get("internalBuildState")
        return str(state) if isinstance(state, str) and state.strip() else None

    def _group_builds(self, group_id: str) -> list[dict[str, Any]]:
        return self.client.get_all(
            f"/betaGroups/{group_id}/builds",
            params={"limit": "200", "fields[builds]": "version,processingState,expired,expirationDate"},
        )

    def _group_build_ids(self, group_id: str) -> set[str]:
        return {build["id"] for build in self._group_builds(group_id)}

    def _older_available_build(
        self,
        older_builds: list[dict[str, Any]],
        *,
        beta_details: dict[str, dict[str, Any]],
        now_utc: datetime,
        groups: list[str],
        app_groups: dict[str, dict[str, Any]],
        required_testers: list[str],
    ) -> dict[str, Any] | None:
        """Newest older build that testers can install right now, or None.

        Available means VALID, expired is False, expirationDate is in the future,
        buildBetaDetail.internalBuildState is IN_BETA_TESTING, attached to every required
        internal group with that build ID's own group row VALID/unexpired/future-dated, and
        every required tester is a member. Read-only.
        """
        if not groups:
            return None
        # Read each group's build and tester lists once for the whole search.
        build_snapshots: dict[str, list[dict[str, Any]]] = {}
        tester_snapshots: dict[str, set[str]] = {}
        for candidate in older_builds:
            attrs = candidate.get("attributes") or {}
            if attrs.get("processingState") != "VALID" or attrs.get("expired") is not False:
                continue
            if _expiration_date_error(attrs.get("expirationDate"), now_utc=now_utc) is not None:
                continue
            if self._internal_beta_state_for_build(candidate, beta_details) not in ELIGIBLE_INTERNAL_BETA_STATES:
                continue
            candidate_id = candidate["id"]
            available = True
            for group_name in groups:
                group = app_groups.get(group_name)
                if not group or not bool(group.get("attributes", {}).get("isInternalGroup")):
                    available = False
                    break
                group_id = group["id"]
                if group_id not in build_snapshots:
                    build_snapshots[group_id] = self._group_builds(group_id)
                rows = [row for row in build_snapshots[group_id] if row.get("id") == candidate_id]
                if not rows or not all(
                    (row.get("attributes") or {}).get("processingState") == "VALID"
                    and (row.get("attributes") or {}).get("expired") is False
                    and _expiration_date_error((row.get("attributes") or {}).get("expirationDate"), now_utc=now_utc)
                    is None
                    for row in rows
                ):
                    available = False
                    break
                if group_id not in tester_snapshots:
                    tester_snapshots[group_id] = self._group_tester_emails(group_id)
                testers = tester_snapshots[group_id]
                if any(email.lower() not in testers for email in required_testers):
                    available = False
                    break
            if available:
                return candidate
        return None

    def _group_tester_emails(self, group_id: str) -> set[str]:
        testers = self.client.get_all(f"/betaGroups/{group_id}/betaTesters", params={"limit": "200"})
        return {
            (tester.get("attributes", {}).get("email") or "").strip().lower()
            for tester in testers
            if tester.get("attributes", {}).get("email")
        }

    def ensure(
        self,
        *,
        marketing_version: str,
        groups: list[str],
        required_testers: list[str],
        allow_older_available_fallback: bool = False,
    ) -> dict[str, Any]:
        """Verify internal tester visibility.

        By default the newest build for the marketing version is the one verified, so a post-upload
        receipt cannot pass on an older build. allow_older_available_fallback is for availability
        checks (the daily watchdog): when the newest upload is still PROCESSING, an older build of the
        same version that testers can install right now may satisfy the check.
        """
        try:
            now_utc = self._now_provider()
            app_id = self._get_app_id()
            version_builds, beta_details = self._builds_for_version(app_id, marketing_version)
            build = version_builds[0]
            app_groups = self._groups_for_app(app_id)

            # A newer upload that is still processing is not installable yet, but it must not hide an
            # older build of the same version that testers can install right now.
            if (
                allow_older_available_fallback
                and (build.get("attributes") or {}).get("processingState") == "PROCESSING"
            ):
                older = self._older_available_build(
                    version_builds[1:],
                    beta_details=beta_details,
                    now_utc=now_utc,
                    groups=groups,
                    app_groups=app_groups,
                    required_testers=required_testers,
                )
                if older is not None:
                    build = older

            build_id = build["id"]
            attrs = build.get("attributes", {})
            build_number = str(attrs.get("version", "?"))
            processing_state = attrs.get("processingState", "UNKNOWN")

            missing_groups: list[str] = []
            missing_tester_details: list[str] = []
            verified_groups: list[str] = []

            # processingState stays VALID after Apple expires a build (90 days), so check `expired` explicitly.
            expired = attrs.get("expired")
            if expired is not False:
                if expired is True:
                    return _error(
                        f"Latest TestFlight build {build_number} for {marketing_version} is EXPIRED "
                        f"(expired=true, processingState={processing_state}). Expired builds cannot be installed "
                        "and Apple cannot un-expire them; upload a new build with a higher build number."
                    )
                return _error(
                    f"Latest TestFlight build {build_number} for {marketing_version} did not report its expiry state "
                    f"(expired={expired!r}); refusing to treat it as installable."
                )

            exp_err = _expiration_date_error(attrs.get("expirationDate"), now_utc=now_utc)
            if exp_err is not None:
                return _error(
                    f"Latest TestFlight build {build_number} for {marketing_version} has invalid expirationDate: "
                    f"{exp_err}; refusing to treat it as installable."
                )

            internal_beta_state = self._internal_beta_state_for_build(build, beta_details)
            if internal_beta_state not in ELIGIBLE_INTERNAL_BETA_STATES:
                return _error(
                    f"Latest TestFlight build {build_number} for {marketing_version} is not in internal beta testing "
                    f"(internalBuildState={internal_beta_state!r}, processingState={processing_state})."
                )

            groups_without_unexpired_builds: list[str] = []
            for group_name in groups:
                group = app_groups.get(group_name)
                if not group:
                    missing_groups.append(group_name)
                    continue
                group_id = group["id"]
                is_internal_group = bool(group.get("attributes", {}).get("isInternalGroup"))
                if not is_internal_group:
                    # Verification is read-only: never attach builds, and never certify an external group.
                    return _error(
                        f"TestFlight group '{group_name}' is not an internal group; refusing to verify "
                        "internal tester visibility against it."
                    )
                group_builds = self._group_builds(group_id)
                if build_id not in {build["id"] for build in group_builds}:
                    return _error(
                        f"Build {build_number} for {marketing_version} is missing from TestFlight group '{group_name}'"
                    )
                # Match eligibility to the selected build ID itself. Another attached build that is
                # still unexpired must not mask the selected build being expired (or not VALID) in
                # the group snapshot.
                selected_rows = [build for build in group_builds if build.get("id") == build_id]
                selected_ok = bool(selected_rows) and all(
                    (row.get("attributes") or {}).get("processingState") == "VALID"
                    and (row.get("attributes") or {}).get("expired") is False
                    and _expiration_date_error((row.get("attributes") or {}).get("expirationDate"), now_utc=now_utc)
                    is None
                    for row in selected_rows
                )
                if not selected_ok:
                    row_states = ", ".join(
                        "processingState={ps}, expired={ex!r}, expirationDate={ed!r}".format(
                            ps=(row.get("attributes") or {}).get("processingState", "UNKNOWN"),
                            ex=(row.get("attributes") or {}).get("expired"),
                            ed=(row.get("attributes") or {}).get("expirationDate"),
                        )
                        for row in selected_rows
                    )
                    groups_without_unexpired_builds.append(
                        f"{group_name} (selected build {build_number}: {row_states or 'not attached'}; "
                        f"attached builds={len(group_builds)})"
                    )
                testers = self._group_tester_emails(group_id)
                missing = [email for email in required_testers if email.lower() not in testers]
                if missing:
                    missing_tester_details.append(f"{group_name}: {', '.join(missing)}")
                verified_groups.append(group_name)

            if missing_groups:
                return _error("Missing TestFlight groups: " + ", ".join(missing_groups))
            if groups_without_unexpired_builds:
                return _error(
                    "The selected TestFlight build is not an unexpired VALID build in required group(s): "
                    + ", ".join(groups_without_unexpired_builds)
                    + ". Testers see no installable build; upload a new build and attach it to the group."
                )
            if missing_tester_details:
                return _error(
                    "Required internal TestFlight testers missing from group membership: "
                    + "; ".join(missing_tester_details)
                )
            if processing_state != "VALID":
                return _error(
                    f"Latest TestFlight build {build_number} for {marketing_version} is not VALID (processingState={processing_state})"
                )

            return {
                "passed": True,
                "status": "VISIBLE",
                "details": (
                    f"TestFlight {marketing_version} build {build_number} is attached to groups "
                    f"{', '.join(verified_groups)}, is not expired, and required tester membership is present."
                ),
            }
        except Exception as exc:
            return _error(f"TestFlight internal distribution check failed: {exc}")


class FirebaseInternalDistributor:
    def __init__(
        self,
        *,
        app_id: str,
        service_account_key: str | None = None,
        requests_module: Any | None = None,
    ):
        self.app_id = app_id
        self.project_number = self._project_number_from_app_id(app_id)
        self._service_account_key = (
            service_account_key
            or os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON", "")
            or os.environ.get("GOOGLE_PLAY_JSON_KEY", "")
        )
        self._requests = requests_module
        self._token: str | None = None

    @staticmethod
    def _project_number_from_app_id(app_id: str) -> str:
        parts = app_id.split(":")
        if len(parts) < 2 or not parts[1].isdigit():
            raise RuntimeError(f"Could not parse project number from Firebase app id '{app_id}'")
        return parts[1]

    def _get_token(self) -> str:
        if self._token:
            return self._token
        try:
            from google.auth.transport.requests import Request
            from google.oauth2 import service_account
        except ImportError as exc:
            raise RuntimeError(
                "Missing google-auth dependencies. Install: pip install google-auth requests"
            ) from exc

        info = load_google_play_service_account_dict(self._service_account_key)
        credentials = service_account.Credentials.from_service_account_info(
            info,
            scopes=list(FIREBASE_SCOPE),
        )
        credentials.refresh(Request())
        self._token = credentials.token
        return self._token

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        requests_module = self._requests
        if requests_module is None:
            try:
                import requests as requests_module  # type: ignore
            except ImportError as exc:
                raise RuntimeError("Missing requests. Install: pip install requests") from exc

        response = requests_module.request(
            method.upper(),
            f"https://firebaseappdistribution.googleapis.com{path}",
            headers={
                "Authorization": f"Bearer {self._get_token()}",
                "Content-Type": "application/json",
            },
            params=params or {},
            json=payload,
            timeout=30,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"{method.upper()} {path} failed: HTTP {response.status_code} {response.text[:1000]}")
        return response.json() if getattr(response, "text", "") else {}

    def _list_releases(self) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            f"/v1/projects/{self.project_number}/apps/{quote(self.app_id, safe=':')}/releases",
            params={"pageSize": 50},
        )
        return payload.get("releases", [])

    def _find_release(self, *, build_version: str | None, display_version: str | None) -> dict[str, Any]:
        releases = self._list_releases()
        if build_version:
            releases = [release for release in releases if str(release.get("buildVersion", "")) == str(build_version)]
        if display_version:
            releases = [release for release in releases if str(release.get("displayVersion", "")) == str(display_version)]
        if not releases:
            raise RuntimeError(
                f"No Firebase release found for app {self.app_id}"
                + (f" buildVersion={build_version}" if build_version else "")
                + (f" displayVersion={display_version}" if display_version else "")
            )
        return max(releases, key=lambda release: release.get("createTime", ""))

    def _distribute_release(self, release_name: str, *, tester_emails: list[str], group_aliases: list[str]) -> None:
        if not tester_emails and not group_aliases:
            return
        self._request(
            "POST",
            f"/v1/{quote(release_name, safe='/:')}:distribute",
            payload={"testerEmails": tester_emails, "groupAliases": group_aliases},
        )

    def _list_testers(self) -> list[dict[str, Any]]:
        payload = self._request(
            "GET",
            f"/v1/projects/{self.project_number}/testers",
            params={"pageSize": 200},
        )
        return payload.get("testers", [])

    def _get_group(self, alias: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/projects/{self.project_number}/groups/{quote(alias, safe='')}")

    def ensure(
        self,
        *,
        build_version: str | None,
        display_version: str | None,
        group_aliases: list[str],
        tester_emails: list[str],
        required_testers: list[str],
    ) -> dict[str, Any]:
        try:
            release = self._find_release(build_version=build_version, display_version=display_version)
            if not tester_emails and not group_aliases:
                return _error(
                    "Firebase release found, but no tester emails or group aliases were provided for visibility verification"
                )

            direct_tester_emails = {email.strip().lower() for email in tester_emails if email.strip()}
            self._distribute_release(
                release["name"],
                tester_emails=tester_emails,
                group_aliases=group_aliases,
            )

            project_testers = {
                (tester.get("email") or "").strip().lower()
                for tester in self._list_testers()
                if tester.get("email")
            }
            missing_project_testers = [email for email in required_testers if email.lower() not in project_testers]
            missing_undistributed_testers = [
                email
                for email in missing_project_testers
                if email.lower() not in direct_tester_emails
            ]
            if missing_undistributed_testers:
                return _error(
                    "Required Firebase testers are missing from the project tester list "
                    f"and were not included in direct distribution (count={len(missing_undistributed_testers)})"
                )

            group_summaries: list[str] = []
            group_warnings: list[str] = []
            for alias in group_aliases:
                group = self._get_group(alias)
                tester_count = int(group.get("testerCount", 0))
                release_count = int(group.get("releaseCount", 0))
                if tester_count <= 0:
                    message = f"Firebase group '{alias}' has no testers"
                    if direct_tester_emails:
                        group_warnings.append(message)
                        continue
                    return _error(message)
                if release_count <= 0:
                    message = f"Firebase group '{alias}' has no accessible releases"
                    if direct_tester_emails:
                        group_warnings.append(message)
                        continue
                    return _error(message)
                group_summaries.append(f"{alias}(testers={tester_count}, releases={release_count})")

            direct_summary = (
                f"direct tester distribution accepted for {len(direct_tester_emails)} tester(s)"
                if direct_tester_emails
                else "no direct tester emails requested"
            )
            propagation_summary = (
                f"; project tester list pending for {len(missing_project_testers)} required tester(s)"
                if missing_project_testers
                else ""
            )
            return {
                "passed": True,
                "status": "VISIBLE",
                "details": (
                    f"Firebase release {release.get('displayVersion', '?')} ({release.get('buildVersion', '?')}) "
                    f"is distributed. Firebase distribute API accepted the release; {direct_summary}. "
                    f"Groups verified: {', '.join(group_summaries) if group_summaries else 'none'}"
                    f"{'; group warnings: ' + '; '.join(group_warnings) if group_warnings else ''}"
                    f"{propagation_summary}."
                ),
            }
        except Exception as exc:
            return _error(f"Firebase internal distribution check failed: {exc}")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Ensure internal TestFlight/Firebase visibility before signoff.")
    parser.add_argument("--platform", choices=["ios", "firebase", "both"], required=True)
    parser.add_argument("--ios-version", default="")
    parser.add_argument("--ios-groups", default="")
    parser.add_argument("--ios-required-testers", default="")
    parser.add_argument(
        "--ios-allow-older-available-fallback",
        action="store_true",
        help=(
            "Availability checks only (daily watchdog): if the newest upload for the version is still "
            "PROCESSING, pass when an older build of the same version is VALID, unexpired, attached to "
            "every required internal group, and the required testers are members. Leave off for "
            "post-upload delivery receipts."
        ),
    )
    parser.add_argument("--firebase-app-id", default=os.environ.get("FIREBASE_ANDROID_APP_ID", ""))
    parser.add_argument("--firebase-build-version", default="")
    parser.add_argument("--firebase-display-version", default="")
    parser.add_argument("--firebase-group-aliases", default="")
    parser.add_argument("--firebase-tester-emails", default="")
    parser.add_argument("--firebase-required-testers", default="")
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    results: list[dict[str, Any]] = []

    if args.platform in {"ios", "both"}:
        if not args.ios_version:
            print("❌ --ios-version is required for iOS checks", file=sys.stderr)
            return 2
        results.append(
            {"platform": "iOS", **TestFlightInternalDistributor().ensure(
                marketing_version=args.ios_version,
                groups=_csv(args.ios_groups),
                required_testers=[email.lower() for email in _csv(args.ios_required_testers)],
                allow_older_available_fallback=args.ios_allow_older_available_fallback,
            )}
        )

    if args.platform in {"firebase", "both"}:
        if not args.firebase_app_id:
            print("❌ --firebase-app-id is required for Firebase checks", file=sys.stderr)
            return 2
        results.append(
            {"platform": "Firebase", **FirebaseInternalDistributor(app_id=args.firebase_app_id).ensure(
                build_version=args.firebase_build_version or None,
                display_version=args.firebase_display_version or None,
                group_aliases=_csv(args.firebase_group_aliases),
                tester_emails=[email.lower() for email in _csv(args.firebase_tester_emails)],
                required_testers=[email.lower() for email in _csv(args.firebase_required_testers or args.firebase_tester_emails)],
            )}
        )

    all_passed = True
    for result in results:
        icon = "✅" if result["passed"] else "❌"
        print(f"{icon} {result['platform']}: {result['status']} — {result['details']}")
        all_passed = all_passed and result["passed"]
    return 0 if all_passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
