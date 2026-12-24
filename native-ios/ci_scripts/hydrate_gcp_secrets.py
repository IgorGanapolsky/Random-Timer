#!/usr/bin/env python3
"""Hydrate Firebase GoogleService-Info.plist and POSTHOG_API_KEY from GCP Secret Manager.

Uses only Python 3 standard library + system OpenSSL/LibreSSL so it runs with zero
external package installs inside Apple Xcode Cloud post-clone hooks.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import plistlib
import re
import shutil
import subprocess
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any
from xml.parsers.expat import ExpatError

DEFAULT_PLIST_SECRET = "random-timer-ios-google-service-info-plist"
DEFAULT_POSTHOG_SECRET = "random-timer-ios-posthog-api-key"
DEFAULT_EXPECTED_BUNDLE_ID = "com.igorganapolsky.randomtimer"
GOOGLE_OAUTH_TOKEN_URI = "https://oauth2.googleapis.com/token"
CLOUD_PLATFORM_SCOPE = "https://www.googleapis.com/auth/cloud-platform"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def load_service_account_from_env(env: dict[str, str] | None = None) -> dict[str, Any]:
    source = env if env is not None else os.environ
    raw_b64 = source.get("GCP_XCODE_CLOUD_SA_JSON_B64", "").strip()
    raw_json = source.get("GCP_XCODE_CLOUD_SA_JSON", "").strip()

    if raw_b64:
        try:
            decoded = base64.b64decode(re.sub(r"\s+", "", raw_b64), validate=True).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            raise SystemExit("[xcode-cloud] ERROR: GCP_XCODE_CLOUD_SA_JSON_B64 is not valid base64 UTF-8") from None
    elif raw_json:
        decoded = raw_json
    else:
        raise SystemExit("[xcode-cloud] ERROR: Missing GCP_XCODE_CLOUD_SA_JSON_B64 / GCP_XCODE_CLOUD_SA_JSON")

    try:
        sa = json.loads(decoded)
    except json.JSONDecodeError:
        raise SystemExit("[xcode-cloud] ERROR: GCP service account credential is not valid JSON") from None

    if not isinstance(sa, dict):
        raise SystemExit("[xcode-cloud] ERROR: GCP service account credential must be a JSON object")

    for field in ("client_email", "private_key", "project_id"):
        value = sa.get(field)
        if not isinstance(value, str) or not value.strip():
            raise SystemExit(f"[xcode-cloud] ERROR: GCP service account JSON missing field '{field}'")

    return sa


def mint_access_token(sa: dict[str, Any], *, timeout: int = 30) -> str:
    openssl_bin = shutil.which("openssl") or "/usr/bin/openssl"
    token_uri = str(sa.get("token_uri") or GOOGLE_OAUTH_TOKEN_URI)
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    claims = _b64url(
        json.dumps(
            {
                "iss": sa["client_email"],
                "scope": CLOUD_PLATFORM_SCOPE,
                "aud": token_uri,
                "iat": now,
                "exp": now + 300,
            },
            separators=(",", ":"),
        ).encode("utf-8")
    )
    signing_input = f"{header}.{claims}".encode("ascii")

    with tempfile.TemporaryDirectory(prefix="xc_gcp_sa_") as tmpdir:
        key_path = Path(tmpdir) / "sa.pem"
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(sa["private_key"])
        try:
            proc = subprocess.run(
                [openssl_bin, "dgst", "-sha256", "-sign", str(key_path)],
                input=signing_input,
                capture_output=True,
                check=True,
                timeout=timeout,
            )
        except (OSError, subprocess.SubprocessError):
            raise SystemExit("[xcode-cloud] ERROR: OpenSSL failed to sign GCP OAuth JWT assertion") from None

    assertion = f"{header}.{claims}.{_b64url(proc.stdout)}"
    body = urllib.parse.urlencode(
        {
            "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
            "assertion": assertion,
        }
    ).encode("ascii")
    req = urllib.request.Request(
        token_uri,
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(f"[xcode-cloud] ERROR: GCP OAuth token exchange failed (HTTP {exc.code})") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        raise SystemExit("[xcode-cloud] ERROR: GCP OAuth token exchange failed (network or decode error)") from None

    token = payload.get("access_token")
    if not isinstance(token, str) or not token:
        raise SystemExit("[xcode-cloud] ERROR: GCP OAuth token response omitted access_token")
    return token


def access_secret_latest(token: str, project_id: str, secret_id: str, *, timeout: int = 30) -> bytes:
    url = (
        f"https://secretmanager.googleapis.com/v1/projects/"
        f"{urllib.parse.quote(project_id, safe='')}/secrets/"
        f"{urllib.parse.quote(secret_id, safe='')}/versions/latest:access"
    )
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {token}"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(
            f"[xcode-cloud] ERROR: GCP Secret Manager access failed for '{secret_id}' (HTTP {exc.code})"
        ) from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, UnicodeDecodeError):
        raise SystemExit(
            f"[xcode-cloud] ERROR: GCP Secret Manager access failed for '{secret_id}' (network or decode error)"
        ) from None

    encoded = (payload.get("payload") or {}).get("data")
    if not isinstance(encoded, str) or not encoded:
        raise SystemExit(f"[xcode-cloud] ERROR: GCP Secret Manager returned empty payload for '{secret_id}'")
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError:
        raise SystemExit(f"[xcode-cloud] ERROR: GCP Secret Manager returned invalid base64 for '{secret_id}'") from None


def write_validated_google_plist(plist_path: Path, raw_bytes: bytes, *, expected_bundle_id: str) -> None:
    try:
        parsed = plistlib.loads(raw_bytes)
    except (ValueError, plistlib.InvalidFileException, ExpatError):
        raise SystemExit("[xcode-cloud] ERROR: Fetched GoogleService-Info.plist is not a valid plist") from None

    if not isinstance(parsed, dict):
        raise SystemExit("[xcode-cloud] ERROR: Fetched GoogleService-Info.plist must be a dictionary")
    if parsed.get("BUNDLE_ID") != expected_bundle_id:
        raise SystemExit(
            f"[xcode-cloud] ERROR: Fetched GoogleService-Info.plist BUNDLE_ID does not match '{expected_bundle_id}'"
        )
    if not re.fullmatch(r"1:[0-9]+:ios:[a-fA-F0-9]+", str(parsed.get("GOOGLE_APP_ID", ""))):
        raise SystemExit("[xcode-cloud] ERROR: Fetched GoogleService-Info.plist missing valid iOS GOOGLE_APP_ID")

    plist_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = plist_path.with_suffix(".plist.tmp")
    fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(raw_bytes)
        os.replace(tmp_path, plist_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def inject_posthog_key_in_pbxproj(pbxproj_path: Path, key: str) -> int:
    cleaned = key.strip()
    if not cleaned or not re.fullmatch(r"[A-Za-z0-9._-]+", cleaned):
        raise SystemExit("[xcode-cloud] ERROR: Fetched POSTHOG_API_KEY is empty or contains invalid characters")

    text = pbxproj_path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'POSTHOG_API_KEY = "\$\(POSTHOG_API_KEY\)";',
        lambda _match: f'POSTHOG_API_KEY = "{cleaned}";',
        text,
    )
    if count < 2:
        raise SystemExit(
            f"[xcode-cloud] ERROR: Expected at least 2 POSTHOG_API_KEY placeholders in {pbxproj_path}, updated {count}"
        )
    pbxproj_path.write_text(updated, encoding="utf-8")
    return count


def hydrate(
    *,
    plist_path: Path,
    pbxproj_path: Path,
    project_id: str | None = None,
    plist_secret: str = DEFAULT_PLIST_SECRET,
    posthog_secret: str = DEFAULT_POSTHOG_SECRET,
    expected_bundle_id: str = DEFAULT_EXPECTED_BUNDLE_ID,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    source = env if env is not None else os.environ
    need_plist = not plist_path.is_file()
    need_posthog = not source.get("POSTHOG_API_KEY", "").strip()

    if not need_plist and not need_posthog:
        return {"hydrated_plist": False, "hydrated_posthog": False}

    sa = load_service_account_from_env(source)
    effective_project = (project_id or source.get("GCP_SECRET_PROJECT_ID") or sa["project_id"]).strip()
    token = mint_access_token(sa)

    result: dict[str, Any] = {"hydrated_plist": False, "hydrated_posthog": False, "project_id": effective_project}

    if need_plist:
        plist_bytes = access_secret_latest(token, effective_project, plist_secret)
        write_validated_google_plist(plist_path, plist_bytes, expected_bundle_id=expected_bundle_id)
        result["hydrated_plist"] = True
        result["plist_bytes"] = len(plist_bytes)
        print(
            f"[xcode-cloud] Hydrated GoogleService-Info.plist from GCP Secret Manager "
            f"(bundle_id={expected_bundle_id}, bytes={len(plist_bytes)})"
        )

    if need_posthog:
        posthog_bytes = access_secret_latest(token, effective_project, posthog_secret)
        try:
            posthog_key = posthog_bytes.decode("utf-8").strip()
        except UnicodeDecodeError:
            raise SystemExit("[xcode-cloud] ERROR: Fetched POSTHOG_API_KEY is not valid UTF-8") from None
        entries = inject_posthog_key_in_pbxproj(pbxproj_path, posthog_key)
        result["hydrated_posthog"] = True
        result["posthog_entries"] = entries
        print(
            f"[xcode-cloud] Configured POSTHOG_API_KEY in project.pbxproj from GCP Secret Manager "
            f"(entries={entries}, len={len(posthog_key)})"
        )

    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Hydrate Xcode Cloud iOS secrets from GCP Secret Manager")
    parser.add_argument("--plist", required=True, type=Path, help="Destination path for GoogleService-Info.plist")
    parser.add_argument("--pbxproj", required=True, type=Path, help="Path to RandomTimer.xcodeproj/project.pbxproj")
    parser.add_argument("--project", default=None, help="Override GCP project ID")
    parser.add_argument(
        "--plist-secret",
        default=os.environ.get("GCP_GOOGLE_PLIST_SECRET", DEFAULT_PLIST_SECRET),
        help="GCP Secret Manager name for GoogleService-Info.plist",
    )
    parser.add_argument(
        "--posthog-secret",
        default=os.environ.get("GCP_POSTHOG_SECRET", DEFAULT_POSTHOG_SECRET),
        help="GCP Secret Manager name for POSTHOG_API_KEY",
    )
    parser.add_argument(
        "--expected-bundle-id",
        default=DEFAULT_EXPECTED_BUNDLE_ID,
        help="Expected Firebase BUNDLE_ID inside GoogleService-Info.plist",
    )
    args = parser.parse_args(argv)
    hydrate(
        plist_path=args.plist,
        pbxproj_path=args.pbxproj,
        project_id=args.project,
        plist_secret=args.plist_secret,
        posthog_secret=args.posthog_secret,
        expected_bundle_id=args.expected_bundle_id,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
