#!/usr/bin/env bash
# Prepares a Linux cloud agent (Google Antigravity reads .agents/environment.json)
# to run the Android unit tests. Needs Java 17+ and the Android command-line tools,
# which the Antigravity image already has. iOS needs a Mac: use GitHub Actions.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
SDK="${ANDROID_HOME:-/opt/android-sdk}"
SDKMANAGER="$SDK/cmdline-tools/latest/bin/sdkmanager"

if ! command -v java >/dev/null; then
  echo "Java is missing. Install JDK 21, then run this again." >&2
  exit 1
fi
if [ ! -x "$SDKMANAGER" ]; then
  echo "No sdkmanager at $SDKMANAGER. Set ANDROID_HOME to an Android SDK." >&2
  exit 1
fi

if [ ! -d "$SDK/platforms/android-36" ] || [ ! -d "$SDK/build-tools/36.0.0" ]; then
  SUDO=""
  [ -w "$SDK" ] || SUDO="sudo"
  # `yes` gets SIGPIPE when sdkmanager stops reading, so check sdkmanager's own exit code.
  set +o pipefail
  yes | $SUDO "$SDKMANAGER" --sdk_root="$SDK" "platforms;android-36" "build-tools;36.0.0" >/dev/null
  set -o pipefail
fi

# local.properties is gitignored. Keep any other keys that are already in it.
props="$REPO_ROOT/native-android/local.properties"
touch "$props"
{ grep -v '^sdk\.dir=' "$props" || true; echo "sdk.dir=$SDK"; } > "$props.new"
mv "$props.new" "$props"

echo "Android SDK ready at $SDK"
echo "Next: cd native-android && ./gradlew testDebugUnitTest"
