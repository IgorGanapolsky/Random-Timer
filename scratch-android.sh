#!/usr/bin/env bash
set -u
if [ "$1" = connected ]; then exec sh scripts/device-tests/ci-connected-all.sh; fi
mkdir -p out/shots
curl -Ls https://get.maestro.mobile.dev | bash >/dev/null 2>&1
export PATH="$HOME/.maestro/bin:$PATH" MAESTRO_CLI_NO_ANALYTICS=1
adb install -r native-android/app/build/outputs/apk/debug/app-debug.apk || exit 1
code=0
for f in rest-between-rounds-android walk-timer-android; do
  maestro test ".maestro/$f.yaml" || { echo "FAIL $f"; code=1; }
done
exit $code
