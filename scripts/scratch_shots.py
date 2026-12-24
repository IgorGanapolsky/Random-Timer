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


def demo():
    sh("settings put global sysui_demo_allowed 1")
    d = "am broadcast -a com.android.systemui.demo -e command "
    sh(d + "enter"); sh(d + "clock -e hhmm 0941"); sh(d + "battery -e level 100 -e plugged false")
    sh(d + "network -e wifi show -e level 4 -e fully true"); sh(d + "network -e mobile show -e level 4 -e datatype none"); sh(d + "notifications -e visible false")

print("size", sh("wm size"), sh("wm density"), sh("getprop ro.build.version.release"))
sh("cmd uimode night no"); sh("settings put system font_scale 1.0"); sh("media volume --stream 4 --set 1")
adb("install", "-r", "app.apk"); grant(); demo(); launch(); demo()
wait("Start*"); tap("preset_shadow"); shot("home")
tap("preset_sparring"); shot("home-sparring")
tap("open_settings"); wait("sheet_done"); shot("settings-top"); up(); shot("settings-arsenal"); tap("sheet_done"); time.sleep(1)
tap("preset_circuit"); tap("Start*"); wait("Pause"); time.sleep(2); shot("running")
tap("Pause"); wait("Resume"); shot("paused"); tap("Resume"); tap("Stop"); time.sleep(2)
tap("preset_shadow"); tap("Start*"); print("alarm", wait("Silence", 50)); shot("alarm"); tap("Stop")
print(sh("logcat -d -b crash")[-3000:])
