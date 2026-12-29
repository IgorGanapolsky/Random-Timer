#!/usr/bin/env python3
"""Helpers for manual iOS Ad Hoc provisioning and Firebase App Distribution."""

from __future__ import annotations

import argparse
import base64
import datetime as dt
import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
MAIN_BUNDLE = "com.igorganapolsky.randomtimer"
FIREBASE_BASE = "https://firebaseappdistribution.googleapis.com/"
APPLE_BASE = "https://api.appstoreconnect.apple.com/"
UDID_RE = re.compile(r"(?:[0-9A-Fa-f]{8}-[0-9A-Fa-f]{16}|[0-9A-Fa-f]{40})")
IOS_APP_RE = re.compile(r"1:(\d+):ios:[a-fA-F0-9]+", re.ASCII)
LIST_SEPARATOR_RE = re.compile(r"[,\s]+")


class AdHocError(RuntimeError):
    pass


def required(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise AdHocError(f"Missing required environment variable: {name}")
    return value


def split_list(*values: str) -> list[str]:
    result: list[str] = []
    for value in values:
        for item in LIST_SEPARATOR_RE.split(value or ""):
            if item and item not in result:
                result.append(item)
    return result


def mask(values: list[str]) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        for value in values:
            escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
            print(f"::add-mask::{escaped}", flush=True)


def parse_devices(*values: str) -> list[str]:
    devices: list[str] = []
    seen: set[str] = set()
    for value in values:
        for item in LIST_SEPARATOR_RE.split(value or ""):
            if not item:
                continue
            if not UDID_RE.fullmatch(item):
                raise AdHocError("Device list contains an invalid device identifier.")
            key = item.upper()
            if key not in seen:
                seen.add(key)
                devices.append(item)
    return devices


def devices_from_env() -> list[str]:
    return parse_devices(os.environ.get("IOS_ADHOC_DEVICE_UDIDS", ""))


def decode_plist(raw: bytes) -> tuple[bytes, dict]:
    candidates = [raw.lstrip(b"\xef\xbb\xbf").strip() if raw.startswith(b"\xef\xbb\xbf") else raw.strip()]
    try:
        candidates.append(base64.b64decode(b"".join(raw.split()), validate=True))
    except Exception:
        pass
    for data in candidates:
        try:
            parsed = plistlib.loads(data)
        except Exception:
            continue
        if isinstance(parsed, dict):
            return data, parsed
    raise AdHocError("GOOGLE_SERVICE_INFO_PLIST is not a valid property list.")


def firebase_config() -> tuple[bytes, str]:
    raw = required("GOOGLE_SERVICE_INFO_PLIST").encode("utf-8")
    data, parsed = decode_plist(raw)
    app_id = str(parsed.get("GOOGLE_APP_ID", ""))
    if not IOS_APP_RE.fullmatch(app_id):
        raise AdHocError("GOOGLE_SERVICE_INFO_PLIST does not contain an iOS GOOGLE_APP_ID.")
    if parsed.get("BUNDLE_ID") != MAIN_BUNDLE:
        raise AdHocError("GOOGLE_SERVICE_INFO_PLIST belongs to a different bundle identifier.")
    return data, app_id


def load_service_account() -> dict:
    raw = required("FIREBASE_SERVICE_ACCOUNT_JSON")
    for candidate in (raw, None):
        try:
            text = candidate if candidate is not None else base64.b64decode(raw, validate=True).decode("utf-8")
            data = json.loads(text)
            if isinstance(data, dict) and data.get("type") == "service_account":
                return data
        except Exception:
            continue
    raise AdHocError("FIREBASE_SERVICE_ACCOUNT_JSON is not a valid service account.")


def testers() -> tuple[list[str], list[str]]:
    emails = split_list(
        os.environ.get("FIREBASE_INTERNAL_TESTERS", ""),
        os.environ.get("FIREBASE_REQUIRED_TESTER_EMAIL", ""),
    )
    groups = split_list(os.environ.get("FIREBASE_INTERNAL_GROUPS", ""))
    if not emails and not groups:
        groups = ["internal-testers"]
    return emails, groups


def write_private(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(
    method: str,
    url: str,
    token: str,
    *,
    payload: dict | None = None,
    body: bytes | None = None,
    headers: dict | None = None,
    timeout: int = 60,
) -> dict:
    request_headers = {"Authorization": f"Bearer {token}", "Accept": "application/json"}
    data = body
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
    request_headers.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=request_headers, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as response:
            content = response.read()
    except urllib.error.HTTPError as exc:
        # Do not include response bodies or URLs: they can contain device identifiers.
        raise AdHocError(f"{method} request failed with HTTP {exc.code}.") from None
    except OSError:
        raise AdHocError(f"{method} request failed due to a network error.") from None
    if not content:
        return {}
    try:
        return json.loads(content)
    except ValueError:
        raise AdHocError("Service returned an invalid JSON response.") from None


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def apple_token() -> str:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    key_path = Path(os.path.expanduser(required("ADHOC_ASC_KEY_PATH")))
    key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    now = int(time.time())
    header = {"alg": "ES256", "kid": required("APPSTORE_KEY_ID"), "typ": "JWT"}
    claims = {
        "iss": required("APPSTORE_ISSUER_ID"),
        "iat": now,
        "exp": now + 900,
        "aud": "appstoreconnect-v1",
    }
    signing_input = ".".join(
        b64url(json.dumps(part, separators=(",", ":")).encode()) for part in (header, claims)
    )
    der = key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(der)
    signature = r.to_bytes(32, "big") + s.to_bytes(32, "big")
    return f"{signing_input}.{b64url(signature)}"


def apple_list(path: str, token: str) -> list[dict]:
    url = urllib.parse.urljoin(APPLE_BASE, path)
    result: list[dict] = []
    while url:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme != "https" or parsed.netloc != "api.appstoreconnect.apple.com":
            raise AdHocError("Unexpected App Store Connect pagination URL.")
        page = request_json("GET", url, token)
        result.extend(page.get("data", []))
        url = (page.get("links") or {}).get("next") or ""
    return result


def check_existing_certificate() -> None:
    """Require the existing distribution certificate so provisioning cannot create one."""
    url = required("MATCH_GIT_URL")
    with tempfile.TemporaryDirectory() as tmp:
        env = dict(os.environ)
        basic = os.environ.get("MATCH_GIT_BASIC_AUTHORIZATION", "").strip()
        env["GIT_TERMINAL_PROMPT"] = "0"
        # Clone through the same Git configuration used by the workflow for ADMIN_TOKEN.
        command = ["git", "clone", "--quiet", "--depth", "1", url, str(Path(tmp) / "certs")]
        result = subprocess.run(command, env=env, capture_output=True, text=True)
        if result.returncode != 0 and basic:
            if basic.lower().startswith("basic "):
                basic = basic[6:]
            env["GIT_CONFIG_COUNT"] = "1"
            env["GIT_CONFIG_KEY_0"] = "http.https://github.com/.extraheader"
            env["GIT_CONFIG_VALUE_0"] = f"Authorization: Basic {basic}"
            result = subprocess.run(command, env=env, capture_output=True, text=True)
        if result.returncode != 0:
            raise AdHocError("Could not read the private match certificate repository.")
        cert_dir = Path(tmp) / "certs" / "certs" / "distribution"
        certs = {p.stem for p in cert_dir.glob("*.cer")}
        keys = {p.stem for p in cert_dir.glob("*.p12")}
        if not certs.intersection(keys):
            raise AdHocError(
                "No existing distribution certificate and private key found. "
                "Ad Hoc provisioning will not create a new certificate."
            )


def register_new_devices(devices: list[str], by_udid: dict[str, dict], token: str) -> int:
    registered = 0
    for device in devices:
        if device.upper() in by_udid:
            continue
        suffix = b64url(os.urandom(6))
        request_json(
            "POST",
            APPLE_BASE + "v1/devices",
            token,
            payload={
                "data": {
                    "type": "devices",
                    "attributes": {
                        "name": f"Random Timer Ad Hoc {suffix}",
                        "platform": "IOS",
                        "udid": device,
                    },
                }
            },
        )
        registered += 1
    return registered


def register_devices(bundle_ids: list[str]) -> None:
    devices = devices_from_env()
    mask(devices)
    if not bundle_ids or MAIN_BUNDLE not in bundle_ids:
        raise AdHocError("Main application bundle identifier is missing.")
    check_existing_certificate()
    token = apple_token()

    bundles = apple_list("v1/bundleIds?limit=200", token)
    known = {(b.get("attributes") or {}).get("identifier") for b in bundles}
    missing = [b for b in bundle_ids if b not in known]
    if missing:
        raise AdHocError(
            "Register these bundle identifiers and their capabilities in Apple Developer first: "
            + ", ".join(missing)
        )

    existing = apple_list("v1/devices?limit=200", token)
    by_udid = {
        str((d.get("attributes") or {}).get("udid", "")).upper(): d.get("attributes") or {}
        for d in existing
    }
    for device in devices:
        attrs = by_udid.get(device.upper())
        if attrs is not None and attrs.get("status") != "ENABLED":
            raise AdHocError("A requested device is disabled in Apple Developer; enable it manually.")

    registered = register_new_devices(devices, by_udid, token)

    enabled = any(
        a.get("status") == "ENABLED" and a.get("platform") == "IOS" for a in by_udid.values()
    )
    if not devices and not enabled:
        raise AdHocError("No enabled devices. Set IOS_ADHOC_DEVICE_UDIDS.")
    print(f"Ad Hoc devices: {registered} newly registered, {len(devices) - registered} already registered.")


def decode_profile(data: bytes) -> dict:
    if sys.platform == "darwin":
        with tempfile.NamedTemporaryFile(suffix=".mobileprovision") as handle:
            handle.write(data)
            handle.flush()
            result = subprocess.run(
                ["/usr/bin/security", "cms", "-D", "-i", handle.name],
                capture_output=True,
            )
    else:
        result = subprocess.run(
            ["openssl", "cms", "-verify", "-inform", "DER", "-noverify"],
            input=data,
            capture_output=True,
        )
    if result.returncode != 0:
        raise AdHocError("Could not decode a provisioning profile.")
    try:
        return plistlib.loads(result.stdout)
    except Exception:
        raise AdHocError("Provisioning profile content is invalid.") from None


def check_profile(profile: dict, bundle_id: str, devices: list[str] | None = None) -> None:
    entitlements = profile.get("Entitlements") or {}
    provisioned = {str(d).upper() for d in profile.get("ProvisionedDevices") or []}
    if not provisioned or profile.get("ProvisionsAllDevices") or entitlements.get("get-task-allow"):
        raise AdHocError(f"Profile for {bundle_id} is not an Ad Hoc distribution profile.")
    expiration = profile.get("ExpirationDate")
    if not isinstance(expiration, dt.datetime):
        raise AdHocError(f"Profile for {bundle_id} has no expiration date.")
    if expiration.tzinfo is None:
        expiration = expiration.replace(tzinfo=dt.timezone.utc)
    if expiration <= dt.datetime.now(dt.timezone.utc):
        raise AdHocError(f"Ad Hoc profile for {bundle_id} has expired; rerun provisioning.")
    app_identifier = str(entitlements.get("application-identifier", ""))
    prefixes = [str(p) for p in profile.get("ApplicationIdentifierPrefix") or []]
    if app_identifier not in {f"{p}.{bundle_id}" for p in prefixes}:
        raise AdHocError(f"Provisioning profile does not match {bundle_id}.")
    team = os.environ.get("APPLE_TEAM_ID", "").strip()
    if team and team not in (profile.get("TeamIdentifier") or []):
        raise AdHocError(f"Provisioning profile for {bundle_id} belongs to another Apple team.")
    missing = [d for d in (devices or []) if d.upper() not in provisioned]
    if missing:
        raise AdHocError(f"Ad Hoc profile for {bundle_id} is missing {len(missing)} requested device(s).")


def verify_profiles(mapping: dict[str, str], devices: list[str] | None = None) -> None:
    if MAIN_BUNDLE not in mapping:
        raise AdHocError("Main application profile is missing.")
    for bundle_id, path in mapping.items():
        check_profile(decode_profile(Path(path).read_bytes()), bundle_id, devices)


def verify_ipa(path: Path, expected: list[str]) -> dict:
    if not path.is_file():
        raise AdHocError("Ad Hoc IPA was not created.")
    found: set[str] = set()
    main_info = None
    with zipfile.ZipFile(path) as archive:
        names = set(archive.namelist())
        for name in sorted(names):
            p = PurePosixPath(name)
            if not name.startswith("Payload/") or p.name != "Info.plist":
                continue
            parent = p.parent
            if parent.suffix not in (".app", ".appex"):
                continue
            info = plistlib.loads(archive.read(name))
            bundle_id = str(info.get("CFBundleIdentifier", ""))
            profile_name = str(parent / "embedded.mobileprovision")
            if profile_name not in names:
                raise AdHocError(f"IPA bundle {bundle_id} has no embedded provisioning profile.")
            check_profile(decode_profile(archive.read(profile_name)), bundle_id)
            found.add(bundle_id)
            if len(parent.parts) == 2:
                main_info = info
    if not main_info or main_info.get("CFBundleIdentifier") != MAIN_BUNDLE:
        raise AdHocError("IPA does not contain the expected main application.")
    missing = set(expected) - found
    if missing:
        raise AdHocError("IPA is missing signed targets: " + ", ".join(sorted(missing)))
    return main_info


def google_session():
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account

    credentials = service_account.Credentials.from_service_account_info(
        load_service_account(), scopes=["https://www.googleapis.com/auth/cloud-platform"]
    )
    return AuthorizedSession(credentials)


def firebase_call(session, method: str, path: str, **kwargs) -> dict:
    url = urllib.parse.urljoin(FIREBASE_BASE, path)
    if not url.startswith(FIREBASE_BASE):
        raise AdHocError("Unexpected Firebase URL.")
    try:
        response = session.request(method, url, timeout=300, allow_redirects=False, **kwargs)
    except Exception:
        raise AdHocError(f"Firebase {method} request failed due to a network or authentication error.") from None
    if not 200 <= response.status_code < 300:
        raise AdHocError(f"Firebase {method} request failed with HTTP {response.status_code}.")
    return response.json() if response.content else {}


def safe_upload_path(path: Path) -> Path:
    # Restrict Firebase uploads to IPA files in temporary build directories.
    allowed_roots = [tempfile.gettempdir()]
    runner_temp = os.environ.get("RUNNER_TEMP")
    if runner_temp:
        allowed_roots.append(runner_temp)
    if ".." in path.parts or path.suffix != ".ipa":
        raise AdHocError("Upload path must name an .ipa file without parent directory segments.")
    try:
        if os.path.islink(path):
            raise AdHocError("Upload path must not be a symbolic link.")
        raw = os.path.realpath(os.fspath(path))
        for allowed_root in allowed_roots:
            base = os.path.realpath(allowed_root)
            prefix = base + os.sep
            if not raw.startswith(prefix):
                continue
            relative = os.path.relpath(raw, base)
            fullpath = os.path.normpath(os.path.join(base, relative))
            if fullpath.startswith(prefix):
                return Path(fullpath)
    except (OSError, ValueError):
        raise AdHocError("Invalid IPA upload path.") from None
    raise AdHocError("IPA upload path must be inside a temporary build directory.")


def upload(path: Path, expected: list[str], session=None, sleep=time.sleep) -> str:
    path = safe_upload_path(path)
    info = verify_ipa(path, expected)
    _, app_id = firebase_config()
    match = IOS_APP_RE.fullmatch(app_id)
    assert match
    emails, groups = testers()
    session = session or google_session()
    app = f"projects/{match.group(1)}/apps/{app_id}"
    with path.open("rb") as handle:
        operation = firebase_call(
            session,
            "POST",
            f"upload/v1/{app}/releases:upload",
            headers={
                "X-Goog-Upload-Protocol": "raw",
                "X-Goog-Upload-File-Name": path.name,
                "Content-Type": "application/octet-stream",
            },
            data=handle,
        )
    for _ in range(120):
        if operation.get("done"):
            break
        name = str(operation.get("name", ""))
        if not name.startswith(app + "/") or ".." in name:
            raise AdHocError("Firebase returned an invalid upload operation.")
        sleep(5)
        operation = firebase_call(session, "GET", "v1/" + name)
    else:
        raise AdHocError("Timed out waiting for Firebase to process the IPA.")
    if operation.get("error"):
        code = (operation.get("error") or {}).get("code", "unknown")
        raise AdHocError(f"Firebase could not process the IPA (error code {code}).")
    release = str(((operation.get("response") or {}).get("release") or {}).get("name", ""))
    if not release.startswith(app + "/releases/") or ".." in release:
        raise AdHocError("Firebase did not return a release for the uploaded IPA.")
    sha = os.environ.get("GITHUB_SHA", "local")
    firebase_call(
        session,
        "PATCH",
        "v1/" + release,
        params={"updateMask": "releaseNotes"},
        json={"releaseNotes": {"text": f"Ad Hoc build from {sha}"}},
    )
    firebase_call(
        session,
        "POST",
        "v1/" + release + ":distribute",
        json={"testerEmails": emails, "groupAliases": groups},
    )
    print(
        f"Uploaded Ad Hoc build {info.get('CFBundleShortVersionString', '')} "
        f"({info.get('CFBundleVersion', '')}) to Firebase App Distribution "
        f"for {len(emails)} tester(s) and {len(groups)} group(s)."
    )
    return release


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("prepare-firebase")
    sub.add_parser("mask-devices")
    reg = sub.add_parser("register-devices")
    reg.add_argument("bundles", nargs="+")
    profiles = sub.add_parser("verify-profiles")
    profiles.add_argument("--require-devices", action="store_true")
    up = sub.add_parser("upload")
    up.add_argument("ipa", type=Path)
    up.add_argument("bundles", nargs="+")
    args = parser.parse_args()
    try:
        if args.command == "prepare-firebase":
            data, _ = firebase_config()
            load_service_account()
            write_private(ROOT / "native-ios/RandomTimer/GoogleService-Info.plist", data)
            print("Firebase iOS configuration validated and written.")
        elif args.command == "mask-devices":
            raw = os.environ.get("IOS_ADHOC_DEVICE_UDIDS", "")
            mask([item for item in LIST_SEPARATOR_RE.split(raw) if item])
            devices = devices_from_env()
            print(f"Validated {len(devices)} device identifier(s).")
        elif args.command == "register-devices":
            register_devices(args.bundles)
        elif args.command == "verify-profiles":
            verify_profiles(json.load(sys.stdin), devices_from_env() if args.require_devices else None)
            print("Ad Hoc provisioning profiles verified.")
        elif args.command == "upload":
            upload(args.ipa, args.bundles)
    except AdHocError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
