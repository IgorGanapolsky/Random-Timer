"""Read and set how an App Store version goes live after Apple approves it.

MANUAL holds an approved version until a person releases it.
AFTER_APPROVAL lets it go live by itself. MANUAL is the default because of the
release mandate: nothing goes public before it is fully tested.
"""

from __future__ import annotations

from scripts.asc.asc_client import ASCClient, AscClientError

DEFAULT_RELEASE_TYPE = "MANUAL"


def read_release_type(client: ASCClient, *, version_id: str) -> str:
    current = client.get(
        f"/appStoreVersions/{version_id}",
        params={"fields[appStoreVersions]": "releaseType,versionString,appStoreState"},
    )
    attrs = (current.get("data") or {}).get("attributes") or {}
    return str(attrs.get("releaseType") or "")


def apply_release_type(
    client: ASCClient,
    *,
    version_id: str,
    release_type: str = DEFAULT_RELEASE_TYPE,
) -> dict[str, object]:
    """Set the release type, then read it back. Raises if it did not stick."""
    prior = read_release_type(client, version_id=version_id)
    if prior == release_type:
        return {
            "version_id": version_id,
            "prior_release_type": prior,
            "release_type": release_type,
            "changed": False,
            "reason": "already_set",
        }

    client.request(
        "PATCH",
        f"/appStoreVersions/{version_id}",
        payload={
            "data": {
                "type": "appStoreVersions",
                "id": version_id,
                "attributes": {"releaseType": release_type},
            }
        },
    )
    final_type = read_release_type(client, version_id=version_id)
    if final_type != release_type:
        raise AscClientError(
            f"releaseType for version {version_id} is {final_type or 'unset'} "
            f"after setting {release_type}"
        )
    return {
        "version_id": version_id,
        "prior_release_type": prior,
        "release_type": final_type,
        "changed": True,
        "reason": "patched",
    }
