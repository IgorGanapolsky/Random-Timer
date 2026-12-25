from scripts.asc.asc_client import AscClient
from scripts.asc.asc_verify_ready import _get_app_id, _list_app_store_versions
c = AscClient.from_env(timeout=60)
app = _get_app_id(c, "com.igorganapolsky.randomtimer")
for b in c.get("/builds", params={"filter[app]": app, "sort": "-uploadedDate", "limit": "5"})["data"]:
    a = b["attributes"]; print("BUILD", a["version"], a["uploadedDate"], a["processingState"])
for p in c.get(f"/apps/{app}/ciProduct")["data"], :
    for r in c.get(f"/ciProducts/{p['id']}/buildRuns", params={"sort": "-number", "limit": "4"})["data"]:
        a = r["attributes"]; print("CLOUD", a.get("number"), a.get("createdDate"), a.get("executionProgress"), a.get("completionStatus"), (a.get("sourceCommit") or {}).get("commitSha"))
