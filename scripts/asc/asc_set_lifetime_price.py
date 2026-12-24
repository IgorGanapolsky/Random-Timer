#!/usr/bin/env python3
"""Set the US price of the App Store's lifetime Pro purchase; Apple converts the other countries.

Dry run unless --apply is given. Changing a price is public: only apply a number Igor approved.
"""

from __future__ import annotations

import argparse
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

_SCRIPTS = str(Path(__file__).resolve().parents[1])
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

from asc.asc_client import APP_STORE_CONNECT_API, ASCClient

APP_ID = "6758355312"
PRODUCT_ID = "com.iganapolsky.randomtimer.pro"
V2 = APP_STORE_CONNECT_API.replace("/v1", "/v2")


def find_purchase(client: Any) -> dict:
    items = client.get(f"/apps/{APP_ID}/inAppPurchasesV2", params={"limit": 200})["data"]
    found = [i for i in items if i["attributes"]["productId"] == PRODUCT_ID]
    if len(found) != 1:
        raise ValueError(f"expected one {PRODUCT_ID}, found {len(found)}")
    return found[0]


def read_schedule(client: Any, iap: str) -> tuple[str, list[tuple]]:
    base = client.get(f"/inAppPurchasePriceSchedules/{iap}/baseTerritory")["data"]["id"]
    page = client.get(
        f"/inAppPurchasePriceSchedules/{iap}/manualPrices",
        params={"include": "inAppPurchasePricePoint,territory", "limit": 200},
    )
    prices = {
        x["id"]: x["attributes"]["customerPrice"]
        for x in page.get("included", [])
        if x["type"] == "inAppPurchasePricePoints"
    }
    rows = []
    for item in page["data"]:
        rel = item["relationships"]
        rows.append(
            (
                rel["territory"]["data"]["id"],
                prices.get(rel["inAppPurchasePricePoint"]["data"]["id"]),
                item["attributes"].get("startDate"),
                item["attributes"].get("endDate"),
            )
        )
    return base, rows


def find_price_point(client: Any, iap: str, price: Decimal) -> str:
    url: str | None = f"{V2}/inAppPurchases/{iap}/pricePoints"
    params: dict | None = {"filter[territory]": "USA", "limit": 200}
    while url:
        page = client.get(url, params=params)
        for point in page["data"]:
            if Decimal(point["attributes"]["customerPrice"]) == price:
                return point["id"]
        url, params = (page.get("links") or {}).get("next"), None
    raise ValueError(f"Apple has no US price point at {price}")


def schedule_payload(iap: str, point: str) -> dict:
    def ref(kind: str, ident: str) -> dict:
        return {"data": {"type": kind, "id": ident}}

    return {
        "data": {
            "type": "inAppPurchasePriceSchedules",
            "relationships": {
                "inAppPurchase": ref("inAppPurchases", iap),
                "baseTerritory": ref("territories", "USA"),
                "manualPrices": {"data": [{"type": "inAppPurchasePrices", "id": "${price1}"}]},
            },
        },
        "included": [
            {
                "type": "inAppPurchasePrices",
                "id": "${price1}",
                "attributes": {"startDate": None, "endDate": None},
                "relationships": {
                    "inAppPurchasePricePoint": ref("inAppPurchasePricePoints", point),
                    "inAppPurchaseV2": ref("inAppPurchases", iap),
                },
            }
        ],
    }


def main(client: Any | None = None, argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--usd", required=True, help="US price, such as 59.99")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args(argv)
    client = client or ASCClient()
    price = Decimal(args.usd)
    purchase = find_purchase(client)
    iap = purchase["id"]
    base, rows = read_schedule(client, iap)
    print("BEFORE", purchase["attributes"]["state"], "base", base, "prices", rows)
    if base != "USA" or any(row[0] != "USA" for row in rows):
        print("Other countries have their own prices; stopping so they aren't overwritten.")
        return 1
    point = find_price_point(client, iap, price)
    print("Apple has a US price point at", price)
    if not args.apply:
        print("Dry run: nothing changed.")
        return 0
    client.request("POST", "/inAppPurchasePriceSchedules", payload=schedule_payload(iap, point))
    base, rows = read_schedule(client, iap)
    state = find_purchase(client)["attributes"]["state"]
    print("AFTER", state, "base", base, "prices", rows)
    live = [row for row in rows if row[3] is None]
    if (
        base != "USA"
        or [(r[0], Decimal(r[1])) for r in live] != [("USA", price)]
        or state != purchase["attributes"]["state"]
    ):
        print("Read-back does not match.")
        return 1
    print(f"Read back from Apple: US price is ${args.usd}.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
