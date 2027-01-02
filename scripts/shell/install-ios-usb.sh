#!/usr/bin/env bash
# Fast incremental local build & USB/Wi-Fi install to a paired physical iPhone ($0).
# Used by Buildkite (queue: mac-local) and local agents to push fixes to Igor's iPhone
# in ~15-30s (vs 15-25 min TestFlight processing).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DERIVED_DATA="${RT_IOS_DERIVED_DATA:-${HOME}/.buildkite-agent/derived-data/RandomTimer}"
BUNDLE_ID="com.igorganapolsky.randomtimer"
LAUNCH_AFTER_INSTALL="${RT_LAUNCH_AFTER_INSTALL:-1}"

if ! command -v xcrun >/dev/null 2>&1; then
  echo "SKIP: xcrun not available on this host."
  exit 0
fi

DEVICE_UDID="${RT_IOS_DEVICE_UDID:-}"
if [ -z "$DEVICE_UDID" ]; then
  DEVICE_UDID="$(
    xcrun devicectl list devices 2>/dev/null \
      | awk '/available \(paired\)/ && /physical/ { for (i = 1; i <= NF; i++) if ($i ~ /^[0-9A-Fa-f-]{20,}$/) { print $i; exit } }' \
      || true
  )"
fi

if [ -z "$DEVICE_UDID" ]; then
  echo "SKIP: No paired physical iPhone currently available via xcrun devicectl."
  exit 0
fi

echo "Building RandomTimer incrementally for physical device ${DEVICE_UDID} (DerivedData: ${DERIVED_DATA})..."
mkdir -p "$DERIVED_DATA"
xcodebuild \
  -project "${REPO_ROOT}/native-ios/RandomTimer.xcodeproj" \
  -scheme RandomTimer \
  -configuration Debug \
  -destination "id=${DEVICE_UDID}" \
  -derivedDataPath "$DERIVED_DATA" \
  -allowProvisioningUpdates \
  build \
  -quiet

APP_PATH="${DERIVED_DATA}/Build/Products/Debug-iphoneos/RandomTimer.app"
if [ ! -d "$APP_PATH" ]; then
  echo "ERROR: Expected built app bundle missing at ${APP_PATH}" >&2
  exit 1
fi

echo "Installing ${APP_PATH} onto device ${DEVICE_UDID}..."
xcrun devicectl device install app --device "$DEVICE_UDID" "$APP_PATH"

if [ "$LAUNCH_AFTER_INSTALL" = "1" ]; then
  if ! xcrun devicectl device process launch --device "$DEVICE_UDID" --terminate-existing "$BUNDLE_ID" 2>/dev/null; then
    echo "NOTE: App installed cleanly; auto-launch skipped because iPhone screen is locked."
  fi
fi

echo "DONE: RandomTimer installed on device ${DEVICE_UDID}."
