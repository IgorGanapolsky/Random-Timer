"""Read-only: every Play product with state, US price and region count."""
import json, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.play_monetization_client import PACKAGE, build_android_publisher_service
m = build_android_publisher_service(os.environ["GOOGLE_PLAY_JSON_KEY"]).monetization()
def us(rows, key="price"):
    return [r for r in rows or [] if r.get("regionCode") == "US"]
for p in m.onetimeproducts().list(packageName=PACKAGE).execute().get("oneTimeProducts", []):
    print("ONE_TIME", p.get("productId"), json.dumps(p.get("listings")))
    for o in p.get("purchaseOptions", []):
        r = o.get("regionalPricingAndAvailabilityConfigs", [])
        print("  option", o.get("purchaseOptionId"), o.get("state"), "legacyCompatible", (o.get("buyOption") or {}).get("legacyCompatible"), "regions", len(r), "US", us(r))
for s in m.subscriptions().list(packageName=PACKAGE).execute().get("subscriptions", []):
    print("SUB", s.get("productId"), json.dumps(s.get("listings")))
    for b in s.get("basePlans", []):
        r = b.get("regionalConfigs", [])
        print("  plan", b.get("basePlanId"), b.get("state"), b.get("autoRenewingBasePlanType"), "regions", len(r), "US", us(r))
        of = m.subscriptions().basePlans().offers().list(packageName=PACKAGE, productId=s["productId"], basePlanId=b["basePlanId"]).execute().get("subscriptionOffers", [])
        for x in of: print("    offer", x.get("offerId"), x.get("state"), json.dumps(x.get("phases"))[:400])
