#!/usr/bin/env python3
"""Set the US price of Google Play's one-time Pro product and convert it for every other region.

Dry run unless --apply is given. Changing a price is public: only apply a number Igor approved.
"""

from __future__ import annotations

import argparse
import copy
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[1]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from scripts.play_monetization_client import (
    PACKAGE,
    TARGET_ONE_TIME,
    build_android_publisher_service,
    resolve_play_credentials,
)


def usd(price: str) -> dict[str, Any]:
    value = Decimal(price)
    units = int(value)
    return {
        "currencyCode": "USD",
        "units": str(units),
        "nanos": int((value - units) * 1_000_000_000),
    }


def reprice(product: dict, target: dict, converted: dict, other: dict) -> list[dict]:
    """Return the product's purchase options with new prices and nothing else changed."""
    options = copy.deepcopy(product["purchaseOptions"])
    for option in options:
        for row in option.get("regionalPricingAndAvailabilityConfigs", []):
            code = row["regionCode"]
            if code not in converted:
                raise ValueError(f"Google gave no converted price for {code}")
            new = converted[code]["price"]
            old = row.get("price")
            if old and old["currencyCode"] != new["currencyCode"]:
                raise ValueError(f"currency changed for {code}: {old} to {new}")
            row["price"] = target if code == "US" else new
        if "newRegionsConfig" in option:
            option["newRegionsConfig"]["usdPrice"] = other["usdPrice"]
            option["newRegionsConfig"]["eurPrice"] = other["eurPrice"]
    return options


def problems(before: dict, after: dict, target: dict) -> list[str]:
    """Compare the product read back from Google with the one read before the change."""
    found: list[str] = []
    old_options = {o["purchaseOptionId"]: o for o in before["purchaseOptions"]}
    new_options = {o["purchaseOptionId"]: o for o in after["purchaseOptions"]}
    if old_options.keys() != new_options.keys():
        return ["purchase options changed"]
    for option_id, new in new_options.items():
        old = old_options[option_id]
        rows = {r["regionCode"]: r for r in new.get("regionalPricingAndAvailabilityConfigs", [])}
        old_rows = {r["regionCode"]: r for r in old.get("regionalPricingAndAvailabilityConfigs", [])}
        if rows.get("US", {}).get("price") != target:
            found.append(f"{option_id}: US price is {rows.get('US', {}).get('price')}")
        if old.get("state") != new.get("state"):
            found.append(f"{option_id}: state changed")
        if {k: r.get("availability") for k, r in rows.items()} != {
            k: r.get("availability") for k, r in old_rows.items()
        }:
            found.append(f"{option_id}: availability changed")
    return found


def show(label: str, product: dict) -> None:
    for option in product["purchaseOptions"]:
        rows = option.get("regionalPricingAndAvailabilityConfigs", [])
        prices = {r["regionCode"]: r.get("price") for r in rows}
        print(label, option["purchaseOptionId"], option.get("state"), len(rows), "regions", prices)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", required=True, help="US price, such as 59.99")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    key = resolve_play_credentials()
    if not key:
        print("Missing GOOGLE_PLAY_JSON_KEY", file=sys.stderr)
        return 2
    api = build_android_publisher_service(key).monetization()
    products = api.onetimeproducts()
    target = usd(args.usd)

    def read() -> dict:
        return products.get(packageName=PACKAGE, productId=TARGET_ONE_TIME).execute()

    before = read()
    show("BEFORE", before)
    conv = api.convertRegionPrices(packageName=PACKAGE, body={"price": target}).execute()
    planned = {
        **before,
        "purchaseOptions": reprice(
            before, target, conv["convertedRegionPrices"], conv["convertedOtherRegionsPrice"]
        ),
    }
    show("PLANNED", planned)
    if not args.apply:
        print("Dry run: nothing changed.")
        return 0
    products.patch(
        packageName=PACKAGE,
        productId=TARGET_ONE_TIME,
        updateMask="purchaseOptions",
        regionsVersion_version=conv["regionVersion"]["version"],
        body=planned,
    ).execute()
    after = read()
    show("AFTER", after)
    found = problems(before, after, target)
    print("\n".join(found) or f"Read back from Google: US price is ${args.usd}.")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())
