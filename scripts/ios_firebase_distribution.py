#!/usr/bin/env python3
"""Check, upload and distribute ad hoc iPhone builds through Firebase App Distribution.

The repository's logs are public, so nothing here may print device IDs, device
names, tester emails or Firebase's signed download links.
"""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import sys
import time
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any, Callable
from urllib.parse import quote

SCRIPTS = Path(__file__).resolve().parent
for folder in (SCRIPTS, SCRIPTS / "asc"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

BUNDLE_ID = "com.igorganapolsky.randomtimer"
FIREBASE_API = "https://firebaseappdistribution.googleapis.com"
MANAGEMENT_API = "https://firebase.googleapis.com/v1beta1"
_BUNDLE_INFO = re.compile(r"^Payload/[^/]+\.app/(?:.+\.(?:app|appex)/)?Info\.plist$")


class DistributionError(RuntimeError):
    pass


def _read_profile(raw: bytes) -> dict[str, Any]:
    start, end = raw.find(b"<?xml"), raw.find(b"</plist>")
    if start < 0 or end < 0:
        raise DistributionError("Embedded provisioning profile is unreadable")
    return plistlib.loads(raw[start : end + len(b"</plist>")])


def inspect_ipa(path: Path) -> dict[str, Any]:
    """Prove that every signed bundle in the IPA is ad hoc and covers the same devices."""
    devices: set[str] | None = None
    main: dict[str, Any] = {}
    count = 0
    with zipfile.ZipFile(path) as ipa:
        names = set(ipa.namelist())
        for name in sorted(n for n in names if _BUNDLE_INFO.match(n)):
            info = plistlib.loads(ipa.read(name))
            bundle_id = info.get("CFBundleIdentifier", "?")
            profile_name = name[: -len("Info.plist")] + "embedded.mobileprovision"
            if profile_name not in names:
                raise DistributionError(f"{bundle_id} has no provisioning profile")
            profile = _read_profile(ipa.read(profile_name))
            entitlements = profile.get("Entitlements", {})
            if entitlements.get("get-task-allow"):
                raise DistributionError(f"{bundle_id} is signed for development")
            provisioned = set(profile.get("ProvisionedDevices") or [])
            if not provisioned:
                raise DistributionError(f"{bundle_id} has no registered devices, so it is not an ad hoc build")
            if not str(entitlements.get("application-identifier", "")).endswith(f".{bundle_id}"):
                raise DistributionError(f"{bundle_id} is signed with another app's profile")
            if devices is not None and provisioned != devices:
                raise DistributionError("The app and its extensions cover different devices")
            devices = provisioned
            count += 1
            if bundle_id == BUNDLE_ID:
                main = info
    if not main:
        raise DistributionError(f"The IPA does not contain {BUNDLE_ID}")
    return {
        "version": str(main["CFBundleShortVersionString"]),
        "build": str(main["CFBundleVersion"]),
        "bundles": count,
        "devices": len(devices or ()),
    }


def apple_summary(client: Any) -> dict[str, Any]:
    """Counts only: enough to see if ad hoc signing can work, with no personal details."""

    def attributes(path: str, **params: Any) -> list[dict[str, Any]]:
        return [item.get("attributes", {}) for item in client.get_all(path, params={"limit": 200, **params})]

    devices = attributes("/devices")
    certificates = attributes("/certificates")
    profiles = attributes("/profiles")
    bundle_ids = [item.get("identifier", "") for item in attributes("/bundleIds")]
    return {
        "enabled_devices": dict(Counter(d.get("deviceClass", "?") for d in devices if d.get("status") == "ENABLED")),
        "certificates": sorted(f"{c.get('certificateType')} until {str(c.get('expirationDate'))[:10]}" for c in certificates),
        "profiles": dict(Counter(f"{p.get('profileType')} {p.get('profileState')}" for p in profiles)),
        "bundle_ids": sorted(b for b in bundle_ids if b.startswith(BUNDLE_ID)),
    }


def _call(http: Any, method: str, url: str, token: str, **kwargs: Any) -> dict[str, Any]:
    headers = {"Authorization": f"Bearer {token}", **kwargs.pop("headers", {})}
    response = http.request(method, url, headers=headers, timeout=600, **kwargs)
    if response.status_code >= 400:
        try:
            error = response.json().get("error", {})
            detail = f"{error.get('status')}: {error.get('message')}"
        except Exception:
            detail = "no readable error"
        raise DistributionError(f"Firebase answered HTTP {response.status_code} ({detail})")
    return response.json()


def _app_path(app_id: str) -> str:
    return f"projects/{app_id.split(':')[1]}/apps/{quote(app_id, safe=':')}"


def tester_project() -> str:
    """Project number of the Firebase project that already serves the Android testers.

    The iPhone app's analytics live in another project, which CI can't distribute from.
    """
    android = os.environ.get("FIREBASE_ANDROID_APP_ID", "").split(":")
    if len(android) < 4 or not android[1].isdigit():
        raise DistributionError("FIREBASE_ANDROID_APP_ID is missing or malformed")
    return android[1]


def find_app(project: str, *, token: str, http: Any) -> str | None:
    apps = _call(http, "GET", f"{MANAGEMENT_API}/projects/{project}/iosApps", token, params={"pageSize": 100})
    return next((a["appId"] for a in apps.get("apps", []) if a.get("bundleId") == BUNDLE_ID), None)


def register_app(project: str, *, token: str, http: Any, sleep: Callable[[float], None] = time.sleep) -> str:
    """Add the iPhone app to the project, once. Does nothing when it is already there."""
    app_id = find_app(project, token=token, http=http)
    if app_id:
        return app_id
    _call(
        http,
        "POST",
        f"{MANAGEMENT_API}/projects/{project}/iosApps",
        token,
        json={"bundleId": BUNDLE_ID, "displayName": "Random Tactical Timer (iPhone tests)"},
    )
    for _ in range(24):
        app_id = find_app(project, token=token, http=http)
        if app_id:
            return app_id
        sleep(5)
    raise DistributionError("Firebase did not register the iPhone app in 2 minutes")


def upload_ipa(
    app_id: str, ipa: Path, *, token: str, http: Any, sleep: Callable[[float], None] = time.sleep
) -> dict[str, Any]:
    with ipa.open("rb") as body:
        operation = _call(
            http,
            "POST",
            f"{FIREBASE_API}/upload/v1/{_app_path(app_id)}/releases:upload",
            token,
            headers={
                "X-Goog-Upload-Protocol": "raw",
                "X-Goog-Upload-File-Name": "RandomTimer.ipa",
                "Content-Type": "application/octet-stream",
            },
            data=body,
        )
    for _ in range(60):
        status = _call(http, "GET", f"{FIREBASE_API}/v1/{operation['name']}", token)
        if status.get("done"):
            if "error" in status:
                raise DistributionError(f"Firebase rejected the build: {status['error'].get('message')}")
            return status["response"]["release"]
        sleep(5)
    raise DistributionError("Firebase did not finish processing the build in 5 minutes")


def _firebase(app_id: str) -> Any:
    from ensure_internal_distribution import FirebaseInternalDistributor

    return FirebaseInternalDistributor(app_id=app_id)


def _iphone_app() -> tuple[str, str]:
    import requests

    token = _firebase(os.environ["FIREBASE_ANDROID_APP_ID"])._get_token()
    app_id = find_app(tester_project(), token=token, http=requests)
    if not app_id:
        raise DistributionError("The iPhone app is not registered in the testers' Firebase project")
    return app_id, token


def _csv(name: str) -> list[str]:
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


def preflight(register: bool) -> None:
    from asc_client import ASCClient

    print(json.dumps(apple_summary(ASCClient.from_env()), indent=2))
    import requests

    project = tester_project()
    if register:
        register_app(project, token=_firebase(os.environ["FIREBASE_ANDROID_APP_ID"])._get_token(), http=requests)
    app_id, token = _iphone_app()
    releases = _call(requests, "GET", f"{FIREBASE_API}/v1/{_app_path(app_id)}/releases", token, params={"pageSize": 1})
    print(f"Firebase iPhone app is ready; has earlier releases: {bool(releases.get('releases'))}")


def upload(ipa: Path, notes: str) -> None:
    import requests

    testers = sorted({email.lower() for name in ("FIREBASE_INTERNAL_TESTERS", "FIREBASE_REQUIRED_TESTER_EMAIL") for email in _csv(name)})
    groups = _csv("FIREBASE_INTERNAL_GROUPS")
    if not testers and not groups:
        raise DistributionError("No Firebase testers or groups are configured")
    details = inspect_ipa(ipa)
    app_id, token = _iphone_app()
    firebase = _firebase(app_id)
    release = upload_ipa(app_id, ipa, token=token, http=requests)
    _call(
        requests,
        "PATCH",
        f"{FIREBASE_API}/v1/{release['name']}",
        token,
        params={"updateMask": "releaseNotes.text"},
        json={"name": release["name"], "releaseNotes": {"text": notes}},
    )
    result = firebase.ensure(
        build_version=details["build"],
        display_version=details["version"],
        group_aliases=groups,
        tester_emails=testers,
        required_testers=testers,
    )
    if not result.get("passed"):
        raise DistributionError(result.get("details", "Firebase did not confirm the distribution"))
    print(f"iPhone build {details['version']} ({details['build']}) is on Firebase for {len(testers)} tester(s)")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("preflight")
    check.add_argument("--register-app", action="store_true", help="add the iPhone app to Firebase if it is missing")
    for name in ("inspect", "upload"):
        command = commands.add_parser(name)
        command.add_argument("--ipa", type=Path, required=True)
        if name == "upload":
            command.add_argument("--notes", default="iPhone test build")
    args = parser.parse_args()
    try:
        if args.command == "preflight":
            preflight(args.register_app)
        elif args.command == "inspect":
            print(json.dumps(inspect_ipa(args.ipa)))
        else:
            upload(args.ipa, args.notes)
    except Exception as exc:
        print(f"::error::{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
