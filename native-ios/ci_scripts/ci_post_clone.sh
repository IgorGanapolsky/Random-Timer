#!/bin/bash
set -euo pipefail

# Xcode Cloud post-clone hook for Random Timer iOS.
# Runs automatically in Xcode Cloud after cloning IgorGanapolsky/Random-Timer.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${CI_PRIMARY_REPOSITORY_PATH:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
IOS_DIR="${REPO_ROOT}/native-ios"
PBXPROJ="${IOS_DIR}/RandomTimer.xcodeproj/project.pbxproj"
ENTITLEMENTS="${IOS_DIR}/RandomTimer/RandomTimer.entitlements"
GOOGLE_PLIST="${IOS_DIR}/RandomTimer/GoogleService-Info.plist"

echo "[xcode-cloud] ci_post_clone starting"
echo "[xcode-cloud] REPO_ROOT=${REPO_ROOT}"
echo "[xcode-cloud] CI_BRANCH=${CI_BRANCH:-local} CI_COMMIT=${CI_COMMIT:-local} CI_BUILD_NUMBER=${CI_BUILD_NUMBER:-unset}"

# 1. Fail-fast entitlements guard (prevents unprovisioned Private Cloud Compute signing failure).
python3 - "${ENTITLEMENTS}" <<'PY'
import plistlib
import sys
from pathlib import Path

path = Path(sys.argv[1])
if not path.is_file():
    raise SystemExit(f"[xcode-cloud] ERROR: Missing entitlements file: {path}")

data = plistlib.loads(path.read_bytes())
if not isinstance(data, dict):
    raise SystemExit(f"[xcode-cloud] ERROR: Entitlements plist is not a dictionary: {path}")

forbidden = "com.apple.developer.private-cloud-compute"
if forbidden in data:
    raise SystemExit(
        f"[xcode-cloud] ERROR: Unprovisioned entitlement '{forbidden}' found in {path}. "
        "Remove it before archiving for TestFlight."
    )

groups = data.get("com.apple.security.application-groups") or []
if "group.com.iganapolsky.randomtimer" not in groups:
    raise SystemExit(
        "[xcode-cloud] ERROR: Missing required app group 'group.com.iganapolsky.randomtimer'."
    )

print("[xcode-cloud] Entitlements verified clean:", sorted(data.keys()))
PY

# 2. Optional Firebase GoogleService-Info.plist hydration from Xcode Cloud secret env vars.
if [[ -n "${GOOGLE_SERVICE_INFO_PLIST_B64:-}" ]]; then
  printf '%s' "${GOOGLE_SERVICE_INFO_PLIST_B64}" | tr -d '\n\r ' | base64 --decode > "${GOOGLE_PLIST}"
  echo "[xcode-cloud] Hydrated GoogleService-Info.plist from GOOGLE_SERVICE_INFO_PLIST_B64"
elif [[ -n "${GOOGLE_SERVICE_INFO_PLIST:-}" ]]; then
  printf '%s' "${GOOGLE_SERVICE_INFO_PLIST}" > "${GOOGLE_PLIST}"
  echo "[xcode-cloud] Hydrated GoogleService-Info.plist from GOOGLE_SERVICE_INFO_PLIST"
else
  echo "[xcode-cloud] GoogleService-Info.plist env not set; build phase will skip Firebase Crashlytics cleanly"
fi

if [[ -n "${POSTHOG_API_KEY:-}" ]]; then
  echo "[xcode-cloud] POSTHOG_API_KEY is configured in environment"
else
  echo "[xcode-cloud] POSTHOG_API_KEY not set in environment; using build setting default"
fi

# 3. Guarantee monotonic TestFlight build number above historical Fastlane builds (458+).
# Xcode Cloud starts CI_BUILD_NUMBER at 1 unless Next Build Number is raised in ASC.
# Adding XCODE_CLOUD_BUILD_NUMBER_BASE (default 500) when CI_BUILD_NUMBER < 500 ensures
# every archive has a unique CFBundleVersion > 458 across both app and widget targets.
if [[ -n "${CI_BUILD_NUMBER:-}" ]]; then
  BUILD_BASE="${XCODE_CLOUD_BUILD_NUMBER_BASE:-500}"
  python3 - "${PBXPROJ}" "${CI_BUILD_NUMBER}" "${BUILD_BASE}" <<'PY'
import re
import sys
from pathlib import Path

pbxproj = Path(sys.argv[1])
ci_build = int(sys.argv[2])
base = int(sys.argv[3])

text = pbxproj.read_text(encoding="utf-8")
existing = [int(m.group(1)) for m in re.finditer(r"CURRENT_PROJECT_VERSION = (\d+);", text)]
current_max = max(existing) if existing else 1
effective = ci_build if ci_build >= base else base + ci_build
if effective <= current_max:
    effective = current_max + ci_build

updated, count = re.subn(
    r"CURRENT_PROJECT_VERSION = \d+;",
    f"CURRENT_PROJECT_VERSION = {effective};",
    text,
)
if count == 0:
    raise SystemExit("[xcode-cloud] ERROR: No CURRENT_PROJECT_VERSION entries found in project.pbxproj")

pbxproj.write_text(updated, encoding="utf-8")
print(f"[xcode-cloud] Updated {count} CURRENT_PROJECT_VERSION entries -> {effective} (CI_BUILD_NUMBER={ci_build}, prev_max={current_max})")
PY
fi

# 4. Generate TestFlight "What to Test" notes at repository root so Igor sees exact changes on iPhone.
TESTFLIGHT_DIR="${REPO_ROOT}/TestFlight"
mkdir -p "${TESTFLIGHT_DIR}"
NOTES_FILE="${TESTFLIGHT_DIR}/WhatToTest.en-US.txt"
SHORT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo "${CI_COMMIT:-unknown}")"
BRANCH_NAME="${CI_BRANCH:-$(git -C "${REPO_ROOT}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo 'develop')}"
RECENT_COMMITS="$(git -C "${REPO_ROOT}" log -5 --pretty=format:'- %s (%h)' 2>/dev/null || echo '- Automated Xcode Cloud build')"

cat > "${NOTES_FILE}" <<EOF
Random Timer TestFlight Build (${BRANCH_NAME} @ ${SHORT_SHA})
Xcode Cloud Build #${CI_BUILD_NUMBER:-local}

Recent changes:
${RECENT_COMMITS}
EOF

echo "[xcode-cloud] Wrote TestFlight release notes to ${NOTES_FILE}"
echo "[xcode-cloud] ci_post_clone completed successfully"
