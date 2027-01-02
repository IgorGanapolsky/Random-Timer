"""Keep the privacy policy pages and the iPhone privacy file in step with what the apps send."""

from __future__ import annotations

import html
import plistlib
import re
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
POLICY = REPO / "PRIVACY_POLICY.md"
PAGE = REPO / "marketing/site/privacy-policy/index.html"
OLD_ADDRESS = REPO / "marketing/site/PRIVACY_POLICY/index.html"
SECOND_COPY = REPO / "privacy-policy/index.html"
IOS_SERVICES = REPO / "native-ios/RandomTimer/Sources/Services"
PRIVACY_FILE = REPO / "native-ios/RandomTimer/PrivacyInfo.xcprivacy"


def _words(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _policy_lines() -> list[str]:
    lines = []
    for raw in POLICY.read_text(encoding="utf-8").splitlines():
        line = _words(re.sub(r"^(#+|-)\s+", "", raw).replace("**", ""))
        if line:
            lines.append(line)
    return lines


def _page_text(page: Path) -> str:
    body = page.read_text(encoding="utf-8").split("<body>", 1)[1]
    return _words(html.unescape(re.sub(r"<[^>]+>", " ", body)))


class PrivacyDisclosureTests(unittest.TestCase):
    def test_the_published_page_carries_the_whole_policy(self) -> None:
        text = _page_text(PAGE)
        for line in _policy_lines():
            with self.subTest(line=line):
                self.assertIn(line, text)

    def test_there_is_only_one_policy_page(self) -> None:
        # pages-deploy.yml copies privacy-policy/index.html over the published page when it exists.
        self.assertFalse(SECOND_COPY.exists())
        self.assertIn("url=../privacy-policy/", OLD_ADDRESS.read_text(encoding="utf-8"))

    def test_policy_names_what_the_ios_app_sends(self) -> None:
        policy = POLICY.read_text(encoding="utf-8").lower()
        config = (IOS_SERVICES / "PostHogAnalyticsConfigFactory.swift").read_text(encoding="utf-8")
        analytics = (IOS_SERVICES / "AnalyticsService.swift").read_text(encoding="utf-8")
        if "sessionReplay = true" in config:
            self.assertIn("screen recordings", policy)
        if "AAAttribution" in analytics:
            self.assertIn("apple ads", policy)
        self.assertIn("ip address", policy)

    def test_ios_privacy_file_lists_the_data_the_app_sends(self) -> None:
        with PRIVACY_FILE.open("rb") as handle:
            declared = plistlib.load(handle)
        types = {
            entry["NSPrivacyCollectedDataType"].removeprefix("NSPrivacyCollectedDataType"): entry
            for entry in declared["NSPrivacyCollectedDataTypes"]
        }
        self.assertEqual(
            set(types),
            {
                "CoarseLocation",
                "DeviceID",
                "PurchaseHistory",
                "ProductInteraction",
                "AdvertisingData",
                "CrashData",
                "PerformanceData",
                "OtherDiagnosticData",
            },
        )
        for name, entry in types.items():
            with self.subTest(type=name):
                # Everything is sent with the same lasting install ID, so none of it is unlinked.
                self.assertTrue(entry["NSPrivacyCollectedDataTypeLinked"])
                self.assertFalse(entry["NSPrivacyCollectedDataTypeTracking"])
                self.assertTrue(entry["NSPrivacyCollectedDataTypePurposes"])


if __name__ == "__main__":
    unittest.main()
