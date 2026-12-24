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

# 2. Optional Firebase GoogleService-Info.plist + POSTHOG_API_KEY hydration from env vars or GCP Secret Manager.
if [[ -n "${GOOGLE_SERVICE_INFO_PLIST_B64:-}" ]]; then
  printf '%s' "${GOOGLE_SERVICE_INFO_PLIST_B64}" | tr -d '\n\r ' | base64 --decode > "${GOOGLE_PLIST}"
  echo "[xcode-cloud] Hydrated GoogleService-Info.plist from GOOGLE_SERVICE_INFO_PLIST_B64"
elif [[ -n "${GOOGLE_SERVICE_INFO_PLIST:-}" ]]; then
  printf '%s' "${GOOGLE_SERVICE_INFO_PLIST}" > "${GOOGLE_PLIST}"
  echo "[xcode-cloud] Hydrated GoogleService-Info.plist from GOOGLE_SERVICE_INFO_PLIST"
fi

if [[ -n "${GCP_XCODE_CLOUD_SA_JSON_B64:-}" || -n "${GCP_XCODE_CLOUD_SA_JSON:-}" ]]; then
  if [[ ! -f "${GOOGLE_PLIST}" || -z "${POSTHOG_API_KEY:-}" ]]; then
    python3 "${SCRIPT_DIR}/hydrate_gcp_secrets.py" \
      --plist "${GOOGLE_PLIST}" \
      --pbxproj "${PBXPROJ}"
  fi
fi

if [[ ! -f "${GOOGLE_PLIST}" ]]; then
  echo "[xcode-cloud] GoogleService-Info.plist env not set; build phase will skip Firebase Crashlytics cleanly"
fi

if [[ -n "${POSTHOG_API_KEY:-}" ]]; then
  echo "[xcode-cloud] POSTHOG_API_KEY is configured in environment"
elif [[ -z "${GCP_XCODE_CLOUD_SA_JSON_B64:-}" && -z "${GCP_XCODE_CLOUD_SA_JSON:-}" ]]; then
  echo "[xcode-cloud] POSTHOG_API_KEY not set in environment; using build setting default"
fi

# 3. Guarantee monotonic TestFlight build number above historical Fastlane builds (458+).
# Always offset CI_BUILD_NUMBER by XCODE_CLOUD_BUILD_NUMBER_BASE (default 500) so the
# mapping (1 -> 501, 499 -> 999, 500 -> 1000, ...) is strictly monotonic across all runs.
if [[ -n "${CI_BUILD_NUMBER:-}" ]]; then
  BUILD_BASE="${XCODE_CLOUD_BUILD_NUMBER_BASE:-500}"
  python3 - "${PBXPROJ}" "${CI_BUILD_NUMBER}" "${BUILD_BASE}" <<'PY'
import re
import sys
from pathlib import Path

pbxproj = Path(sys.argv[1])
ci_build = int(sys.argv[2])
base = int(sys.argv[3])
if ci_build <= 0:
    raise SystemExit(f"[xcode-cloud] ERROR: CI_BUILD_NUMBER must be positive, got {ci_build}")

text = pbxproj.read_text(encoding="utf-8")
existing = [int(m.group(1)) for m in re.finditer(r"CURRENT_PROJECT_VERSION = (\d+);", text)]
current_max = max(existing) if existing else 0
effective = max(base, current_max) + ci_build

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

# 4. Generate TestFlight "What to Test" notes beside RandomTimer.xcodeproj (Apple's documented
# location for subdirectory projects: native-ios/TestFlight/WhatToTest.en-US.txt) plus repo root.
SHORT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo "${CI_COMMIT:-unknown}")"
BRANCH_NAME="${CI_BRANCH:-$(git -C "${REPO_ROOT}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo 'develop')}"
RECENT_COMMITS="$(git -C "${REPO_ROOT}" log -5 --pretty=format:'- %s (%h)' 2>/dev/null || echo '- Automated Xcode Cloud build')"

for TESTFLIGHT_DIR in "${IOS_DIR}/TestFlight" "${REPO_ROOT}/TestFlight"; do
  mkdir -p "${TESTFLIGHT_DIR}"
  NOTES_FILE="${TESTFLIGHT_DIR}/WhatToTest.en-US.txt"
  cat > "${NOTES_FILE}" <<EOF
Random Timer TestFlight Build (${BRANCH_NAME} @ ${SHORT_SHA})
Xcode Cloud Build #${CI_BUILD_NUMBER:-local}

Recent changes:
${RECENT_COMMITS}
EOF
  echo "[xcode-cloud] Wrote TestFlight release notes to ${NOTES_FILE}"
done
echo "[xcode-cloud] ci_post_clone completed successfully"
