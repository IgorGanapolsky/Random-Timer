#!/usr/bin/env python3
"""Tests for the scripts that set the lifetime price in both stores."""

import sys
import unittest
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "scripts")]

from asc import asc_set_lifetime_price as asc
from scripts import play_set_lifetime_price as play


def money(code, units):
    return {"currencyCode": code, "units": units}


def product(us=None, jp="700", availability="AVAILABLE"):
    return {
        "purchaseOptions": [
            {
                "purchaseOptionId": "base",
                "state": "ACTIVE",
                "regionalPricingAndAvailabilityConfigs": [
                    {"regionCode": "US", "price": us or money("USD", "4"), "availability": "AVAILABLE"},
                    {"regionCode": "JP", "price": money("JPY", jp), "availability": availability},
                ],
                "newRegionsConfig": {
                    "availability": "AVAILABLE",
                    "usdPrice": money("USD", "4"),
                    "eurPrice": money("EUR", "4"),
                },
            }
        ]
    }


CONVERTED = {"US": {"price": money("USD", "61")}, "JP": {"price": money("JPY", "9000")}}
OTHER = {"usdPrice": money("USD", "60"), "eurPrice": money("EUR", "55")}


class PlayPriceTests(unittest.TestCase):
    def test_usd_money(self):
        self.assertEqual(play.usd("59.99"), {"currencyCode": "USD", "units": "59", "nanos": 990000000})

    def test_only_prices_change(self):
        before = product()
        target = play.usd("59.99")
        option = play.reprice(before, target, CONVERTED, OTHER)[0]
        us, jp = option["regionalPricingAndAvailabilityConfigs"]
        self.assertEqual(us["price"], target)
        self.assertEqual(jp, {"regionCode": "JP", "price": money("JPY", "9000"), "availability": "AVAILABLE"})
        self.assertEqual(option["newRegionsConfig"]["availability"], "AVAILABLE")
        self.assertEqual(option["newRegionsConfig"]["eurPrice"], money("EUR", "55"))
        self.assertEqual(before, product())

    def test_stops_on_missing_region_or_other_currency(self):
        before, target = product(), play.usd("59.99")
        missing = {"US": CONVERTED["US"]}
        other_currency = {**CONVERTED, "JP": {"price": money("USD", "9")}}
        for converted in (missing, other_currency):
            with self.subTest(converted=converted), self.assertRaises(ValueError):
                play.reprice(before, target, converted, OTHER)

    def test_read_back(self):
        target = play.usd("59.99")
        self.assertEqual(play.problems(product(), product(us=target), target), [])
        self.assertTrue(play.problems(product(), product(), target))
        self.assertTrue(play.problems(product(), product(us=target, availability="NO_LONGER_AVAILABLE"), target))


class FakeApple:
    def __init__(self, territory="USA"):
        self.price, self.territory, self.posts = "4.99", territory, []

    def get(self, path, params=None):
        if path.endswith("inAppPurchasesV2"):
            return {"data": [{"id": "1", "attributes": {"productId": asc.PRODUCT_ID, "state": "APPROVED"}}]}
        if path.endswith("baseTerritory"):
            return {"data": {"id": "USA"}}
        if path.endswith("pricePoints"):
            return {"data": [{"id": "a", "attributes": {"customerPrice": "4.99"}}], "links": {"next": "https://next"}}
        if path == "https://next":
            return {"data": [{"id": "b", "attributes": {"customerPrice": "59.99"}}]}
        return {
            "data": [
                {
                    "attributes": {"startDate": None, "endDate": None},
                    "relationships": {
                        "territory": {"data": {"id": self.territory}},
                        "inAppPurchasePricePoint": {"data": {"id": "p"}},
                    },
                }
            ],
            "included": [{"type": "inAppPurchasePricePoints", "id": "p", "attributes": {"customerPrice": self.price}}],
        }

    def request(self, method, path, payload=None):
        self.posts.append((method, path, payload))
        self.price = "59.99"


class ApplePriceTests(unittest.TestCase):
    def test_dry_run_changes_nothing(self):
        fake = FakeApple()
        self.assertEqual(asc.main(fake, ["--usd", "59.99"]), 0)
        self.assertEqual(fake.posts, [])

    def test_apply_posts_the_matching_price_point(self):
        fake = FakeApple()
        self.assertEqual(asc.main(fake, ["--usd", "59.99", "--apply"]), 0)
        (method, path, payload), = fake.posts
        self.assertEqual((method, path), ("POST", "/inAppPurchasePriceSchedules"))
        point = payload["included"][0]["relationships"]["inAppPurchasePricePoint"]["data"]["id"]
        self.assertEqual(point, "b")

    def test_stops_when_another_country_has_its_own_price(self):
        fake = FakeApple(territory="GBR")
        self.assertEqual(asc.main(fake, ["--usd", "59.99", "--apply"]), 1)
        self.assertEqual(fake.posts, [])

    def test_unknown_price_point(self):
        fake, price = FakeApple(), Decimal("58.13")
        with self.assertRaises(ValueError):
            asc.find_price_point(fake, "1", price)


if __name__ == "__main__":
    unittest.main()
