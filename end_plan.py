"""End one refunded annual plan. The order ID comes from the event file, so public logs don't show it."""
import json, os, sys, time
from googleapiclient.errors import HttpError
from scripts.play_monetization_client import PACKAGE, build_android_publisher_service

inputs = json.load(open(os.environ["GITHUB_EVENT_PATH"]))["inputs"]
order_id = inputs["order"].strip()
api = build_android_publisher_service(os.environ["GOOGLE_PLAY_JSON_KEY"])
fail = lambda e: f"HTTP {e.resp.status}: {e._get_reason()}".replace(order_id, "ORDER")
try:
    order = api.orders().get(packageName=PACKAGE, orderId=order_id).execute()
except HttpError as e:
    sys.exit("order " + fail(e))
products = [i.get("productId") for i in order.get("lineItems", [])]
print("order", order["state"], order["createTime"][:10], products, "total", order.get("total"))
token = order["purchaseToken"]
print("::add-mask::" + token)

def plan():
    s = api.purchases().subscriptionsv2().get(packageName=PACKAGE, token=token).execute()
    print("plan", s["subscriptionState"], "test" if "testPurchase" in s else "not marked as test",
          [(i["productId"], i.get("expiryTime"), i.get("autoRenewingPlan", {}).get("autoRenewEnabled")) for i in s["lineItems"]],
          s.get("canceledStateContext", {}).keys())
    return s

before = plan()
if order["state"] != "REFUNDED" or products != ["elite_tactical"] or not order["createTime"].startswith("2026-06-10"):
    sys.exit("Not the refunded June annual plan. Nothing changed.")
if str(inputs.get("apply")).lower() != "true":
    sys.exit(print("Dry run: nothing changed."))
if before["subscriptionState"] == "SUBSCRIPTION_STATE_EXPIRED":
    sys.exit(print("Already ended. Nothing changed."))
try:
    api.purchases().subscriptionsv2().revoke(packageName=PACKAGE, token=token,
        body={"revocationContext": {"fullRefund": {}}}).execute()
    print("revoke accepted")
except HttpError as e:
    print("revoke", fail(e))
time.sleep(10)
after = plan()
sys.exit(0 if after["subscriptionState"] == "SUBSCRIPTION_STATE_EXPIRED" else "Still active")
