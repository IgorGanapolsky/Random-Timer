set -eu
if [ "$1" = shots ]; then python3 -u scripts/scratch_shots.py 2>&1 | tee shots.log; mkdir -p shots; cp shots.log shots/log.txt; exit 0; fi
adb shell settings put global window_animation_scale 0
cd native-android
./gradlew connectedDebugAndroidTest --no-daemon -PenableFirebasePlugins=false -Pandroid.testInstrumentationRunnerArguments.package=com.iganapolsky.randomtimer.ui
