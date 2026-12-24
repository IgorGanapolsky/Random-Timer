#!/usr/bin/env python3
"""Put the App Store preview video into App Store Connect. Submits nothing.

Uses the App Asset Library, which replaced the deprecated appPreviews resources:
the video is uploaded once to the app's library, then placed on one version's page.
Without --version it only uploads, so no App Store version is touched.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import time
from pathlib import Path
from typing import Any, Dict, List

from scripts.asc.asc_client import AscClient, AscClientError
from scripts.asc.asc_resolve_version import _is_editable_state
from scripts.asc.asc_verify_ready import _get_app_id, _list_app_store_versions

DEFAULT_BUNDLE_ID = "com.igorganapolsky.randomtimer"
DEFAULT_VIDEO = "native-ios/fastlane/app_previews/en-US/iphone_69.mp4"
DEFAULT_GROUP = "IPHONE_DYNAMIC_ISLAND_LARGE_PROFILE"
PLACEMENT_TYPE = "APP_PREVIEW"
UNUSABLE_STATES = {"AWAITING_UPLOAD", "FAILED"}
PROCESSING_STATES = {"AWAITING_UPLOAD", "UPLOAD_COMPLETE"}


def reference_name(video: Path) -> str:
    """Name the library asset after the file's content, so a rerun finds it again."""
    return f"app-preview-{hashlib.sha256(video.read_bytes()).hexdigest()[:16]}"


def _send_part(operation: Dict[str, Any], data: bytes) -> None:
    import requests

    headers = {h["name"]: h["value"] for h in operation.get("requestHeaders") or []}
    response = requests.request(operation["method"], operation["url"], headers=headers, data=data, timeout=300)
    if response.status_code >= 400:
        raise AscClientError(f"Uploading a part of the video failed: HTTP {response.status_code}")


def _upload(client: AscClient, library_id: str, video: Path, name: str, frame: str) -> str:
    content = video.read_bytes()
    reserved = client.request(
        "POST",
        "/appAssetLibraryVideos",
        payload={
            "data": {
                "type": "appAssetLibraryVideos",
                "attributes": {
                    "fileName": video.name,
                    "fileSize": len(content),
                    "category": "APP_SCREENSHOTS_AND_PREVIEWS",
                    "previewFrameTimeCode": frame,
                    "referenceName": name,
                },
                "relationships": {"assetLibrary": {"data": {"type": "appAssetLibraries", "id": library_id}}},
            }
        },
    )["data"]
    for operation in reserved["attributes"]["uploadOperations"]:
        start = operation["offset"]
        _send_part(operation, content[start : start + operation["length"]])
    client.request(
        "PATCH",
        f"/appAssetLibraryVideos/{reserved['id']}",
        payload={
            "data": {"type": "appAssetLibraryVideos", "id": reserved["id"], "attributes": {"uploaded": True}}
        },
    )
    return str(reserved["id"])


def ensure_video(
    client: AscClient,
    app_id: str,
    video: Path,
    *,
    frame: str = "00:00:03:00",
    poll_seconds: float = 15,
    max_polls: int = 60,
) -> Dict[str, Any]:
    """Return the processed library video for this file, uploading it if it isn't there."""
    library_id = str(client.get(f"/apps/{app_id}/assetLibrary")["data"]["id"])
    name = reference_name(video)
    videos = client.get_all(f"/appAssetLibraries/{library_id}/videos", params={"filter[referenceName]": name})
    usable = [
        v
        for v in videos
        if v["attributes"].get("referenceName") == name and v["attributes"].get("state") not in UNUSABLE_STATES
    ]
    video_id = str(usable[0]["id"]) if usable else _upload(client, library_id, video, name, frame)

    for _ in range(max_polls):
        found = client.get(f"/appAssetLibraryVideos/{video_id}")["data"] if not usable else usable[0]
        usable = []
        state = found["attributes"].get("state")
        if state == "FAILED":
            raise AscClientError(f"Apple refused the video: {found['attributes'].get('stateDetails')}")
        if state not in PROCESSING_STATES:
            return found
        time.sleep(poll_seconds)
    raise AscClientError(f"Apple is still processing video {video_id}; run this again later")


def _groups_accepting(client: AscClient, spec_id: str) -> List[str]:
    payload = client.get("/appAssetLibraryRefData", params={"fields[appAssetLibraryRefData]": "placementTypes"})
    groups: List[str] = []
    for entry in payload["data"]:
        for placement_type in entry["attributes"]["placementTypes"]:
            if placement_type.get("placementTypeId") != PLACEMENT_TYPE:
                continue
            for mapping in placement_type.get("specMappings") or []:
                if spec_id in (mapping.get("specs") or []):
                    groups.append(str(mapping.get("placementGroupId")))
    return groups


def place_video(client: AscClient, localization_id: str, video: Dict[str, Any], group: str) -> None:
    """Make this the only preview video of the device group on the version's page."""
    accepted = _groups_accepting(client, str(video["attributes"].get("specId")))
    if group not in accepted:
        raise AscClientError(f"The video's size doesn't fit {group}. Groups that accept it: {accepted}")

    placements = client.get_all(
        f"/appStoreVersionLocalizations/{localization_id}/placements",
        params={
            "filter[placementType]": PLACEMENT_TYPE,
            "filter[placementGroup]": group,
            "include": "video",
        },
    )

    def video_id(placement: Dict[str, Any]) -> str:
        return str(((placement.get("relationships") or {}).get("video") or {}).get("data", {}).get("id"))

    keep = next((p["id"] for p in placements if video_id(p) == video["id"]), None)
    if keep is None:
        client.request(
            "POST",
            "/appAssetLibraryPlacements",
            payload={
                "data": {
                    "type": "appAssetLibraryPlacements",
                    "attributes": {"placementType": PLACEMENT_TYPE, "placementGroup": group},
                    "relationships": {
                        "video": {"data": {"type": "appAssetLibraryVideos", "id": video["id"]}},
                        "appStoreVersionLocalization": {
                            "data": {"type": "appStoreVersionLocalizations", "id": localization_id}
                        },
                    },
                }
            },
        )
    for placement in placements:
        if placement["id"] != keep:
            client.request("DELETE", f"/appAssetLibraryPlacements/{placement['id']}")


def _editable_localization(client: AscClient, app_id: str, version: str, locale: str) -> str:
    _, found = _list_app_store_versions(client, app_id, version)
    if not found:
        raise AscClientError(f"App Store version {version} doesn't exist yet")
    state = str(found["attributes"].get("appStoreState") or "")
    if not _is_editable_state(state):
        raise AscClientError(f"App Store version {version} can't be edited (state {state})")
    localizations = client.get_all(f"/appStoreVersions/{found['id']}/appStoreVersionLocalizations")
    for localization in localizations:
        if localization["attributes"].get("locale") == locale:
            return str(localization["id"])
    raise AscClientError(f"App Store version {version} has no {locale} page")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video", type=Path, default=Path(DEFAULT_VIDEO))
    parser.add_argument("--version", help="Editable App Store version to place the video on. Omit to only upload.")
    parser.add_argument("--locale", default="en-US")
    parser.add_argument("--bundle-id", default=DEFAULT_BUNDLE_ID)
    parser.add_argument("--group", default=DEFAULT_GROUP)
    args = parser.parse_args()

    try:
        client = AscClient.from_env(timeout=60)
        app_id = _get_app_id(client, args.bundle_id)
        localization = (
            _editable_localization(client, app_id, args.version, args.locale) if args.version else None
        )
        video = ensure_video(client, app_id, args.video)
        accepted = _groups_accepting(client, str(video["attributes"].get("specId")))
        if localization:
            place_video(client, localization, video, args.group)
    except AscClientError as exc:
        print(f"❌ {exc}")
        return 1
    print(
        json.dumps(
            {
                "video_id": video["id"],
                "state": video["attributes"].get("state"),
                "spec_id": video["attributes"].get("specId"),
                "fits_groups": accepted,
                "placed_on_version": args.version,
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
