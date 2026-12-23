#!/usr/bin/env bash
# Scratch check: a real emulator restart with the debug app.
set -uo pipefail
PKG=com.iganapolsky.randomtimer; SVC=$PKG/.service.TimerForegroundService; fail=0
svc() { adb shell am startservice --user 0 -n $SVC -a $PKG."$@"; }
titles() { adb shell dumpsys notification --noredact | grep -A60 "NotificationRecord.*pkg=$PKG" | grep -o 'android.title=.*' | sort -u | tr '\n' ' '; }
start() { adb root >/dev/null; sleep 3; adb wait-for-device
  adb shell am start -W -n $PKG/.MainActivity >/dev/null; sleep 5
  svc START --el target_duration_ms $1 --ei min_seconds 5 --ei max_seconds 300 --ei alarm_duration 60 --ef volume 0.1 >/dev/null; sleep 2
  adb shell input keyevent HOME; sleep 2; }
restart() { echo "before: $(titles)"; t=$(date +%s); adb reboot; sleep 5; adb wait-for-device
  until [ "$(adb shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ]; do sleep 2; [ $(( $(date +%s)-t )) -gt 400 ] && break; done
  echo "restarted in $(( $(date +%s)-t ))s"; }
expect() { for i in $(seq 40); do n="$(titles)"; case "$n" in *"$1"*) echo "PASS $2: $n"; return;; esac; sleep 3; done; echo "FAIL $2: wanted '$1', got '$n'"; fail=1; }
adb install -r -g native-android/app/build/outputs/apk/debug/app-debug.apk
start 900000; restart; expect "Timer Running" "running timer"
adb logcat -d | grep -iE "AndroidRuntime|ForegroundService(DidNot|Start)" | grep -i -A8 "$PKG\|ForegroundService" | head -20
start 900000; svc PAUSE >/dev/null; sleep 2; restart; expect "Timer Paused" "paused timer"
start 15000; restart; expect "Time's Up!" "alarm missed while off"
start 900000; svc STOP >/dev/null; sleep 2; restart; sleep 90; n="$(titles)"
case "$n" in *Timer*|*Time*) echo "FAIL stopped timer came back: $n"; fail=1;; *) echo "PASS stopped timer stays stopped: '$n'";; esac
exit $fail
