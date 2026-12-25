#!/usr/bin/env bash
cd "$(dirname "$0")"; mkdir -p out/shots
curl -Ls "https://get.maestro.mobile.dev" | bash >/dev/null
export PATH="$HOME/.maestro/bin:$PATH" MAESTRO_DRIVER_STARTUP_TIMEOUT=180000 MAESTRO_DISABLE_ANALYTICS=true
APK=play.apk; bad=0
flow() { if timeout 400 maestro test --debug-output "out/$(basename "$1" .yaml)" "$1" > out/log.txt 2>&1; then echo "FLOW PASS $1"; else echo "FLOW FAIL $1"; grep -vE "^\s*$" out/log.txt | grep -B2 -A3 -m3 "FAILED\|Unknown\|Invalid"; adb shell uiautomator dump /sdcard/u.xml >/dev/null; adb shell cat /sdcard/u.xml | grep -oE '(text|content-desc)="[^"]+"' | tr '\n' ' ' | cut -c1-1500; echo; bad=1; fi; adb exec-out screencap -p > "out/shots/end-$(basename "$1" .yaml).png"; }
fresh() { adb uninstall com.iganapolsky.randomtimer >/dev/null 2>&1; adb install -r -g "$APK" >/dev/null; }
fresh; flow .maestro/walk-free-android.yaml
fresh; flow .maestro/walk-timer-android.yaml
echo "PRO SCREEN HOLD ($1):"; fresh
cat > /tmp/pro.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- launchApp
- extendedWaitUntil:
    visible:
      id: "unlock_pro"
    timeout: 60000
- tapOn:
    id: "unlock_pro"
- extendedWaitUntil:
    visible: "React Faster.*"
    timeout: 30000
- waitForAnimationToEnd
Y
flow /tmp/pro.yaml
adb shell uiautomator dump /sdcard/u.xml >/dev/null
b=$(adb shell cat /sdcard/u.xml | grep -oE 'text="React Faster[^>]*bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' | head -1 | grep -oE '[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+' | tail -1 | tr '][,' '   ')
set -- $b "$1"; x=$((($1+$3)/2)); y=$((($2+$4)/2)); mode=$5
echo "short hold at $x $y"; adb shell input swipe $x $y $x $y 5000; sleep 2
printf 'appId: com.iganapolsky.randomtimer\n---\n- assertVisible: "React Faster.*"\n' > /tmp/short.yaml; flow /tmp/short.yaml
echo "long hold"; adb shell input swipe $x $y $x $y 9500; sleep 2
adb exec-out screencap -p > out/shots/pro-screen-after-hold.png
if [ "$mode" = tester ]; then
cat > /tmp/hold.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- assertVisible:
    id: "start_timer"
- assertNotVisible: "Unlock Pro"
- assertNotVisible: "PRO: 1H.*"
- takeScreenshot: out/shots/pro-unlocked-home
- tapOn:
    id: "open_settings"
- scrollUntilVisible:
    element: "Sound Arsenal"
    direction: DOWN
Y
flow /tmp/hold.yaml; flow .maestro/walk-pro-android.yaml
else
cat > /tmp/hold.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- assertVisible: "React Faster.*"
- tapOn: "Not now"
- assertVisible: "PRO: 1H.*"
Y
flow /tmp/hold.yaml
fi
fresh
cat > /tmp/open.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- launchApp
- extendedWaitUntil:
    visible:
      id: "open_settings"
    timeout: 60000
- tapOn:
    id: "open_settings"
- scrollUntilVisible:
    element: "Sound Arsenal"
    direction: DOWN
Y
if [ "$mode" != tester ]; then flow /tmp/open.yaml
adb shell uiautomator dump /sdcard/u.xml >/dev/null
b=$(adb shell cat /sdcard/u.xml | grep -oE 'text="Sound Arsenal"[^>]*bounds="\[[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+\]"' | head -1 | grep -oE '[0-9]+,[0-9]+\]\[[0-9]+,[0-9]+' | tr '][,' '   ')
set -- $b; x=$((($1+$3)/2)); y=$((($2+$4)/2)); echo "hold at $x $y"; adb shell input swipe $x $y $x $y 9000; sleep 2
adb exec-out screencap -p > out/shots/release-after-hold.png
cat > /tmp/still-free.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- assertVisible: "Sound Arsenal"
- tapOn:
    id: "sheet_done"
- assertVisible: "PRO: 1H.*"
- assertVisible:
    id: "unlock_pro"
Y
flow /tmp/still-free.yaml
fi
echo "RESTART:"; adb shell am force-stop com.iganapolsky.randomtimer
cat > /tmp/again.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- launchApp:
    stopApp: true
- extendedWaitUntil:
    visible:
      id: "start_timer"
    timeout: 60000
- assertVisible: "PRO: 1H.*"
Y
flow /tmp/again.yaml
adb shell dumpsys package com.iganapolsky.randomtimer | grep -E "versionCode|versionName|flags="
echo "LOCKED SCREEN ALARM:"
cat > /tmp/start.yaml <<'Y'
appId: com.iganapolsky.randomtimer
---
- tapOn: "Shadow"
- tapOn:
    id: "start_timer"
- extendedWaitUntil:
    visible: "Pause"
    timeout: 10000
Y
flow /tmp/start.yaml; adb shell input keyevent 223; n=0
for i in $(seq 1 45); do adb shell dumpsys audio | grep -E "USAGE_ALARM" | grep -q "state:started" && n=$((n+1)); sleep 1; done
echo "seconds with the alarm sounding while locked: $n"; adb shell input keyevent 224; adb shell wm dismiss-keyguard; sleep 2; adb exec-out screencap -p > out/shots/release-after-locked-alarm.png
echo "CRASHES:"; adb logcat -d | grep -A6 "FATAL EXCEPTION" | head -30
exit $bad
