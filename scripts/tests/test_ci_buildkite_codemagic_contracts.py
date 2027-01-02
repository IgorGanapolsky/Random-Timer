"""Contract tests enforcing $0 spend and security invariants on Buildkite and Codemagic configs."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILDKITE_PIPELINE = REPO_ROOT / ".buildkite" / "pipeline.yml"
CODEMAGIC_CONFIG = REPO_ROOT / "codemagic.yaml"

SECRET_LIKE_PATTERNS = [
    re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
]


def test_buildkite_pipeline_pinned_to_mac_local_zero_spend() -> None:
    assert BUILDKITE_PIPELINE.exists(), "Missing .buildkite/pipeline.yml"
    raw = BUILDKITE_PIPELINE.read_text(encoding="utf-8")
    for pattern in SECRET_LIKE_PATTERNS:
        assert not pattern.search(raw), f"Secret-like token found in {BUILDKITE_PIPELINE}"
    assert "~/workspace" not in raw and "/workspace/projects" not in raw

    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    steps = data.get("steps")
    assert isinstance(steps, list) and len(steps) >= 3

    command_steps = [s for s in steps if isinstance(s, dict) and ("command" in s or "commands" in s)]
    assert command_steps, "Buildkite pipeline must define command steps"
    for step in command_steps:
        agents = step.get("agents")
        assert isinstance(agents, dict), f"Step {step.get('label')} must pin agents dict"
        assert agents.get("queue") == "mac-local", f"Step {step.get('label')} must pin queue=mac-local ($0 self-hosted)"
        assert agents.get("os") == "macos"
        assert agents.get("arch") == "arm64"


def test_codemagic_config_enforces_free_tier_budget_guards() -> None:
    assert CODEMAGIC_CONFIG.exists(), "Missing codemagic.yaml"
    raw = CODEMAGIC_CONFIG.read_text(encoding="utf-8")
    for pattern in SECRET_LIKE_PATTERNS:
        assert not pattern.search(raw), f"Secret-like token found in {CODEMAGIC_CONFIG}"
    assert "~/workspace" not in raw and "/workspace/projects" not in raw

    data = yaml.safe_load(raw)
    assert isinstance(data, dict)
    workflows = data.get("workflows")
    assert isinstance(workflows, dict) and {"ios-fast-verify", "ios-release-testflight", "android-release-play"}.issubset(
        workflows.keys()
    )

    for wf_id, wf in workflows.items():
        assert wf.get("instance_type") == "mac_mini_m2", f"{wf_id} must use mac_mini_m2 free tier"
        max_dur = wf.get("max_build_duration")
        assert isinstance(max_dur, int) and 1 <= max_dur <= 25, f"{wf_id} must cap max_build_duration <= 25 min"
        triggering = wf.get("triggering") or {}
        assert triggering.get("cancel_previous_builds") is True, f"{wf_id} must enable cancel_previous_builds"
        events = set(triggering.get("events") or [])
        assert "pull_request" not in events, f"{wf_id} must not auto-trigger on pull_request (protects 250 min/mo free cap)"
        assert "push" not in events, f"{wf_id} must not auto-trigger on branch push (protects 250 min/mo free cap)"

    ios_release = workflows["ios-release-testflight"]
    asc_pub = (ios_release.get("publishing") or {}).get("app_store_connect") or {}
    assert asc_pub.get("submit_to_app_store") is False, "Never auto-submit to App Review without signoff"
