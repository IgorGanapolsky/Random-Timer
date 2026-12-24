import time
from scripts.asc.asc_client import ASCClient
from scripts.asc.asc_poll_version_state import find_app_store_version_id
from scripts.asc.asc_set_release_type import apply_release_type
from scripts.asc.asc_submit_for_review import get_app

c = ASCClient.from_env(timeout=30)
app = get_app(c, "com.igorganapolsky.randomtimer")["id"]
vid, _ = find_app_store_version_id(c, app_id=app, version="1.3.63")


def read(label):
    d = c.get(f"/appStoreVersions/{vid}", params={
        "fields[appStoreVersions]": "releaseType,versionString,appStoreState,build",
        "include": "build", "fields[builds]": "version"})
    a = d["data"]["attributes"]
    b = [i["attributes"]["version"] for i in d.get("included", [])]
    print(label, a["versionString"], "build", b, a["appStoreState"], a["releaseType"], flush=True)
    return a["appStoreState"], a["releaseType"]


state, _ = read("BEFORE")
if state in ("WAITING_FOR_REVIEW", "IN_REVIEW"):
    try:
        print("PATCH", apply_release_type(c, version_id=vid, release_type="MANUAL"), flush=True)
    except Exception as e:
        print("PATCH REFUSED", e, flush=True)
    time.sleep(10)
else:
    print("No change made: state is", state)
read("AFTER")
