#!/bin/bash
set -euo pipefail

# Xcode Cloud post-xcodebuild hook for Random Timer iOS.
# Refreshes TestFlight/WhatToTest.en-US.txt after archive creation so TestFlight
# attaches exact commit and build details before distributing to Internal Testers.

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="${CI_PRIMARY_REPOSITORY_PATH:-$(cd "${SCRIPT_DIR}/../.." && pwd)}"

IOS_DIR="${REPO_ROOT}/native-ios"

echo "[xcode-cloud] ci_post_xcodebuild starting (action=${CI_XCODEBUILD_ACTION:-local})"

if [[ -n "${CI_APP_STORE_SIGNED_APP_PATH:-}" && -d "${CI_APP_STORE_SIGNED_APP_PATH}" ]]; then
  SHORT_SHA="$(git -C "${REPO_ROOT}" rev-parse --short HEAD 2>/dev/null || echo "${CI_COMMIT:-unknown}")"
  BRANCH_NAME="${CI_BRANCH:-develop}"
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
    echo "[xcode-cloud] Refreshed TestFlight notes at ${NOTES_FILE}"
  done
fi

echo "[xcode-cloud] ci_post_xcodebuild completed"
