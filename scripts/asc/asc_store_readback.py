"""Read-only: products with price and state, builds, store pictures and videos, and hidden gestures in the review notes."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from asc.asc_client import ASCClient, APP_STORE_CONNECT_API
c = ASCClient()
V2 = APP_STORE_CONNECT_API.replace("/v1", "/v2")
def get(path, **params):
    try:
        return c.get(path, params=params)
    except Exception as e:
        print("  ERR", path, str(e)[:300]); return {}
app = "6758355312"
for i in get(f"/apps/{app}/inAppPurchasesV2", limit=200).get("data", []):
    print("IAP", i["id"], i["attributes"])
    s = get(f"/inAppPurchasePriceSchedules/{i['id']}/manualPrices", include="inAppPurchasePricePoint,territory", limit=50)
    for x in s.get("included", []):
        if x["type"] == "inAppPurchasePricePoints": print("  price", x["attributes"])
    t = get(f"/inAppPurchaseAvailabilities/{i['id']}/availableTerritories", limit=200)
    print("  territories", len(t.get("data", [])), "USA" in [z["id"] for z in t.get("data", [])])
for g in get(f"/apps/{app}/subscriptionGroups", limit=50).get("data", []):
    print("GROUP", g["id"], g["attributes"])
    for l in get(f"/subscriptionGroups/{g['id']}/subscriptionGroupLocalizations").get("data", []): print("  gloc", l["attributes"])
    for s in get(f"/subscriptionGroups/{g['id']}/subscriptions", limit=50).get("data", []):
        print("SUB", s["id"], s["attributes"])
        p = get(f"/subscriptions/{s['id']}/prices", include="subscriptionPricePoint", limit=10, **{"filter[territory]": "USA"})
        for x in p.get("included", []): print("  price", x["attributes"])
        for l in get(f"/subscriptions/{s['id']}/subscriptionLocalizations").get("data", []): print("  loc", l["attributes"])
        o = get(f"/subscriptions/{s['id']}/introductoryOffers", limit=200)
        print("  introOffers", len(o.get("data", [])), [z["attributes"] for z in o.get("data", [])[:2]])
        r = get(f"/subscriptions/{s['id']}/appStoreReviewScreenshot"); print("  reviewScreenshot", bool(r.get("data")))
        a = get(f"/subscriptions/{s['id']}/subscriptionAvailability"); print("  availability", (a.get("data") or {}).get("attributes"))
b = get("/builds", limit=8, sort="-uploadedDate", include="preReleaseVersion", **{"filter[app]": app})
pre = {x["id"]: x["attributes"].get("version") for x in b.get("included", [])}
for x in b.get("data", []):
    r = (x["relationships"]["preReleaseVersion"].get("data") or {}).get("id")
    print("BUILD", pre.get(r), {k: x["attributes"].get(k) for k in ("version", "uploadedDate", "processingState", "expired")})
for v in get(f"/apps/{app}/appStoreVersions", limit=5).get("data", []):
    print("VERSION", {k: v["attributes"].get(k) for k in ("versionString", "appStoreState", "releaseType", "createdDate")})
    for l in get(f"/appStoreVersions/{v['id']}/appStoreVersionLocalizations").get("data", []):
        sets = get(f"/appStoreVersionLocalizations/{l['id']}/appPreviewSets").get("data", [])
        shots = get(f"/appStoreVersionLocalizations/{l['id']}/appScreenshotSets").get("data", [])
        print("  ", l["attributes"].get("locale"), "previewSets", [q["attributes"] for q in sets], "shotSets", [q["attributes"] for q in shots])
    notes = ((get(f"/appStoreVersions/{v['id']}/appStoreReviewDetail").get("data") or {}).get("attributes") or {}).get("notes") or ""
    # The log is public: say only whether the notes mention a hidden gesture, never the text.
    print("  review notes: length", len(notes), "mentions", [w for w in ("hold", "press", "secret", "hidden", "unlock") if w in notes.lower()])
