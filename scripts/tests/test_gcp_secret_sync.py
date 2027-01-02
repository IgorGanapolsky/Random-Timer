"""Contract tests for the GCP Secret Manager iOS secret sync workflow."""

from __future__ import annotations

import ast
import textwrap
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_PATH = REPO_ROOT / ".github/workflows/sync-ios-secrets-to-gcp.yml"


def test_sync_ios_secrets_workflow_is_manual_only_and_least_privilege() -> None:
    raw = WORKFLOW_PATH.read_text(encoding="utf-8")

    assert "\non:\n  workflow_dispatch:\n" in raw
    assert "schedule:" not in raw
    assert "push:" not in raw
    assert "\npermissions: {}\n" in raw
    assert "timeout-minutes: 5" in raw
    assert "permissions:\n      contents: read" in raw
    assert "uses:" not in raw
    assert "GCP_RT_SECRET_WRITER_SA_JSON: ${{ secrets.GCP_RT_SECRET_WRITER_SA_JSON }}" in raw
    assert "GOOGLE_SERVICE_INFO_PLIST: ${{ secrets.GOOGLE_SERVICE_INFO_PLIST }}" in raw
    assert "POSTHOG_API_KEY: ${{ secrets.POSTHOG_API_KEY }}" in raw
    assert "random-timer-ios-google-service-info-plist" in raw
    assert "random-timer-ios-posthog-api-key" in raw
    assert "BUNDLE_ID" in raw
    assert "GOOGLE_APP_ID" in raw

    # Verify the embedded Python script parses cleanly.
    marker = "python3 - <<'PY'\n"
    assert marker in raw
    body = raw.split(marker, 1)[1].rsplit("\n          PY", 1)[0]
    ast.parse(textwrap.dedent(body))
