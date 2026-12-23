#!/usr/bin/env python3
"""Print every Google Play track's releases as JSON. Read-only: the edit is deleted, never committed."""

from __future__ import annotations

import json
import os
import sys
from typing import Any

ANDROID_PACKAGE = "com.iganapolsky.randomtimer"
RELEASE_FIELDS = ("name", "versionCodes", "status", "userFraction")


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


def main() -> int:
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
    print(json.dumps(read_tracks(service), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
