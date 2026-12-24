"""Set Google Play's one-time Pro price. Dry run unless APPLY=true."""
import copy, os, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
PRODUCT = "pro_base"
TARGET = {"currencyCode": "USD", "units": "59", "nanos": 990000000}


def reprice(product, converted, other):
    """New purchaseOptions: only prices differ. Every region must have a converted price in its own currency."""
    options = copy.deepcopy(product["purchaseOptions"])
    for option in options:
        for row in option.get("regionalPricingAndAvailabilityConfigs", []):
            code = row["regionCode"]
            new = converted[code]["price"]
            if "price" in row and row["price"]["currencyCode"] != new["currencyCode"]:
                raise SystemExit(f"currency differs for {code}: {row['price']} vs {new}")
            row["price"] = TARGET if code == "US" else new
        if "newRegionsConfig" in option:
            option["newRegionsConfig"]["usdPrice"] = other["usdPrice"]
            option["newRegionsConfig"]["eurPrice"] = other["eurPrice"]
    return options


def show(label, product):
    for o in product["purchaseOptions"]:
        rows = o.get("regionalPricingAndAvailabilityConfigs", [])
        pick = {r["regionCode"]: r.get("price") for r in rows if r["regionCode"] in ("US", "GB", "DE", "CA", "JP")}
        print(label, product["productId"], o["purchaseOptionId"], o.get("state"), "regions", len(rows), pick, "new", o.get("newRegionsConfig"))


def main():
    from scripts.play_monetization_client import PACKAGE, build_android_publisher_service
    m = build_android_publisher_service(os.environ["GOOGLE_PLAY_JSON_KEY"]).monetization()
    get = lambda: m.onetimeproducts().get(packageName=PACKAGE, productId=PRODUCT).execute()
    before = get()
    show("BEFORE", before)
    print("OLD PRICES", {r["regionCode"]: r.get("price") for o in before["purchaseOptions"] for r in o.get("regionalPricingAndAvailabilityConfigs", [])})
    conv = m.convertRegionPrices(packageName=PACKAGE, body={"price": TARGET}).execute()
    version = conv["regionVersion"]["version"]
    print("region version: product", before.get("regionsVersion"), "converted", version)
    body = {**before, "purchaseOptions": reprice(before, conv["convertedRegionPrices"], conv["convertedOtherRegionsPrice"])}
    show("PLANNED", body)
    if os.environ.get("APPLY") != "true":
        print("DRY RUN"); return
    m.onetimeproducts().patch(packageName=PACKAGE, productId=PRODUCT, updateMask="purchaseOptions",
                              regionsVersion_version=version, body=body).execute()
    after = get()
    show("AFTER", after)
    for old, new in zip(before["purchaseOptions"], after["purchaseOptions"]):
        us = [r for r in new["regionalPricingAndAvailabilityConfigs"] if r["regionCode"] == "US"]
        if len(us) != 1 or us[0]["price"] != TARGET:
            raise SystemExit(f"US price is not the target: {us}")
        a = {r["regionCode"]: r.get("availability") for r in old["regionalPricingAndAvailabilityConfigs"]}
        b = {r["regionCode"]: r.get("availability") for r in new["regionalPricingAndAvailabilityConfigs"]}
        if old["state"] != new["state"] or a != b:
            raise SystemExit("state or availability changed")
    print("VERIFIED")


if __name__ == "__main__":
    main()
