"""Exercise the actual Xcode phase with synthetic binaries, config and SDK tools."""

import json
import os
import plistlib
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "native-ios"
APP_ID = "com.igorganapolsky.randomtimer"
UUID = "ABCDEF67-1234-4567-ABCD-000012345678"


class CrashlyticsPhaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="symbol fixtures ")
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.calls = root / "calls"
        self.app = root / "RandomTimer.app"
        self.app.mkdir()
        self.plist = self.app / "GoogleService-Info.plist"
        self.config = {"BUNDLE_ID": APP_ID, "GOOGLE_APP_ID": "1:12345:ios:badcafe", "API_KEY": "private-fixture"}
        self.plist.write_bytes(plistlib.dumps(self.config))
        self.binary = self.app / "RandomTimer"
        self.dsym = root / "RandomTimer.app.dSYM"
        self.dsym.mkdir()
        self.dwarf = self.dsym / "Contents/Resources/DWARF/RandomTimer"
        self.dwarf.parent.mkdir(parents=True)
        for binary in self.binary, self.dwarf:
            binary.write_text(f"UUID: {UUID} (arm64) {binary}\n")
        self.sdk = root / "SourcePackages/checkouts/firebase-ios-sdk/Crashlytics"
        self.sdk.mkdir(parents=True)
        self.tool(root / "xcrun", 'test "$1 $2" = "dwarfdump --uuid" || exit 9\ncat "$3"')
        self.tool(self.sdk / "run", 'echo run >> "$CALLS"')
        self.tool(self.sdk / "upload-symbols",
                  'echo "upload $*" >> "$CALLS"\necho "private-fixture" >&2\nexit "$CODE"')
        self.env = {
            "PATH": f"{root}:{Path(sys.executable).parent}:{os.defpath}", "PROJECT_DIR": str(IOS), "CALLS": str(self.calls),
            "BUILD_DIR": str(root / "Build/Products"), "TARGET_BUILD_DIR": str(root),
            "UNLOCALIZED_RESOURCES_FOLDER_PATH": self.app.name, "EXECUTABLE_PATH": "RandomTimer.app/RandomTimer",
            "DWARF_DSYM_FOLDER_PATH": str(root), "DWARF_DSYM_FILE_NAME": self.dsym.name,
            "EXECUTABLE_NAME": self.binary.name, "PRODUCT_BUNDLE_IDENTIFIER": APP_ID,
            "CURRENT_PROJECT_VERSION": "504", "ACTION": "install", "CI_XCODEBUILD_ACTION": "archive",
            "CONFIGURATION": "Release", "CODE": "0",
        }

    def tool(self, path, body):
        path.write_text("#!/bin/sh\nset -eu\n" + body + "\n")
        path.chmod(0o755)

    def phase(self, **overrides):
        project = (IOS / "RandomTimer.xcodeproj/project.pbxproj").read_text()
        self.assertEqual(project.count('name = "Run Crashlytics";'), 1)
        block = project.split('name = "Run Crashlytics";')[1].split("\n\t\t};", 1)[0]
        command = json.loads(re.search(r"shellScript = (.*);", block).group(1))
        result = subprocess.run(["/bin/sh", "-c", command], env={**self.env, **overrides},
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=10)
        self.assertNotIn("private-fixture", result.stdout)
        return result

    def test_archive_waits_for_one_upload_and_logs_build_and_uuid(self):
        result = self.phase()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.calls.read_text().splitlines(), ["upload --build-phase"])
        for field in ("build=504", UUID, "uploader_exit=0", "firebase_receipt=unverified"):
            self.assertIn(field, result.stdout)

    def test_cloud_archive_finds_sdk_in_separate_derived_data_root(self):
        result = self.phase(BUILD_DIR="/fixture/Build/Products", CI_DERIVED_DATA_PATH=self.env["TARGET_BUILD_DIR"])
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.calls.read_text().splitlines(), ["upload --build-phase"])

    def test_invalid_uuid_output_never_uploads(self):
        for binary in self.binary, self.dwarf:
            binary.write_text("UUID: " + "-" * 36 + " (arm64) fake")
        self.assertNotEqual(self.phase().returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_missing_optional_plist_warns_and_preserves_delivery(self):
        self.plist.unlink()
        result = self.phase()
        self.assertEqual(result.returncode, 0)
        self.assertIn("warning:", result.stdout)
        self.assertIn("GoogleService-Info.plist", result.stdout)
        self.assertNotIn("uploader_exit=0", result.stdout)
        self.assertFalse(self.calls.exists())

    def test_bad_firebase_config_never_uploads(self):
        for data in (b"invalid", plistlib.dumps({"BUNDLE_ID": APP_ID}),
                     plistlib.dumps(dict(self.config, BUNDLE_ID="com.iganapolsky.randomtimer"))):
            with self.subTest(size=len(data)):
                self.plist.write_bytes(data)
                self.assertNotEqual(self.phase().returncode, 0)
                self.assertFalse(self.calls.exists())

    def test_missing_or_mismatched_dsym_never_uploads(self):
        self.dwarf.unlink()
        self.assertNotEqual(self.phase().returncode, 0)
        self.dwarf.write_text("UUID: 12345678-1234-4567-ABCD-000012345678 (arm64) other\n")
        self.assertNotEqual(self.phase().returncode, 0)
        self.assertFalse(self.calls.exists())

    def test_missing_uploader_is_visible(self):
        (self.sdk / "upload-symbols").unlink()
        result = self.phase()
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("upload-symbols", result.stdout)
        self.assertFalse(self.calls.exists())

    def test_failed_upload_is_redacted_and_never_retried_by_background_script(self):
        result = self.phase(CODE="17")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("uploader_exit=17", result.stdout)
        self.assertNotIn("uploader_exit=0", result.stdout)
        self.assertEqual(self.calls.read_text().splitlines(), ["upload --build-phase"])

    def test_local_nonarchive_retains_sdk_run(self):
        result = self.phase(ACTION="build", CI_XCODEBUILD_ACTION="", CONFIGURATION="Debug")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.calls.read_text().splitlines(), ["run"])
        self.assertNotIn("uploader_exit=0", result.stdout)

    def test_cloud_simulator_tests_do_not_upload(self):
        result = self.phase(ACTION="build", CI_XCODEBUILD_ACTION="test", CONFIGURATION="Debug")
        self.assertEqual(result.returncode, 0)
        self.assertFalse(self.calls.exists())
