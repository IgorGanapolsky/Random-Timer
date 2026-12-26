"""Tests for copying the project's GitHub Actions secrets into one Secret Manager entry."""

from __future__ import annotations

import base64
import json
import re
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import gcp_key_vault_sync as sync

WORKFLOW = REPO_ROOT / ".github/workflows/sync-keys-to-gcp-vault.yml"


def test_crc32c_matches_the_standard_check_value() -> None:
    assert sync.crc32c(b"123456789") == 0xE3069283


def test_bundle_keeps_values_and_lists_empty_names() -> None:
    payload, saved, empty = sync.build_bundle(
        ["B", "A", "C"], {"A": "one\ntwo", "B": "x", "C": "  "}
    )
    assert json.loads(payload) == {"A": "one\ntwo", "B": "x"}
    assert saved == ["A", "B"]
    assert empty == ["C"]


def test_bundle_refuses_nothing_to_save_and_oversize() -> None:
    with pytest.raises(SystemExit):
        sync.build_bundle(["A"], {})
    with pytest.raises(SystemExit):
        sync.build_bundle(["A"], {"A": "x" * (sync.MAX_BYTES + 1)})


def test_store_sends_checksum_and_requires_google_to_confirm_it() -> None:
    sent: dict = {}

    def post(url: str, token: str, body: dict) -> dict:
        sent.update(url=url, body=body)
        return {
            "name": "projects/1/secrets/s/versions/1",
            "clientSpecifiedPayloadChecksum": True,
        }

    assert sync.store("t", "p", "s", b"123456789", post=post).endswith("versions/1")
    assert sent["url"].endswith("/projects/p/secrets/s:addVersion")
    assert base64.b64decode(sent["body"]["payload"]["data"]) == b"123456789"
    assert sent["body"]["payload"]["dataCrc32c"] == str(0xE3069283)
    with pytest.raises(SystemExit):
        sync.store("t", "p", "s", b"x", post=lambda *_: {"name": "n"})


def test_output_never_contains_values(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sync, "KEY_NAMES", ("A", "B"))
    monkeypatch.setattr(sync, "mint_access_token", lambda _sa: "tok")
    monkeypatch.setattr(
        sync,
        "post_json",
        lambda *_: {
            "name": "projects/1/secrets/s/versions/1",
            "clientSpecifiedPayloadChecksum": True,
        },
    )
    sa = json.dumps({"client_email": "a@b", "private_key": "pk", "project_id": "p"})
    sync.main({"A": "very-private", "GCP_RT_SECRET_WRITER_SA_JSON": sa})
    out = capsys.readouterr()
    assert "very-private" not in out.out + out.err
    assert "Saved: A" in out.out
    assert "::warning::Empty in GitHub, not saved: B" in out.out


def test_workflow_is_manual_and_passes_exactly_the_listed_names() -> None:
    raw = WORKFLOW.read_text(encoding="utf-8")
    assert "\non:\n  workflow_dispatch:\n" in raw
    assert "schedule:" not in raw
    assert "push:" not in raw
    assert "\npermissions: {}\n" in raw
    pairs = re.findall(
        r"^\s+([A-Z0-9_]+): \$\{\{ secrets\.([A-Z0-9_]+) \}\}$", raw, re.MULTILINE
    )
    assert all(left == right for left, right in pairs)
    assert {left for left, _ in pairs} == {*sync.KEY_NAMES, sync.WRITER_ENV}


def test_personal_logins_and_browser_sessions_are_left_out() -> None:
    for name in (
        "FASTLANE_PASSWORD",
        "REDDIT_PASSWORD",
        "ASC_STORAGE_STATE_JSON",
        "PLAY_STORAGE_STATE_JSON",
    ):
        assert name not in sync.KEY_NAMES


def test_upload_credential_is_not_saved_in_the_bundle() -> None:
    assert sync.WRITER_ENV not in sync.KEY_NAMES
