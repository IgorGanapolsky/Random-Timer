#!/usr/bin/env python3
"""Copy the project's GitHub Actions secrets into one Google Secret Manager entry.

GitHub never shows a saved secret again, so this keeps a readable, encrypted copy that
only the Google Cloud project owner can open. All keys go into one JSON entry because
Secret Manager bills per stored version. Only names are printed, never values.

Left out on purpose: personal login passwords, saved browser sessions and the upload
credential itself, so reading the entry never grants write access.
"""

from __future__ import annotations

import base64
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "native-ios" / "ci_scripts")
)

from hydrate_gcp_secrets import mint_access_token

SECRET_ID = "random-timer-all-keys"
MAX_BYTES = 64 * 1024  # Secret Manager's limit for one version.
WRITER_ENV = "GCP_RT_SECRET_WRITER_SA_JSON"

KEY_NAMES = (
    "ADMIN_TOKEN",
    "ANDROID_KEYSTORE_BASE64",
    "ANTHROPIC_API_KEY",
    "APPLE_ADS_CLIENT_ID",
    "APPLE_ADS_KEY_ID",
    "APPLE_ADS_ORG_ID",
    "APPLE_ADS_PRIVATE_KEY",
    "APPLE_ADS_TEAM_ID",
    "APPLE_TEAM_ID",
    "APPSTORE_ISSUER_ID",
    "APPSTORE_KEY_ID",
    "APPSTORE_PRIVATE_KEY",
    "APPSTORE_VENDOR_NUMBER",
    "APP_STORE_CONNECT_API_KEY_ISSUER_ID",
    "APP_STORE_CONNECT_KEY_B64",
    "APP_STORE_CONNECT_KEY_ID",
    "CLOUDFLARE_ACCOUNT_ID",
    "CLOUDFLARE_API_TOKEN",
    "CLOUDFLARE_KV_NAMESPACE_ID",
    "CODECOV_TOKEN",
    "CRASHLYTICS_SERVICE_ACCOUNT_JSON",
    "DEVTO_API_KEY",
    "ELEVENLABS_API_KEY",
    "FASTLANE_APPLE_APPLICATION_SPECIFIC_PASSWORD",
    "FIREBASE_ANDROID_APP_ID",
    "FIREBASE_SERVICE_ACCOUNT_JSON",
    "FREESOUND_API_TOKEN",
    "GEMINI_API_KEY",
    "GITGUARDIAN_API_KEY",
    "GMSAAS_APITOKEN",
    "GOOGLE_ADS_ACCOUNT",
    "GOOGLE_ADS_CLIENT_ID",
    "GOOGLE_ADS_CLIENT_SECRET",
    "GOOGLE_ADS_DEV_API_KEY",
    "GOOGLE_ADS_REFRESH_TOKEN",
    "GOOGLE_PLAY_JSON_KEY",
    "GOOGLE_SERVICES_JSON",
    "GOOGLE_SERVICE_INFO_PLIST",
    "INSFORGE_API_BASE_URL",
    "INSFORGE_API_KEY",
    "KEYSTORE_PASSWORD",
    "KEY_ALIAS",
    "KEY_PASSWORD",
    "MATCH_GIT_BASIC_AUTHORIZATION",
    "MATCH_GIT_URL",
    "MATCH_PASSWORD",
    "PERPLEXITY_API_KEY",
    "POSTHOG_API_KEY",
    "POSTHOG_PERSONAL_API_KEY",
    "POSTHOG_PROJECT_API_KEY",
    "POSTHOG_PROJECT_ID",
    "PROJECT_PAT",
    "PROJECT_TOKEN",
    "REDDIT_CLIENT_ID",
    "REDDIT_CLIENT_SECRET",
    "SENTRY_AUTH_TOKEN",
    "SNYK_TOKEN",
    "SONAR_TOKEN",
    "XAI_API_KEY",
    "X_ACCESS_TOKEN",
    "X_ACCESS_TOKEN_SECRET",
    "X_API_KEY",
    "X_API_SECRET",
    "X_BEARER_TOKEN",
    "ZERNIO_API_KEY",
)

PostJson = Callable[[str, str, dict], dict]


def crc32c(data: bytes) -> int:
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return crc ^ 0xFFFFFFFF


def build_bundle(
    names: Iterable[str], env: Mapping[str, str]
) -> tuple[bytes, list[str], list[str]]:
    ordered = sorted(names)
    values = {name: env[name] for name in ordered if env.get(name, "").strip()}
    if not values:
        raise SystemExit("::error::No key has a value; nothing was saved")
    payload = json.dumps(values, indent=1, sort_keys=True).encode("utf-8")
    if len(payload) > MAX_BYTES:
        raise SystemExit(
            f"::error::The keys take {len(payload)} bytes; the limit is {MAX_BYTES}"
        )
    return payload, list(values), [name for name in ordered if name not in values]


def post_json(url: str, token: str, body: dict) -> dict:
    req = urllib.request.Request(
        url,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise SystemExit(
            f"::error::Secret Manager refused the save (HTTP {exc.code})"
        ) from None


def store(
    token: str,
    project_id: str,
    secret_id: str,
    payload: bytes,
    *,
    post: PostJson | None = None,
) -> str:
    url = (
        "https://secretmanager.googleapis.com/v1/projects/"
        f"{urllib.parse.quote(project_id, safe='')}/secrets/{urllib.parse.quote(secret_id, safe='')}:addVersion"
    )
    body = {
        "payload": {
            "data": base64.b64encode(payload).decode("ascii"),
            "dataCrc32c": str(crc32c(payload)),
        }
    }
    result = (post or post_json)(url, token, body)
    if result.get("clientSpecifiedPayloadChecksum") is not True:
        raise SystemExit(
            "::error::Google did not confirm the checksum of the saved keys"
        )
    return str(result["name"])


def main(env: Mapping[str, str] | None = None) -> int:
    source = os.environ if env is None else env
    try:
        writer = json.loads(source.get(WRITER_ENV, ""))
    except json.JSONDecodeError:
        raise SystemExit(
            f"::error::{WRITER_ENV} is missing or not valid JSON"
        ) from None

    payload, saved, empty = build_bundle(KEY_NAMES, source)
    version = store(mint_access_token(writer), writer["project_id"], SECRET_ID, payload)
    print(
        f"Stored {len(saved)} keys in {version} ({len(payload)} bytes, checksum confirmed by Google)"
    )
    print("Saved: " + ", ".join(saved))
    if empty:
        print("::warning::Empty in GitHub, not saved: " + ", ".join(empty))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
