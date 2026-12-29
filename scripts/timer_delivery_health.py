"""Read-only Firebase and Apple checks. Never print raw service errors or release URLs."""
from __future__ import annotations

import argparse
import base64
from datetime import datetime, timezone
import os
import plistlib
import re
from pathlib import Path

import ios_firebase_adhoc as dist

IOS = Path(__file__).resolve().parents[1] / "native-ios"


WIDGET_ID = dist.WIDGET_BUNDLE
WATCH_ID = dist.WATCH_BUNDLE
TEAM_ID = "9GMM26JC5X"


def _token(app_id, key):
    from ensure_internal_distribution import FirebaseInternalDistributor

    return FirebaseInternalDistributor(app_id=app_id, service_account_key=key)._get_token()


def latest_release(platform, get):
    account = os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
    if platform == "ios":
        _, app_id = dist.firebase_config()
        account = os.getenv("FIREBASE_IOS_SERVICE_ACCOUNT_JSON") or account
    else:
        app_id = os.getenv("FIREBASE_ANDROID_APP_ID", "")
    if not account or not re.fullmatch(rf"1:[0-9]+:{platform}:[a-fA-F0-9]+", app_id):
        return "UNVERIFIED_CONFIG"
    response = get(
        f"{dist.FIREBASE_BASE}v1/projects/{app_id.split(':')[1]}/apps/{app_id}/releases",
        headers={"Authorization": f"Bearer {_token(app_id, account)}"},
        params={"pageSize": 1, "orderBy": "createTime desc", "fields": "releases(displayVersion,buildVersion)"},
        timeout=30,
        allow_redirects=False,
    )
    if response.status_code != 200:
        return f"HTTP_{int(response.status_code)}"
    releases = response.json().get("releases", [])
    if not releases:
        return "READ_OK_NO_RELEASE"
    version, build = releases[0]["displayVersion"], releases[0]["buildVersion"]
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){0,3}", version) or not re.fullmatch(r"[0-9]{1,18}", build):
        return "UNVERIFIED_VERSION"
    return f"READ_OK {version} ({build})"


def firebase_health(get, *, ios_only=False):
    passed = True
    for platform in (("ios",) if ios_only else ("ios", "android")):
        try:
            state = latest_release(platform, get)
        except Exception:
            state = "UNVERIFIED_ACCESS"
        print(f"Firebase {platform} {state}")
        passed &= state.startswith("READ_OK ") or (ios_only and state == "READ_OK_NO_RELEASE")
    return passed


def watch_project(ios):
    project = (ios / "RandomTimer.xcodeproj/project.pbxproj").read_text(encoding="utf-8")
    if "RandomTimerWatch" not in project and WATCH_ID not in project:
        return "NOT_IN_DEVELOP"
    configs = re.findall(r"isa = XCBuildConfiguration;\s*buildSettings = \{(.*?)\};\s*name = (Debug|Release);", project, re.S)
    expected = (
        f"PRODUCT_BUNDLE_IDENTIFIER = {WATCH_ID};",
        "SDKROOT = watchos;",
        "CODE_SIGN_ENTITLEMENTS = RandomTimerWatch/RandomTimerWatch.entitlements;",
        "INFOPLIST_FILE = RandomTimerWatch/Info.plist;",
    )
    names = {name for settings, name in configs if all(item in settings for item in expected)}
    if names != {"Debug", "Release"} or "RandomTimerWatch.app in Embed Watch Content" not in project:
        return "INVALID_TARGET"
    watch = ios / "RandomTimerWatch"
    info = plistlib.loads((watch / "Info.plist").read_bytes())
    entitlements = plistlib.loads((watch / "RandomTimerWatch.entitlements").read_bytes())
    if (info.get("WKCompanionAppBundleIdentifier") != dist.MAIN_BUNDLE
            or info.get("WKApplication") is not True
            or entitlements.get("com.apple.developer.healthkit") is not True):
        return "INVALID_COMPANION"
    return "OK"


def active_adhoc_bundles(client):
    """Match both ASC registration and the signed profile, never log identity details."""
    records = client.get_all("/profiles", params={
        "limit": 200, "fields[profiles]": "profileType,profileState,expirationDate,profileContent",
    })
    coverage = {}
    for item in records:
        attrs = item.get("attributes") or {}
        if attrs.get("profileType") != "IOS_APP_ADHOC" or attrs.get("profileState") != "ACTIVE":
            continue
        try:
            expires = datetime.fromisoformat(attrs["expirationDate"].replace("Z", "+00:00"))
            if expires.tzinfo is None or expires <= datetime.now(timezone.utc):
                continue
            profile = dist.decode_profile(base64.b64decode(attrs["profileContent"]))
            entitlements = profile["Entitlements"]
            prefix, _, bundle_id = entitlements["application-identifier"].partition(".")
            if prefix != TEAM_ID or profile.get("TeamIdentifier") != [TEAM_ID]:
                continue
            if bundle_id not in {dist.MAIN_BUNDLE, WIDGET_ID, WATCH_ID}:
                continue
            devices = dist.check_profile(profile, bundle_id)
            coverage.setdefault(bundle_id, set()).add(frozenset(devices))
        except (KeyError, TypeError, ValueError, AttributeError, dist.AdHocError):
            continue
    # Multiple profiles can be active. Require at least one compatible pair.
    if (dist.MAIN_BUNDLE in coverage and WIDGET_ID in coverage
            and coverage[dist.MAIN_BUNDLE].isdisjoint(coverage[WIDGET_ID])):
        raise dist.AdHocError("Phone and widget device coverage differs.")
    return set(coverage)


def watch_health(client_factory, ios=IOS, *, require_watch=True):
    try:
        project = watch_project(ios)
    except Exception:
        project = "UNVERIFIED"
    print(f"Watch project {project}")
    try:
        client = client_factory()
        required = {"phone": dist.MAIN_BUNDLE, "widget": WIDGET_ID}
        watch_ready = True
        if require_watch or project != "NOT_IN_DEVELOP":
            required["watch"] = WATCH_ID
            bundles = client.get_all("/bundleIds", params={"filter[identifier]": WATCH_ID})
            watch = next((row for row in bundles if row["attributes"]["identifier"] == WATCH_ID), None)
            healthkit = False
            if watch:
                capabilities = client.get_all(f"/bundleIds/{watch['id']}/bundleIdCapabilities")
                healthkit = any(row["attributes"]["capabilityType"] == "HEALTHKIT" for row in capabilities)
            print(f"Watch identifier {'OK' if watch else 'MISSING'} HealthKit {'OK' if healthkit else 'MISSING'}")
            watch_ready = project == "OK" and healthkit
        profiles = active_adhoc_bundles(client)
        for label, identifier in required.items():
            print(f"Active ad hoc {label} {'OK' if identifier in profiles else 'MISSING'}")
        print("Paired device install UNVERIFIED")
        return watch_ready and set(required.values()) <= profiles
    except Exception:
        print("Apple signing UNVERIFIED")
        return False


def ios_preflight(get, client_factory, ios=IOS):
    # A first build can be delivered to an empty app. A missing Watch target
    # requires no Watch profile, but a partial target must fail validation.
    access = firebase_health(get, ios_only=True)
    signing = watch_health(client_factory, ios, require_watch=False)
    return access and signing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("check", choices=["firebase", "watch", "ios"])
    mode = parser.parse_args().check
    import requests
    from asc.asc_client import ASCClient

    if mode == "firebase":
        return firebase_health(requests.get)
    if mode == "ios":
        return ios_preflight(requests.get, ASCClient.from_env)
    return watch_health(ASCClient.from_env)


if __name__ == "__main__":
    raise SystemExit(0 if main() else 1)
