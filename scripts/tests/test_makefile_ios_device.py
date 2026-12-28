from __future__ import annotations

import os
import stat
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _write_executable(path: Path, body: str) -> None:
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def _run_make_ios_device(
    tmp_path: Path,
    *,
    fail_step: str = "",
    device_id: str = "00008160-00080CDA02A00036",
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    log_file = tmp_path / "invocations.log"
    derived_dir = tmp_path / "derived"

    _write_executable(
        bin_dir / "xcodebuild",
        f"""#!/bin/sh
echo "xcodebuild $*" >> "{log_file}"
if [ "{fail_step}" = "build" ]; then
  echo "xcodebuild: simulated build failure" >&2
  exit 65
fi
mkdir -p "{derived_dir}/Build/Products/Debug-iphoneos/RandomTimer.app"
exit 0
""",
    )

    _write_executable(
        bin_dir / "xcrun",
        f"""#!/bin/sh
echo "xcrun $*" >> "{log_file}"
case "$*" in
  *"device info apps"*)
    if [ "{fail_step}" = "preflight" ]; then
      echo "developer mode is not enabled" >&2
      exit 1
    fi
    exit 0
    ;;
  *"device install app"*)
    if [ "{fail_step}" = "install" ]; then
      echo "simulated install failure" >&2
      exit 1
    fi
    exit 0
    ;;
  *"device process launch"*)
    if [ "{fail_step}" = "launch" ]; then
      echo "simulated launch failure" >&2
      exit 1
    fi
    exit 0
    ;;
esac
exit 0
""",
    )

    env = os.environ.copy()
    env["PATH"] = f"{bin_dir}:{env.get('PATH', '')}"
    env["IOS_DEVICE_ID"] = device_id
    env["IOS_DERIVED_DATA_PATH"] = str(derived_dir)

    proc = subprocess.run(
        ["make", "run-ios-device"],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    invocations = log_file.read_text(encoding="utf-8").splitlines() if log_file.exists() else []
    return proc, invocations


def test_run_ios_device_stops_on_preflight_failure(tmp_path: Path):
    proc, invocations = _run_make_ios_device(tmp_path, fail_step="preflight")

    assert proc.returncode != 0
    assert "✅ App running" not in proc.stdout
    assert len(invocations) == 1
    assert "device info apps --device 00008160-00080CDA02A00036" in invocations[0]


def test_run_ios_device_stops_on_build_failure(tmp_path: Path):
    proc, invocations = _run_make_ios_device(tmp_path, fail_step="build")

    assert proc.returncode != 0
    assert "✅ App running" not in proc.stdout
    assert not any("device install app" in line for line in invocations)
    assert not any("device process launch" in line for line in invocations)


def test_run_ios_device_stops_on_install_failure(tmp_path: Path):
    proc, invocations = _run_make_ios_device(tmp_path, fail_step="install")

    assert proc.returncode != 0
    assert "✅ App running" not in proc.stdout
    assert any("device install app" in line for line in invocations)
    assert not any("device process launch" in line for line in invocations)


def test_run_ios_device_stops_on_launch_failure(tmp_path: Path):
    proc, invocations = _run_make_ios_device(tmp_path, fail_step="launch")

    assert proc.returncode != 0
    assert "✅ App running" not in proc.stdout
    assert any("device process launch" in line for line in invocations)


def test_run_ios_device_pins_same_device_across_all_steps(tmp_path: Path):
    target = "UDID-TEST-12345"
    proc, invocations = _run_make_ios_device(tmp_path, device_id=target)

    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert f"✅ App running on {target}" in proc.stdout
    assert len(invocations) == 4
    assert f"device info apps --device {target}" in invocations[0]
    assert f"-destination id={target}" in invocations[1]
    assert f"device install app --device {target}" in invocations[2]
    assert f"device process launch --device {target} com.igorganapolsky.randomtimer" in invocations[3]
