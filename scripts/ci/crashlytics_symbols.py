"""Check iOS archive identity and wait for the Crashlytics SDK's build-phase uploader."""

import os
import plistlib
import re
import subprocess
from pathlib import Path
from uuid import UUID
from xml.parsers.expat import ExpatError


def fail(reason):
    raise SystemExit(f"error: Crashlytics {reason}")


def uuids(binary):
    if not binary.is_file():
        fail("archive executable or dSYM binary missing")
    result = subprocess.run(
        ["xcrun", "dwarfdump", "--uuid", str(binary)], capture_output=True, text=True, timeout=30
    )
    values = re.findall(r"^UUID: (\S+) ", result.stdout, re.MULTILINE)
    if result.returncode or not values:
        fail("cannot read archive UUIDs")
    try:
        return {str(UUID(value)).upper() for value in values}
    except ValueError:
        fail("invalid archive UUID")


def main():
    env = os.environ
    products = Path(env["TARGET_BUILD_DIR"])
    plist = products / env["UNLOCALIZED_RESOURCES_FOLDER_PATH"] / "GoogleService-Info.plist"
    try:
        config = plistlib.loads(plist.read_bytes())
    except (ValueError, plistlib.InvalidFileException, ExpatError):
        fail("invalid GoogleService-Info.plist")
    if not isinstance(config, dict) or config.get("BUNDLE_ID") != env["PRODUCT_BUNDLE_IDENTIFIER"]:
        fail("Firebase BUNDLE_ID does not match the iOS target")
    if not re.fullmatch(r"1:[0-9]+:ios:[a-fA-F0-9]+", str(config.get("GOOGLE_APP_ID", ""))):
        fail("missing or invalid iOS GOOGLE_APP_ID")

    dsym = Path(env["DWARF_DSYM_FOLDER_PATH"]) / env["DWARF_DSYM_FILE_NAME"]
    binary_ids = uuids(products / env["EXECUTABLE_PATH"])
    if binary_ids != uuids(dsym / "Contents/Resources/DWARF" / env["EXECUTABLE_NAME"]):
        fail("app and dSYM UUID sets differ")

    # Match Firebase's SPM path and support Xcode Cloud's separate DerivedData root.
    roots = [env["BUILD_DIR"].rsplit("/Build/", 1)[0], env.get("CI_DERIVED_DATA_PATH")]
    relative = "SourcePackages/checkouts/firebase-ios-sdk/Crashlytics/upload-symbols"
    candidates = (Path(root) / relative for root in roots if root)
    uploader = next((p for p in candidates if p.is_file() and os.access(p, os.X_OK)), None)
    if not uploader:
        fail("cannot find executable upload-symbols in Swift package checkouts")

    # The SDK's run wrapper backgrounds this call and discards its exit status.
    # Keep SDK output private. Exit zero alone cannot establish Firebase ingestion.
    result = subprocess.run(
        [str(uploader), "--build-phase"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=180
    )
    evidence = (f"build={env['CURRENT_PROJECT_VERSION']} uuids={','.join(sorted(binary_ids))} "
                f"uploader_exit={result.returncode} firebase_receipt=unverified")
    if result.returncode:
        fail(evidence)
    print(f"Crashlytics {evidence}")


if __name__ == "__main__":
    try:
        main()
    except KeyError as error:
        fail(f"missing Xcode setting {error.args[0]}")
    except subprocess.TimeoutExpired:
        fail("symbol verification or upload timed out")
    except OSError:
        fail("unable to read archive files or execute symbol tools")
