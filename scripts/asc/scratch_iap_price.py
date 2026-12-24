"""Set the App Store's lifetime Pro price. Dry run unless APPLY=true."""
import os, sys
from decimal import Decimal
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from asc.asc_client import ASCClient, APP_STORE_CONNECT_API
PRODUCT = "com.iganapolsky.randomtimer.pro"
V2 = APP_STORE_CONNECT_API.replace("/v1", "/v2")
c = ASCClient()


def schedule(iap):
    base = c.get(f"/inAppPurchasePriceSchedules/{iap}/baseTerritory")["data"]["id"]
    r = c.get(f"/inAppPurchasePriceSchedules/{iap}/manualPrices", params={"include": "inAppPurchasePricePoint,territory", "limit": 200})
    points = {x["id"]: x["attributes"]["customerPrice"] for x in r.get("included", []) if x["type"] == "inAppPurchasePricePoints"}
    rows = [(x["relationships"]["territory"]["data"]["id"], points.get(x["relationships"]["inAppPurchasePricePoint"]["data"]["id"]), x["attributes"]) for x in r["data"]]
    return base, rows


found = [i for i in c.get("/apps/6758355312/inAppPurchasesV2", params={"limit": 200})["data"] if i["attributes"]["productId"] == PRODUCT]
if len(found) != 1:
    raise SystemExit(f"expected one {PRODUCT}, got {found}")
iap = found[0]["id"]
print("IAP", iap, found[0]["attributes"])
base, rows = schedule(iap)
print("BEFORE base", base, "manual prices", rows)
if base != "USA":
    raise SystemExit("base territory is not USA")
if [r[0] for r in rows] != ["USA"]:
    print("NOTE: other manual prices exist; a new schedule replaces them")
points = []
url, params = f"{V2}/inAppPurchases/{iap}/pricePoints", {"filter[territory]": "USA", "limit": 200}
while url:
    page = c.get(url, params=params)
    points += page["data"]
    url, params = (page.get("links") or {}).get("next"), None
match = [p for p in points if Decimal(p["attributes"]["customerPrice"]) == Decimal("59.99")]
print("price points", len(points), "match", [p["attributes"] for p in match])
if len(match) != 1:
    raise SystemExit("no single 59.99 price point")
if os.environ.get("APPLY") != "true":
    print("DRY RUN"); raise SystemExit(0)
ref = lambda t, i: {"data": {"type": t, "id": i}}
c.request("POST", "/inAppPurchasePriceSchedules", payload={
    "data": {"type": "inAppPurchasePriceSchedules", "relationships": {
        "inAppPurchase": ref("inAppPurchases", iap), "baseTerritory": ref("territories", "USA"),
        "manualPrices": {"data": [{"type": "inAppPurchasePrices", "id": "${p1}"}]}}},
    "included": [{"type": "inAppPurchasePrices", "id": "${p1}", "attributes": {"startDate": None, "endDate": None},
                  "relationships": {"inAppPurchasePricePoint": ref("inAppPurchasePricePoints", match[0]["id"]),
                                    "inAppPurchaseV2": ref("inAppPurchases", iap)}}]})
base, rows = schedule(iap)
print("AFTER base", base, "manual prices", rows)
if [(r[0], Decimal(r[1])) for r in rows] != [("USA", Decimal("59.99"))]:
    raise SystemExit("read-back is not 59.99")
state = [i for i in c.get("/apps/6758355312/inAppPurchasesV2", params={"limit": 200})["data"] if i["id"] == iap][0]["attributes"]["state"]
auto = c.get(f"/inAppPurchasePriceSchedules/{iap}/automaticPrices", params={"include": "inAppPurchasePricePoint,territory", "limit": 8})
print("state", state, "other countries, sample", [x["attributes"] for x in auto.get("included", []) if x["type"] == "inAppPurchasePricePoints"])
print("VERIFIED")
