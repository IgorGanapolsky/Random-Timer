#!/usr/bin/env python3
"""Print every Google Play track's releases as JSON. Read-only: the edit is deleted, never committed."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

ANDROID_PACKAGE = "com.iganapolsky.randomtimer"
RELEASE_FIELDS = ("name", "versionCodes", "status", "userFraction")
API_ROOT = "https://androidpublisher.googleapis.com/androidpublisher/v3"
LIFECYCLE_PREFIX = "RELEASE_LIFECYCLE_STATE_"


def read_tracks(service: Any, package: str = ANDROID_PACKAGE) -> dict[str, list[dict[str, Any]]]:
    edits = service.edits()
    edit_id = edits.insert(packageName=package, body={}).execute()["id"]
    try:
        tracks = edits.tracks().list(packageName=package, editId=edit_id).execute().get("tracks", [])
    finally:
        edits.delete(packageName=package, editId=edit_id).execute()
    return {
        track["track"]: [
            {field: release[field] for field in RELEASE_FIELDS if field in release}
            for release in track.get("releases", [])
        ]
        for track in tracks
    }


def read_lifecycle(session: Any, tracks: list[str], package: str = ANDROID_PACKAGE) -> dict[str, Any]:
    """Google's review state per release (IN_REVIEW, APPROVED_NOT_PUBLISHED, NOT_APPROVED, PUBLISHED, ...).

    A track release can say "completed" while it is still in review, so this is the state that tells
    whether users can get it.
    """
    states: dict[str, Any] = {}
    for track in tracks:
        response = session.get(f"{API_ROOT}/applications/{package}/tracks/{track}/releases", timeout=60)
        if response.status_code != 200:
            states[track] = {"error": response.status_code, "detail": response.text[:500]}
            continue
        states[track] = [
            {
                "name": release.get("releaseName"),
                "state": release.get("releaseLifecycleState", "").removeprefix(LIFECYCLE_PREFIX),
                "versionCodes": [a.get("versionCode") for a in release.get("activeArtifacts", [])],
            }
            for release in response.json().get("releases", [])
        ]
    return states


def main() -> int:
    from google.auth.transport.requests import AuthorizedSession
    from google.oauth2 import service_account
    from googleapiclient.discovery import build

    key = os.environ.get("GOOGLE_PLAY_JSON_KEY", "").strip()
    if not key:
        print("GOOGLE_PLAY_JSON_KEY is not set", file=sys.stderr)
        return 2
    credentials = service_account.Credentials.from_service_account_info(
        json.loads(key), scopes=["https://www.googleapis.com/auth/androidpublisher"]
    )
    service = build("androidpublisher", "v3", credentials=credentials, cache_discovery=False)
    tracks = read_tracks(service)
    lifecycle = read_lifecycle(AuthorizedSession(credentials), list(tracks))
    print(json.dumps({"tracks": tracks, "lifecycle": lifecycle}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
