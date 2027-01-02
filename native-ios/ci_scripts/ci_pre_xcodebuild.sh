#!/bin/bash
set -euo pipefail

# Xcode Cloud pre-xcodebuild verification hook for Random Timer iOS.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${CI_PRIMARY_REPOSITORY_PATH:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"
IOS_DIR="${REPO_ROOT}/native-ios"
PBXPROJ="${IOS_DIR}/RandomTimer.xcodeproj/project.pbxproj"

echo "[xcode-cloud] ci_pre_xcodebuild starting"
xcodebuild -version || true
echo "[xcode-cloud] Workflow=${CI_WORKFLOW:-local} Action=${CI_XCODEBUILD_ACTION:-local} Branch=${CI_BRANCH:-local}"

# Verify app, widget & watch targets share identical MARKETING_VERSION and CURRENT_PROJECT_VERSION,
# and all Info.plist files declare ITSAppUsesNonExemptEncryption=false so TestFlight never
# stalls on Missing Compliance.
python3 - "${PBXPROJ}" "${IOS_DIR}/RandomTimer/Info.plist" "${IOS_DIR}/RandomTimerWidget/Info.plist" \
  "${IOS_DIR}/RandomTimerWatch/Info.plist" <<'PY'
import plistlib
import re
import sys
from pathlib import Path

pbxproj = Path(sys.argv[1]).read_text(encoding="utf-8")
marketing = sorted(set(re.findall(r"MARKETING_VERSION = ([^;]+);", pbxproj)))
builds = sorted(set(re.findall(r"CURRENT_PROJECT_VERSION = (\d+);", pbxproj)))

if len(marketing) != 1:
    raise SystemExit(f"[xcode-cloud] ERROR: Mismatched MARKETING_VERSION across targets: {marketing}")
if len(builds) != 1:
    raise SystemExit(f"[xcode-cloud] ERROR: Mismatched CURRENT_PROJECT_VERSION across targets: {builds}")

for plist_arg in sys.argv[2:]:
    p = Path(plist_arg)
    data = plistlib.loads(p.read_bytes())
    if data.get("ITSAppUsesNonExemptEncryption") is not False:
        raise SystemExit(
            f"[xcode-cloud] ERROR: {p} must set ITSAppUsesNonExemptEncryption=false "
            "to avoid TestFlight Missing Compliance blocks."
        )

print(
    f"[xcode-cloud] Verified version parity: MARKETING_VERSION={marketing[0]} "
    f"CURRENT_PROJECT_VERSION={builds[0]} and export compliance=false"
)
PY

echo "[xcode-cloud] ci_pre_xcodebuild completed successfully"
