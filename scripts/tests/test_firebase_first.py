"""Exercise the real dispatch decision without approvals, credentials or network."""
import os
from pathlib import Path
import subprocess

import pytest
import yaml

WORKFLOWS = Path(__file__).resolve().parents[2] / ".github/workflows"
SHA = "a" * 40


def workflow(name):
    return yaml.load((WORKFLOWS / (name + ".yml")).read_text(), Loader=yaml.BaseLoader)


def decide(tmp_path, *, event="workflow_dispatch", target="", branch="develop", resolved=SHA):
    gate = workflow("internal-distribution")["jobs"]["gate"]
    step = next(s for s in gate["steps"] if s.get("id") == "decide")
    out = tmp_path / "decision"
    env = {
        "PATH": os.defpath, "INPUT_TARGET": target, "INPUT_REF": "", "GITHUB_SHA_VALUE": SHA,
        "GITHUB_REF_NAME_VALUE": branch, "GITHUB_REF": "refs/heads/" + branch,
        "RESOLVED_SHA": resolved, "EVENT_NAME": event, "GITHUB_OUTPUT": str(out),
    }
    result = subprocess.run(["bash", "-c", step["run"]], capture_output=True, text=True, env=env)
    fields = dict(line.split("=", 1) for line in out.read_text().splitlines()) if out.exists() else {}
    return result, fields


@pytest.mark.parametrize("target", ["", "firebase", "ios_firebase", "android_firebase", "ios", "android_play", "all_safe", "all"])
def test_manual_routing(tmp_path, target):
    result, fields = decide(tmp_path, target=target)
    assert result.returncode == 0, result.stderr
    assert fields["should_run"] == "true"
    assert fields["sha"] == SHA
    assert fields["target"] == (target or "firebase")


@pytest.mark.parametrize("branch,resolved", [("feature/a", SHA), ("develop", "b" * 40), ("main", SHA)])
@pytest.mark.parametrize("target", ["", "ios_firebase", "android_firebase"])
def test_disallow_unreviewed_firebase_revision(tmp_path, branch, resolved, target):
    result, fields = decide(tmp_path, target=target, branch=branch, resolved=resolved)
    assert result.returncode != 0
    assert fields.get("should_run") != "true"


@pytest.mark.parametrize("branch", ["develop", "main"])
def test_existing_automatic_release_trigger_stays_separate(tmp_path, branch):
    result, fields = decide(tmp_path, event="push", branch=branch)
    assert result.returncode == 0
    assert fields["target"] == "all"


def test_platforms_independent_and_protected():
    source = workflow("internal-distribution")
    assert source["on"]["workflow_dispatch"]["inputs"]["target"]["default"] == "firebase"
    jobs = source["jobs"]
    ios = jobs["ios-firebase-internal"]
    assert ios["needs"] == ["gate"] and ios["with"] == {"distribute": "true"}
    assert "workflow_dispatch" in ios["if"] and "== 'firebase'" in ios["if"]
    assert "== 'firebase'" not in jobs["ios-testflight-signoff"]["if"]
    assert "== 'firebase'" not in jobs["android-play-internal"]["if"]
    assert jobs["android-firebase-signoff"]["environment"] == "firebase-signoff"
    assert jobs["android-firebase-internal"]["needs"] == ["gate", "android-firebase-signoff"]
    for name in ("android-firebase-signoff", "android-firebase-internal"):
        assert "== 'firebase'" in jobs[name]["if"]
    build = workflow("ios-firebase-adhoc")
    assert ios["uses"] == "./.github/workflows/ios-firebase-adhoc.yml"
    assert set(ios["secrets"]) == set(build["on"]["workflow_call"]["secrets"])
    assert build["on"]["workflow_call"]["inputs"]["distribute"]["default"] == "false"
    assert "inputs" not in (build["on"]["workflow_dispatch"] or {})
    dist = build["jobs"]["distribute"]
    assert dist["needs"] == "preflight" and dist["environment"] == "firebase-signoff"
    assert "inputs.distribute == true" in dist["if"]
    assert "needs.preflight.result == 'success'" in dist["if"]
    assert "timer_delivery_health.py ios" in build["jobs"]["preflight"]["steps"][-1]["run"]


def test_read_only_daily_routines():
    audit = workflow("timer-delivery-health")
    assert audit["permissions"] == {"contents": "read"}
    assert set(audit["on"]) == {"schedule", "workflow_dispatch"}
    assert set(audit["jobs"]) == {"firebase", "watch"}
    for mode, job in audit["jobs"].items():
        assert "refs/heads/develop" in job["if"]
        assert job["steps"][-1]["run"] == "python scripts/timer_delivery_health.py " + mode
        assert "environment" not in job
        assert all("upload" not in str(step.get("uses", "")) for step in job["steps"])
