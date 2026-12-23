import os, re, subprocess, sys, time
PKG = "com.iganapolsky.randomtimer"
OUT = "shots"
os.makedirs(OUT, exist_ok=True)
def adb(*a, check=True, binary=False):
    r = subprocess.run(["adb", *a], capture_output=True)
    if check and r.returncode: print("adb", a, r.stdout[-300:], r.stderr[-300:])
    return r.stdout if binary else r.stdout.decode(errors="replace")
def sh(c): return adb("shell", c)
def shot(n):
    time.sleep(1.2)
    open(f"{OUT}/{n}.png", "wb").write(adb("exec-out", "screencap", "-p", binary=True)); print("shot", n)
def nodes():
    sh("uiautomator dump /sdcard/u.xml"); x = sh("cat /sdcard/u.xml")
    res = []
    for m in re.finditer(r"<node ([^>]*)>", x):
        a = dict(re.findall(r'([\w-]+)="([^"]*)"', m[1]))
        b = list(map(int, re.findall(r"\d+", a.get("bounds", "0 0 0 0"))))
        res.append((a.get("text", ""), a.get("content-desc", ""), a.get("resource-id", ""), b))
    return res
def find(k):
    for t, d, r, b in nodes():
        if k in (t, d, r) or (k.endswith("*") and any(v.startswith(k[:-1]) for v in (t, d, r))): return b
def wait(k, s=40):
    e = time.time() + s
    while time.time() < e:
        b = find(k)
        if b: return b
        time.sleep(0.5)
    print("NOT FOUND", k, [n[:3] for n in nodes() if any(n[:3])]); return None
def tap(k, s=20):
    b = wait(k, s)
    if b: sh(f"input tap {(b[0]+b[2])//2} {(b[1]+b[3])//2}"); time.sleep(1)
    return bool(b)
def up(): sh("input swipe 540 1600 540 700 400"); time.sleep(1)
def launch(): sh(f"am start -W -n {PKG}/.MainActivity"); time.sleep(4)
def check(name, ok): print("CHECK", "PASS" if ok else "FAIL", name)
def grant():
    sh(f"pm grant {PKG} android.permission.POST_NOTIFICATIONS 2>/dev/null")

sh("wm density 420"); sh("cmd uimode night no"); sh("settings put system font_scale 1.0")
adb("install", "-r", "before.apk"); grant(); launch()
wait("Start*"); shot("before-home")
up(); shot("before-home-2"); up(); shot("before-home-3")
# leave a changed setting behind for the upgrade check
b = wait("10s", 8)
sh("input swipe 540 700 540 1900 300"); sh("input swipe 540 700 540 1900 300"); time.sleep(1)
if wait("+", 10): tap("+"); tap("+")
saved = [t for t, *_ in nodes() if t.startswith(("Minimum:", "Maximum:"))]; print("saved before", saved)
tap("Start*"); shot("before-timer"); tap("Stop"); time.sleep(2)

adb("install", "-r", "after.apk"); launch()
now = [d for _, d, *_ in nodes() if d.startswith("Random window")]; print("after upgrade", now)
shot("after-upgrade-home")
check("custom range is kept after the update", bool(saved) and bool(now) and saved[0].split(": ")[1] in now[0])
tap("preset_shadow"); shot("after-home")
tap("preset_rounds"); check("Rounds sets 30s to 2m", bool(wait("Random window from 30s to 2m", 5))); shot("after-home-rounds")
tap("open_custom_range") or tap("adjust_range"); wait("Minimum time slider"); shot("after-custom-range")
sh("input keyevent 4"); time.sleep(1.5); check("Back closes Custom Range", bool(find("open_settings")) and not find("sheet_done"))
tap("open_settings"); wait("sheet_done"); shot("after-settings"); up(); shot("after-settings-2"); up(); shot("after-settings-3")
if tap("Unlock Sound Arsenal", 8):
    time.sleep(2); shot("after-paywall-over-settings"); check("paywall opens over Settings", bool(find("Not now")) or bool(find("PRO FEATURES")))
    sh("input keyevent 4"); time.sleep(1.5); check("Back returns to Settings", bool(find("sheet_done")))
tap("sheet_done"); time.sleep(1); check("Done closes Settings", bool(find("start_timer")) and not find("sheet_done"))
if tap("Unlock Pro", 8): time.sleep(2); shot("after-paywall"); sh("input keyevent 4"); time.sleep(1)
tap("preset_circuit"); tap("Start*"); wait("Pause"); shot("after-timer")
tap("Pause"); shot("after-timer-paused"); tap("Stop"); time.sleep(2)
tap("preset_shadow"); tap("Start*"); ok = wait("Silence", 50); shot("after-alarm"); check("Silence shows on alarm", bool(ok))
if ok: tap("Silence"); time.sleep(1); check("Silence goes away, Stop stays", not find("Silence") and bool(find("Stop"))); shot("after-alarm-silenced")
tap("Stop"); time.sleep(2); check("Stop goes home", bool(find("start_timer")))
# small phone, large text
sh("wm size 720x1280"); sh("wm density 320"); sh("settings put system font_scale 1.3"); sh(f"am force-stop {PKG}"); launch(); shot("small-home")
sh("input swipe 360 900 360 300 400"); shot("small-home-2")
tap("open_settings"); shot("small-settings"); tap("sheet_done"); tap("Start*"); shot("small-timer"); tap("Stop"); time.sleep(1); tap("Start*"); time.sleep(33); shot("small-alarm"); tap("Stop"); time.sleep(1)
sh("wm size reset"); sh("wm density 420"); sh("settings put system font_scale 1.0")
sh("settings put system accelerometer_rotation 0"); sh("settings put system user_rotation 1"); time.sleep(2); launch(); shot("side-home"); tap("Start*"); shot("side-timer"); wait("Silence", 45); shot("side-alarm"); tap("Stop")
sh("settings put system user_rotation 0")
print(sh(f"logcat -d -b crash")[-3000:])
