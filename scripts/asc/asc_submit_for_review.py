#!/usr/bin/env python3
"""Submit an iOS App Store version for review via App Store Connect API.

This is designed to run in CI with App Store Connect API key credentials.
It performs hard preflight checks and reads back state before reporting success.
"""

from __future__ import annotations

import argparse
import os
import plistlib
import sys
import time
from dataclasses import dataclass
from typing import Any, Dict, Iterable, Optional

from scripts.asc.asc_client import APP_STORE_CONNECT_API, ASCClient, AscClientError
from scripts.asc.asc_release_type import apply_release_type

FASTLANE_METADATA_DIR = os.path.join("native-ios", "fastlane", "metadata")
IOS_INFO_PLIST_PATH = os.path.join("native-ios", "RandomTimer", "Info.plist")
SUBSCRIPTION_REVIEW_DOC_URL = (
    "https://developer.apple.com/documentation/appstoreconnectapi/"
    "submitting-subscriptions-and-subscription-groups-for-app-review"
)
TESTER_UNLOCK_REVIEW_NOTE = (
    "Tester unlock: in TestFlight and App Review installs, holding the Pro screen headline for 8 seconds unlocks Pro "
    "for testing. It does nothing in the App Store version."
)
BACKGROUND_AUDIO_REVIEW_NOTE = (
    "Background audio testing: This build declares UIBackgroundModes=audio because Random Tactical Timer plays "
    "user-enabled training audio while an active timer continues in the background or with the screen locked. "
    "To test it, open the app, unlock Pro through StoreKit sandbox if needed, enable Voice Callouts on the setup "
    "screen, start a timer, then background the app or lock the device. Voice callouts/time checks and the final "
    "alarm remain audible while the timer continues. Free users can preview a voice callout from Voice Callouts > "
    "PREVIEW; persistent timer callouts are Pro."
)


def die(msg: str, code: int = 1) -> "None":
    print(f"❌ {msg}", file=sys.stderr)
    raise SystemExit(code)


def info(msg: str) -> None:
    print(f"▸ {msg}")


def _read_text_file(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except FileNotFoundError:
        return ""


def resolve_metadata_url(*, locale: str, kind: str) -> str:
    """Resolve a URL from env override or fastlane metadata file.

    kind: "support_url" | "privacy_url" | "marketing_url"
    """
    env_key = {
        "support_url": "ASC_SUPPORT_URL",
        "privacy_url": "ASC_PRIVACY_URL",
        "marketing_url": "ASC_MARKETING_URL",
    }.get(kind)
    if not env_key:
        return ""

    env_val = (os.environ.get(env_key) or "").strip()
    if env_val:
        return env_val

    path = os.path.join(FASTLANE_METADATA_DIR, locale, f"{kind}.txt")
    return _read_text_file(path)


def _get_url(attrs: dict[str, Any], *keys: str) -> str:
    for key in keys:
        val = (attrs.get(key) or "").strip()
        if val:
            return val
    return ""


def _is_unknown_attr_error(exc: Exception, *, attr_key: str) -> bool:
    msg = str(exc)
    return ("ATTRIBUTE.UNKNOWN" in msg) and (f"/data/attributes/{attr_key}" in msg or f"'{attr_key}'" in msg)

def _is_state_error_for_attr(exc: Exception, *, attr_key: str) -> bool:
    """Best-effort match for App Store Connect "STATE_ERROR" on a specific attribute.

    ASC error payloads are embedded in our RuntimeError string; keep this resilient
    to minor formatting changes by matching on the code + attribute name.
    """
    msg = str(exc)
    if "STATE_ERROR" not in msg:
        return False
    return (f"/data/attributes/{attr_key}" in msg) or (f"'{attr_key}'" in msg) or (f"Attribute '{attr_key}'" in msg)


def patch_resource_attributes(client: "ASCClient", *, path: str, type_name: str, resource_id: str, attrs: dict) -> None:
    client.request(
        "PATCH",
        path,
        payload={
            "data": {
                "type": type_name,
                "id": resource_id,
                "attributes": attrs,
            }
        },
    )


def _patch_first_supported_attr(
    client: "ASCClient",
    *,
    path: str,
    type_name: str,
    resource_id: str,
    attrs: dict[str, Any],
    desired: dict[str, str],
    candidates: list[str],
) -> dict[str, Any]:
    """Try to PATCH using the first attribute key supported by ASC's current schema.

    We prefer keys present in the current attributes payload; otherwise we attempt each candidate
    key and continue on ATTRIBUTE.UNKNOWN errors.
    """
    # Prefer keys that already exist in the schema payload.
    for key in candidates:
        if key in attrs and desired.get(key):
            patch_resource_attributes(client, path=path, type_name=type_name, resource_id=resource_id, attrs={key: desired[key]})
            refreshed = client.request("GET", path).get("data") or {}
            return (refreshed.get("attributes") or {}) if isinstance(refreshed, dict) else attrs

    # Otherwise, probe each candidate.
    for key in candidates:
        val = desired.get(key)
        if not val:
            continue
        try:
            patch_resource_attributes(client, path=path, type_name=type_name, resource_id=resource_id, attrs={key: val})
            refreshed = client.request("GET", path).get("data") or {}
            return (refreshed.get("attributes") or {}) if isinstance(refreshed, dict) else attrs
        except Exception as e:
            if _is_unknown_attr_error(e, attr_key=key):
                continue
            raise

    return attrs


def ensure_app_info_urls(client: "ASCClient", *, loc_id: str, locale: str, attrs: dict[str, Any]) -> dict[str, Any]:
    """Ensure support/privacy URLs are set on the App Info localization.

    If missing, try to fill from env/fastlane metadata and read back.
    """
    desired_support = resolve_metadata_url(locale=locale, kind="support_url")
    desired_privacy = resolve_metadata_url(locale=locale, kind="privacy_url")

    support_val = _get_url(attrs, "supportUrl", "supportURL")
    privacy_val = _get_url(attrs, "privacyPolicyUrl", "privacyPolicyURL")

    desired: dict[str, str] = {}
    if not support_val and desired_support:
        desired["supportURL"] = desired_support
        desired["supportUrl"] = desired_support
    if not privacy_val and desired_privacy:
        desired["privacyPolicyUrl"] = desired_privacy
        desired["privacyPolicyURL"] = desired_privacy

    keys = []
    if not support_val and desired_support:
        keys.append("support")
    if not privacy_val and desired_privacy:
        keys.append("privacy")

    if keys:
        info(f"Filling missing App Info URL fields for {locale}: {', '.join(keys)}")
        try:
            updated = _patch_first_supported_attr(
                client,
                path=f"/appInfoLocalizations/{loc_id}",
                type_name="appInfoLocalizations",
                resource_id=loc_id,
                attrs=attrs,
                desired=desired,
                candidates=["supportURL", "supportUrl", "privacyPolicyUrl", "privacyPolicyURL"],
            )
            # Preserve the resolved values even if ASC uses different key casing.
            if desired_support and not _get_url(updated, "supportUrl", "supportURL"):
                updated["supportURL"] = desired_support
            if desired_privacy and not _get_url(updated, "privacyPolicyUrl", "privacyPolicyURL"):
                updated["privacyPolicyUrl"] = desired_privacy
            return updated
        except Exception as e:
            die(f"Failed to update App Info URLs for locale {locale}: {e}")

    return attrs

def first(items: Iterable[dict]) -> Optional[dict]:
    for i in items:
        return i
    return None


def ensure_https(url: str, label: str) -> None:
    if not url or not url.strip():
        die(f"{label} is empty")
    if not url.strip().startswith("https://"):
        die(f"{label} must start with https:// (got: {url!r})")


def get_app(client: ASCClient, bundle_id: str) -> dict:
    apps = client.get_all("/apps", params={"filter[bundleId]": bundle_id, "limit": 1})
    app = first(apps)
    if not app:
        die(f"No app found for bundleId {bundle_id!r}")
    return app


def find_or_create_app_store_version(client: ASCClient, app_id: str, version: str) -> tuple[str, str]:
    versions = client.get_all(
        f"/apps/{app_id}/appStoreVersions",
        params={
            "filter[platform]": "IOS",
            "filter[versionString]": version,
            "limit": 10,
            "fields[appStoreVersions]": "versionString,appStoreState",
        },
    )
    existing = first(versions)
    if existing:
        vid = existing["id"]
        state = (existing.get("attributes") or {}).get("appStoreState", "UNKNOWN")
        return vid, state

    info(f"Creating App Store version {version}…")
    created = client.request(
        "POST",
        "/appStoreVersions",
        payload={
            "data": {
                "type": "appStoreVersions",
                "attributes": {"platform": "IOS", "versionString": version},
                "relationships": {"app": {"data": {"type": "apps", "id": app_id}}},
            }
        },
    )
    vid = created["data"]["id"]
    state = (created["data"].get("attributes") or {}).get("appStoreState", "UNKNOWN")
    return vid, state


def list_app_store_version_locale_codes(client: ASCClient, version_id: str) -> list[str]:
    """Return locale codes (e.g. en-US, ja, de-DE) that have an App Store version localization row."""
    rows = client.get_all(
        f"/appStoreVersions/{version_id}/appStoreVersionLocalizations",
        params={"limit": 200},
    )
    codes: list[str] = []
    for row in rows:
        a = row.get("attributes") or {}
        loc = (a.get("locale") or "").strip()
        if loc:
            codes.append(loc)
    return sorted(set(codes))


def get_version_localization(client: ASCClient, version_id: str, locale: str) -> dict:
    locs = client.get_all(
        f"/appStoreVersions/{version_id}/appStoreVersionLocalizations",
        params={
            "filter[locale]": locale,
            "limit": 10,
        },
    )
    loc = first(locs)
    if not loc:
        die(f"Missing App Store version localization for {locale}. Run fastlane metadata upload first.")
    loc_id = loc.get("id") or ""
    attrs = loc.get("attributes") or {}

    # Autocomplete missing fields from fastlane metadata if present.
    fastlane_files = {
        "description": "description.txt",
        "keywords": "keywords.txt",
        "whatsNew": "release_notes.txt",
    }
    patch: dict[str, str] = {}
    for field, filename in fastlane_files.items():
        if not (attrs.get(field) or "").strip():
            val = _read_text_file(os.path.join(FASTLANE_METADATA_DIR, locale, filename))
            if field == "whatsNew" and not val and locale != "en-US":
                val = _read_text_file(os.path.join(FASTLANE_METADATA_DIR, "en-US", filename))
            if val:
                patch[field] = val

    if patch and loc_id:
        info(f"Filling missing App Store version localization fields for {locale}: {', '.join(sorted(patch.keys()))}")
        try:
            patch_resource_attributes(
                client,
                path=f"/appStoreVersionLocalizations/{loc_id}",
                type_name="appStoreVersionLocalizations",
                resource_id=loc_id,
                attrs=patch,
            )
        except Exception as e:
            # Some App Store version states (notably DEVELOPER_REJECTED) can lock release notes edits.
            # Treat release notes (whatsNew) as best-effort: retry patching other fields, or skip.
            if "whatsNew" in patch and _is_state_error_for_attr(e, attr_key="whatsNew"):
                rest = {k: v for k, v in patch.items() if k != "whatsNew"}
                if rest:
                    info(f"Skipping whatsNew patch due to STATE_ERROR; retrying fields: {', '.join(sorted(rest.keys()))}")
                    patch_resource_attributes(
                        client,
                        path=f"/appStoreVersionLocalizations/{loc_id}",
                        type_name="appStoreVersionLocalizations",
                        resource_id=loc_id,
                        attrs=rest,
                    )
                else:
                    info("Skipping whatsNew patch due to STATE_ERROR (not editable in current App Store version state).")
            else:
                raise
        refreshed = client.request("GET", f"/appStoreVersionLocalizations/{loc_id}").get("data") or {}
        if isinstance(refreshed, dict):
            loc = refreshed
            attrs = loc.get("attributes") or {}

    for field in ("description", "keywords"):
        if not (attrs.get(field) or "").strip():
            die(f"App Store version localization {locale} missing required field: {field}")
    # App Store Connect rejects submission when any active localization has empty "What's New".
    if not (attrs.get("whatsNew") or "").strip():
        die(
            f"App Store version localization {locale} missing required field: whatsNew "
            f"(native-ios/fastlane/metadata/{locale}/release_notes.txt, or en-US fallback)"
        )
    return loc


def screenshot_counts(client: ASCClient, version_localization_id: str) -> dict[str, int]:
    sets = client.get_all(
        f"/appStoreVersionLocalizations/{version_localization_id}/appScreenshotSets",
        params={"limit": 200, "fields[appScreenshotSets]": "screenshotDisplayType"},
    )
    counts: dict[str, int] = {}
    for s in sets:
        sid = s["id"]
        display_type = (s.get("attributes") or {}).get("screenshotDisplayType", "UNKNOWN")
        shots = client.get_all(f"/appScreenshotSets/{sid}/appScreenshots", params={"limit": 200})
        counts[display_type] = len(shots)
    return counts


def verify_screenshots(counts: dict[str, int]) -> None:
    # App Store Connect provides "screenshotDisplayType" keys (e.g. APP_IPHONE_65).
    # We require large iPhone + large iPad coverage (>=3 each) to satisfy store requirements.
    # Keep this check tolerant to Apple naming variations by matching common size hints.
    iphone_hints = ("65", "6_5", "67", "6_7", "69", "6_9")
    ipad_hints = ("13", "12_9", "129")

    iphone_ok = any(
        k.startswith("APP_IPHONE_") and any(h in k for h in iphone_hints) and v >= 3
        for k, v in counts.items()
    )
    ipad_ok = any(
        k.startswith("APP_IPAD_") and any(h in k for h in ipad_hints) and v >= 3
        for k, v in counts.items()
    )

    if not iphone_ok or not ipad_ok:
        die(
            "Screenshot coverage insufficient for large device classes.\n"
            f"  Counts: {counts}\n"
            f"  Need: >=3 screenshots for one large iPhone set (hints: {iphone_hints}) AND "
            f">=3 screenshots for one large iPad set (hints: {ipad_hints})."
        )


def select_valid_build_id(
    client: ASCClient, app_id: str, marketing_version: str, build_number: str
) -> str:
    """Return the id of one named build, never a newer upload of the same version."""
    wanted = f"build {build_number} of version {marketing_version}"
    # /builds can be large; page until we find a VALID build for the desired marketing version.
    # We cap the scan to a reasonable upper bound to avoid runaway API calls.
    max_builds_to_scan = 500
    scanned = 0

    next_path = "/builds"
    next_params: dict[str, Any] = {
        "filter[app]": app_id,
        "include": "preReleaseVersion",
        "sort": "-uploadedDate",
        "limit": 50,
        "fields[builds]": "version,processingState,uploadedDate,preReleaseVersion",
        "fields[preReleaseVersions]": "version",
    }

    while True:
        data = client.request("GET", next_path, params=next_params)
        pre = {}
        for item in data.get("included", []):
            if item.get("type") == "preReleaseVersions":
                pre[item["id"]] = (item.get("attributes") or {}).get("version")

        for b in data.get("data", []):
            scanned += 1
            attrs = b.get("attributes") or {}
            rel = (b.get("relationships") or {}).get("preReleaseVersion", {}).get("data") or {}
            pv = pre.get(rel.get("id"))
            if pv != marketing_version:
                continue
            if attrs.get("version") != build_number:
                continue
            if attrs.get("processingState") != "VALID":
                die(f"TestFlight {wanted} is not VALID: {attrs.get('processingState')}")
            return b["id"]

        if scanned >= max_builds_to_scan:
            die(f"TestFlight {wanted} not found after scanning {scanned} builds.")

        next_url = (data.get("links") or {}).get("next")
        if not next_url:
            break

        if next_url.startswith(APP_STORE_CONNECT_API):
            next_url = next_url[len(APP_STORE_CONNECT_API) :]
        # Embed ASC's next query params directly in the path for simplicity.
        next_path = next_url
        next_params = {}

    die(f"TestFlight {wanted} not found.")
    raise AssertionError("unreachable")


def attached_build_id(client: ASCClient, version_id: str) -> str:
    data = client.request("GET", f"/appStoreVersions/{version_id}/relationships/build")
    return (data.get("data") or {}).get("id", "")


def attach_build(client: ASCClient, version_id: str, build_id: str) -> None:
    info(f"Attaching build {build_id} to App Store version…")
    client.request(
        "PATCH",
        f"/appStoreVersions/{version_id}/relationships/build",
        payload={"data": {"type": "builds", "id": build_id}},
    )

def verify_app_info(client: ASCClient, app_id: str, locale: str) -> dict[str, Any]:
    # App Info holds category + localized strings/URLs like privacy policy/support URL.
    #
    # ASC API query params and field names can shift over time; keep this request
    # conservative (no schema-fragile filters/fields) and validate required values
    # from the returned objects.
    data = client.request(
        "GET",
        f"/apps/{app_id}/appInfos",
        params={
            "include": "appInfoLocalizations,primaryCategory",
            "limit": 50,
        },
    )

    app_infos = data.get("data") or []
    if not app_infos:
        die("Missing app info. Complete App Information in App Store Connect.")

    # Prefer the iOS appInfo if multiple platforms exist; otherwise fall back to first dict.
    app_info: dict[str, Any] | None = None
    for ai in app_infos:
        if not isinstance(ai, dict):
            continue
        if (ai.get("attributes") or {}).get("platform") == "IOS":
            app_info = ai
            break
    if not app_info:
        for ai in app_infos:
            if isinstance(ai, dict):
                app_info = ai
                break
    if not app_info:
        die("Missing app info object. Complete App Information in App Store Connect.")

    rel_primary = (app_info.get("relationships") or {}).get("primaryCategory", {}).get("data")
    if not rel_primary:
        die("Primary category is not set (App Information).")

    rel_loc_ids: set[str] = set()
    rel_locs = (app_info.get("relationships") or {}).get("appInfoLocalizations", {}).get("data") or []
    for item in rel_locs:
        if isinstance(item, dict):
            loc_id = item.get("id")
            if isinstance(loc_id, str) and loc_id:
                rel_loc_ids.add(loc_id)

    included = data.get("included") or []
    loc: dict[str, Any] | None = None
    for inc in included:
        if not isinstance(inc, dict) or inc.get("type") != "appInfoLocalizations":
            continue
        if rel_loc_ids and inc.get("id") not in rel_loc_ids:
            continue
        if (inc.get("attributes") or {}).get("locale") == locale:
            loc = inc
            break
    # Fallback: if relationship IDs didn't match (or weren't present), relax to any included locale.
    if not loc:
        for inc in included:
            if not isinstance(inc, dict) or inc.get("type") != "appInfoLocalizations":
                continue
            if (inc.get("attributes") or {}).get("locale") == locale:
                loc = inc
                break
    if not loc:
        die(f"Missing app info localization for {locale} (App Information).")

    loc_id = str(loc.get("id") or "").strip()
    if not loc_id:
        die(f"Missing app info localization id for {locale} (App Information).")

    loc_attrs = loc.get("attributes") or {}
    info_attrs = app_info.get("attributes") or {}
    loc_attrs = ensure_app_info_urls(client, loc_id=loc_id, locale=locale, attrs=loc_attrs)
    privacy = _get_url(loc_attrs, "privacyPolicyUrl", "privacyPolicyURL") or _get_url(info_attrs, "privacyPolicyUrl", "privacyPolicyURL")
    support = _get_url(loc_attrs, "supportUrl", "supportURL") or _get_url(info_attrs, "supportUrl", "supportURL")
    ensure_https(privacy, "Privacy Policy URL")
    ensure_https(support, "Support URL")

    # Return localization-like attrs with resolved URLs for downstream checks.
    resolved = dict(loc_attrs)
    if privacy and not resolved.get("privacyPolicyUrl"):
        resolved["privacyPolicyUrl"] = privacy
    if support and not _get_url(resolved, "supportUrl", "supportURL"):
        resolved["supportURL"] = support
    return resolved


def verify_pricing(client: ASCClient, app_id: str) -> None:
    # Pricing must be configured (free or paid) before submission. ASC exposes this
    # via either the legacy /apps/{id}/prices relationship or the newer AppPriceSchedule model.
    #
    # Strategy:
    # 1. If legacy /apps/{id}/prices exists and returns data -> OK
    # 2. If an appPriceSchedule exists and has manualPrices/automaticPrices -> OK
    # 3. If no pricing is found, attempt to create a Free price schedule (tier 0) so submission
    #    isn't blocked, then read back to verify.

    # Legacy API: prices relationship on app (older accounts).
    try:
        legacy = client.request("GET", f"/apps/{app_id}/prices", params={"include": "priceTier", "limit": 1})
        if legacy.get("data"):
            return
    except Exception:
        legacy = None

    schedule: dict[str, Any] | None = None
    schedule_id: str | None = None
    base_territory_id: str | None = None

    # Current API: some accounts expose a singular schedule relationship off the app.
    try:
        data = client.request(
            "GET",
            f"/apps/{app_id}/appPriceSchedule",
            params={"include": "baseTerritory", "limit": 10},
        )
        candidate = data.get("data")
        if isinstance(candidate, dict) and candidate.get("id"):
            schedule = candidate
    except Exception:
        schedule = None

    # Common API: schedules are top-level resources filtered by app.
    if not schedule:
        try:
            data = client.request(
                "GET",
                "/appPriceSchedules",
                params={"filter[app]": app_id, "include": "baseTerritory", "limit": 10},
            )
            schedule_list = data.get("data") or []
            for item in schedule_list:
                if isinstance(item, dict) and item.get("id"):
                    schedule = item
                    break
        except Exception:
            schedule = None

    if schedule and schedule.get("id"):
        schedule_id = schedule["id"]
        rel_base = (schedule.get("relationships") or {}).get("baseTerritory", {}).get("data")
        if isinstance(rel_base, dict):
            base_territory_id = rel_base.get("id")

        # Confirm there is at least one price entry, either manual or automatic.
        manual_err = None
        automatic_err = None
        try:
            manual = client.request("GET", f"/appPriceSchedules/{schedule_id}/manualPrices", params={"limit": 1}).get(
                "data"
            )
        except Exception as e:
            manual = None
            manual_err = str(e)
        if manual:
            return

        try:
            automatic = client.request(
                "GET", f"/appPriceSchedules/{schedule_id}/automaticPrices", params={"limit": 1}
            ).get("data")
        except Exception as e:
            automatic = None
            automatic_err = str(e)
        if automatic:
            return

        if manual_err is not None or automatic_err is not None:
            info(
                "Could not verify pricing via appPriceSchedule endpoints; attempting to create Free pricing.\n"
                f"  manualPrices error: {manual_err}\n"
                f"  automaticPrices error: {automatic_err}"
            )

    territory = (base_territory_id or "USA").strip() or "USA"

    # Find a "free" price point.
    free_point_id: str | None = None
    try:
        points = client.request(
            "GET",
            f"/apps/{app_id}/appPricePoints",
            params={"filter[territory]": territory, "limit": 200},
        )
        for item in points.get("data") or []:
            if not isinstance(item, dict):
                continue
            attrs = item.get("attributes") or {}
            price = str(attrs.get("customerPrice") or "").strip()
            if price in ("0", "0.0", "0.00", "0.000", "0.0000"):
                free_point_id = item.get("id")
                break
    except Exception:
        free_point_id = None

    if not free_point_id:
        die("Pricing not set (could not find Free price point and legacy /prices is unavailable).")

    info(f"Pricing not set; creating Free price schedule (base territory {territory})…")
    # Inline creation IDs must be local IDs in the form '${local-id}'.
    manual_price_id = "${manualPrice0}"
    payload = {
        "data": {
            "type": "appPriceSchedules",
            "relationships": {
                "app": {"data": {"type": "apps", "id": app_id}},
                "baseTerritory": {"data": {"type": "territories", "id": territory}},
                "manualPrices": {"data": [{"type": "appPrices", "id": manual_price_id}]},
            },
        },
        "included": [
            {
                "type": "appPrices",
                "id": manual_price_id,
                "attributes": {"startDate": None},
                "relationships": {"appPricePoint": {"data": {"type": "appPricePoints", "id": free_point_id}}},
            }
        ],
    }
    created_schedule_id: str | None = None
    try:
        created = client.request("POST", "/appPriceSchedules", payload=payload)
        if isinstance(created, dict):
            data = created.get("data")
            if isinstance(data, dict):
                created_schedule_id = data.get("id")
    except Exception as e:
        die(f"Pricing not set and failed to create Free price schedule: {e}")

    # Read-back verification: prefer direct GET by id (list filtering can be eventually consistent).
    if created_schedule_id:
        for _ in range(6):
            try:
                created_obj = client.request("GET", f"/appPriceSchedules/{created_schedule_id}")
                if (created_obj.get("data") or {}).get("id") == created_schedule_id:
                    return
            except Exception:
                pass
            time.sleep(2)

    # Fallback: poll list until the new schedule appears.
    for _ in range(6):
        try:
            data = client.request("GET", "/appPriceSchedules", params={"filter[app]": app_id, "limit": 10})
            schedules = data.get("data") or []
        except Exception:
            schedules = []
        if schedules:
            return
        time.sleep(2)

    die("Pricing not set (Free schedule creation did not appear in read-back).")


def verify_review_detail(client: ASCClient, version_id: str) -> None:
    # App Store Connect models the review contact info as an AppStoreReviewDetail
    # resource associated with the App Store Version.
    try:
        data = client.request("GET", f"/appStoreVersions/{version_id}/appStoreReviewDetail")
    except Exception as e:
        die(f"App Review contact info missing (appStoreReviewDetail not found): {e}")
    detail = data.get("data") or {}
    attrs = (detail.get("attributes") or {}) if isinstance(detail, dict) else {}
    if not (attrs.get("contactEmail") or "").strip():
        die("App Review contactEmail is missing.")
    if not (attrs.get("contactPhone") or "").strip():
        die("App Review contactPhone is missing.")


def declares_background_audio(info_plist_path: str = IOS_INFO_PLIST_PATH) -> bool:
    try:
        with open(info_plist_path, "rb") as f:
            info_plist = plistlib.load(f)
    except FileNotFoundError:
        return False
    modes = info_plist.get("UIBackgroundModes") or []
    return isinstance(modes, list) and "audio" in modes


def ensure_background_audio_review_note(
    client: ASCClient,
    version_id: str,
    *,
    info_plist_path: str = IOS_INFO_PLIST_PATH,
) -> None:
    data = client.request("GET", f"/appStoreVersions/{version_id}/appStoreReviewDetail")
    detail = data.get("data") or {}
    detail_id = detail.get("id") or ""
    attrs = detail.get("attributes") or {}
    current_notes = (attrs.get("notes") or "").strip()
    if not declares_background_audio(info_plist_path):
        cleaned_notes = current_notes.replace(BACKGROUND_AUDIO_REVIEW_NOTE, "").strip()
        if cleaned_notes != current_notes:
            if not detail_id:
                die("App Review detail is missing an id; cannot remove stale background-audio review notes.")
            patch_resource_attributes(
                client,
                path=f"/appStoreReviewDetails/{detail_id}",
                type_name="appStoreReviewDetails",
                resource_id=detail_id,
                attrs={"notes": cleaned_notes},
            )
            info("Removed stale background-audio App Review notes.")
        elif "UIBackgroundModes=audio" in current_notes:
            die("App Review notes still mention UIBackgroundModes=audio, but Info.plist no longer declares it.")
        return

    if "UIBackgroundModes=audio" in current_notes and "Voice Callouts" in current_notes:
        return
    if not detail_id:
        die("App Review detail is missing an id; cannot update background-audio review notes.")

    notes = f"{current_notes}\n\n{BACKGROUND_AUDIO_REVIEW_NOTE}".strip()
    patch_resource_attributes(
        client,
        path=f"/appStoreReviewDetails/{detail_id}",
        type_name="appStoreReviewDetails",
        resource_id=detail_id,
        attrs={"notes": notes},
    )
    info("Updated App Review notes with background-audio test instructions.")


def ensure_tester_unlock_review_note(client: ASCClient, version_id: str) -> None:
    detail = client.request("GET", f"/appStoreVersions/{version_id}/appStoreReviewDetail").get("data") or {}
    current_notes = ((detail.get("attributes") or {}).get("notes") or "").strip()
    if TESTER_UNLOCK_REVIEW_NOTE in current_notes:
        return
    detail_id = detail.get("id") or ""
    if not detail_id:
        die("App Review detail is missing an id; cannot add the tester unlock review note.")
    patch_resource_attributes(
        client,
        path=f"/appStoreReviewDetails/{detail_id}",
        type_name="appStoreReviewDetails",
        resource_id=detail_id,
        attrs={"notes": f"{current_notes}\n\n{TESTER_UNLOCK_REVIEW_NOTE}".strip()},
    )
    info("Added the tester unlock to the App Review notes.")


def _list_app_infos(client: ASCClient, app_id: str) -> list[dict[str, Any]]:
    params = {
        "limit": 200,
        "fields[appInfos]": "appStoreState",
    }
    if hasattr(client, "get_all"):
        infos = client.get_all(f"/apps/{app_id}/appInfos", params=params)
    else:
        payload = client.request("GET", f"/apps/{app_id}/appInfos", params=params)
        infos = payload.get("data") or []
    return [it for it in infos if isinstance(it, dict)]


def _ordered_app_infos_for_version(
    client: ASCClient, app_id: str, version_id: str | None = None
) -> tuple[list[dict[str, Any]], list[str]]:
    errors: list[str] = []
    version_state: str | None = None
    if version_id:
        try:
            version_state = get_version_state(client, version_id)
        except Exception as e:
            errors.append(f"version /appStoreVersions/{version_id}: {e}")

    infos: list[dict[str, Any]] = []
    try:
        infos = _list_app_infos(client, app_id)
    except Exception as e:
        errors.append(f"app /apps/{app_id}/appInfos: {e}")
        return [], errors

    if not version_state:
        return infos, errors

    matching: list[dict[str, Any]] = []
    other: list[dict[str, Any]] = []
    for info_obj in infos:
        state = (info_obj.get("attributes") or {}).get("appStoreState")
        if state == version_state:
            matching.append(info_obj)
        else:
            other.append(info_obj)
    return matching + other, errors


def verify_age_rating(client: ASCClient, app_id: str, version_id: str | None = None) -> None:
    # Apple currently exposes AgeRatingDeclaration from App Info:
    #   GET /v1/appInfos/{id}/ageRatingDeclaration
    # The older App Store Version relationship is deprecated and now returns PATH_ERROR
    # for this app, so prefer the App Info path and only use the version path as a fallback.
    errors: list[str] = []
    app_infos, info_errors = _ordered_app_infos_for_version(client, app_id, version_id)
    errors.extend(info_errors)

    for info_obj in app_infos:
        app_info_id = info_obj.get("id")
        if not isinstance(app_info_id, str) or not app_info_id:
            continue
        try:
            data = client.request("GET", f"/appInfos/{app_info_id}/ageRatingDeclaration")
            if data.get("data"):
                return
        except Exception as e:
            errors.append(f"appInfo /appInfos/{app_info_id}/ageRatingDeclaration: {e}")

    if version_id:
        try:
            data = client.request("GET", f"/appStoreVersions/{version_id}/ageRatingDeclaration")
            if data.get("data"):
                return
        except Exception as e:
            errors.append(f"version /appStoreVersions/{version_id}/ageRatingDeclaration: {e}")

    detail = "\n  ".join(errors)
    die("Age Rating declaration not found. Complete Age Rating in App Store Connect.\n  " + detail)


def _list_review_submissions(client: ASCClient, app_id: str) -> list[dict[str, Any]]:
    params = {"limit": 200, "fields[reviewSubmissions]": "platform,state,submittedDate"}
    if hasattr(client, "get_all"):
        return client.get_all(f"/apps/{app_id}/reviewSubmissions", params=params)
    payload = client.request("GET", f"/apps/{app_id}/reviewSubmissions", params=params)
    return payload.get("data") or []


def _list_review_submission_items(client: ASCClient, submission_id: str) -> list[dict[str, Any]]:
    # JSON:API sparse fieldset: if we list only "state", the server omits the
    # relationships block, and _find_submission_for_version will never match on
    # appStoreVersion id — producing STATE_ERROR.ITEM_PART_OF_ANOTHER_SUBMISSION
    # 409s when the version is silently retained on an older submission.
    data = client.request(
        "GET",
        f"/reviewSubmissions/{submission_id}/items",
        params={
            "limit": 200,
            "include": "appStoreVersion,appCustomProductPageVersion",
            "fields[reviewSubmissionItems]": "state,appStoreVersion,appCustomProductPageVersion",
        },
    )
    return data.get("data") or []


def _find_submission_for_version(
    client: ASCClient, *, app_id: str, version_id: str
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    for submission in _list_review_submissions(client, app_id):
        submission_id = submission.get("id")
        if not isinstance(submission_id, str) or not submission_id:
            continue
        for item in _list_review_submission_items(client, submission_id):
            rel_version = ((item.get("relationships") or {}).get("appStoreVersion") or {}).get("data") or {}
            if rel_version.get("id") == version_id:
                return submission, item
    return None, None


def _find_reusable_empty_submission(client: ASCClient, *, app_id: str) -> dict[str, Any] | None:
    for submission in _list_review_submissions(client, app_id):
        submission_id = submission.get("id")
        if not isinstance(submission_id, str) or not submission_id:
            continue
        attrs = submission.get("attributes") or {}
        if (attrs.get("state") or "").upper() != "READY_FOR_REVIEW":
            continue
        if attrs.get("submittedDate"):
            continue
        if _list_review_submission_items(client, submission_id):
            continue
        return submission
    return None


def _is_terminal_review_submission_state(state: str) -> bool:
    return state.upper() in {
        "CANCELED",
        "CANCELLED",
        "COMPLETE",
    }


def _create_review_submission(client: ASCClient, *, app_id: str) -> dict[str, Any]:
    payload = {
        "data": {
            "type": "reviewSubmissions",
            "attributes": {"platform": "IOS"},
            "relationships": {"app": {"data": {"type": "apps", "id": app_id}}},
        }
    }
    return client.request("POST", "/reviewSubmissions", payload=payload).get("data") or {}


def _create_review_submission_item(client: ASCClient, *, submission_id: str, version_id: str) -> dict[str, Any]:
    payload = {
        "data": {
            "type": "reviewSubmissionItems",
            "relationships": {
                "reviewSubmission": {"data": {"type": "reviewSubmissions", "id": submission_id}},
                "appStoreVersion": {"data": {"type": "appStoreVersions", "id": version_id}},
            },
        }
    }
    return client.request("POST", "/reviewSubmissionItems", payload=payload).get("data") or {}


def _create_subscription_review_item(client: ASCClient, *, submission_id: str, subscription_id: str) -> dict[str, Any]:
    """Attach a subscription to a review submission as a reviewSubmissionItem."""
    payload = {
        "data": {
            "type": "reviewSubmissionItems",
            "relationships": {
                "reviewSubmission": {"data": {"type": "reviewSubmissions", "id": submission_id}},
                "subscription": {"data": {"type": "subscriptions", "id": subscription_id}},
            },
        }
    }
    return client.request("POST", "/reviewSubmissionItems", payload=payload).get("data") or {}


def _find_pending_subscription_ids(client: ASCClient, app_id: str) -> list[tuple[str, str]]:
    """Return list of (subscription_id, name) for subscriptions pending review."""
    results: list[tuple[str, str]] = []
    try:
        resp = client.request("GET", f"/apps/{app_id}/subscriptionGroups", params={"limit": 50})
        groups = (resp.get("data") if isinstance(resp.get("data"), list) else [resp.get("data")]) if resp.get("data") else []
        for group in groups:
            if not group:
                continue
            group_id = group.get("id")
            if not group_id:
                continue
            subs_resp = client.request("GET", f"/subscriptionGroups/{group_id}/subscriptions", params={"limit": 50})
            subs = subs_resp.get("data") or []
            if not isinstance(subs, list):
                subs = [subs]
            for sub in subs:
                if not sub:
                    continue
                sub_state = ((sub.get("attributes") or {}).get("state") or "").upper()
                sub_name = (sub.get("attributes") or {}).get("name", "")
                sub_id = sub.get("id", "")
                if sub_state in ("READY_TO_SUBMIT", "WAITING_FOR_REVIEW"):
                    results.append((sub_id, sub_name))
    except Exception as e:
        die(f"Failed to enumerate subscriptions for review attachment: {e}")
    return results


def _mark_review_submission_item_resolved(client: ASCClient, *, item_id: str) -> dict[str, Any]:
    payload = {
        "data": {
            "type": "reviewSubmissionItems",
            "id": item_id,
            "attributes": {"resolved": True},
        }
    }
    return client.request("PATCH", f"/reviewSubmissionItems/{item_id}", payload=payload).get("data") or {}


def _submit_review_submission(
    client: ASCClient,
    *,
    submission_id: str,
    retries: int = 6,
    retry_delay: int = 10,
) -> dict[str, Any]:
    payload = {
        "data": {
            "type": "reviewSubmissions",
            "id": submission_id,
            "attributes": {"submitted": True},
        }
    }
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            return client.request("PATCH", f"/reviewSubmissions/{submission_id}", payload=payload).get("data") or {}
        except Exception as exc:
            last_error = exc
            msg = str(exc)
            if "already in progress" in msg.lower():
                info(f"Review submission {submission_id} is already in progress.")
                return client.request("GET", f"/reviewSubmissions/{submission_id}").get("data") or {}
            if "not ready to be submitted yet" not in msg.lower() or attempt == retries:
                raise
            info(
                f"Review submission {submission_id} not ready yet; retrying in {retry_delay}s "
                f"({attempt}/{retries})…"
            )
            time.sleep(retry_delay)
    if last_error:
        raise last_error
    raise AssertionError("unreachable")


def _guard_pending_subscription_review(client: ASCClient, app_id: str) -> None:
    """Fail fast when subscriptions require manual App Store Connect review handling.

    Apple does not support attaching the first subscription to an app review submission
    through the App Store Connect API. Submitting the app version alone produces a false
    green in CI and gets rejected by App Review, so stop before creating/submitting a
    review submission when any subscription is still pending review work.
    """
    blockers: list[tuple[str, str]] = []

    try:
        resp = client.request(
            "GET",
            f"/apps/{app_id}/subscriptionGroups",
            params={"limit": 50},
        )
        groups = (resp.get("data") if isinstance(resp.get("data"), list) else [resp.get("data")]) if resp.get("data") else []
        for group in groups:
            if not group:
                continue
            group_id = group.get("id")
            if not group_id:
                continue
            subs_resp = client.request(
                "GET",
                f"/subscriptionGroups/{group_id}/subscriptions",
                params={"limit": 50},
            )
            subs = subs_resp.get("data") or []
            if not isinstance(subs, list):
                subs = [subs]
            for sub in subs:
                if not sub:
                    continue
                sub_state = ((sub.get("attributes") or {}).get("state") or "").upper()
                sub_name = (sub.get("attributes") or {}).get("name", "")
                if sub_state in ("READY_TO_SUBMIT", "WAITING_FOR_REVIEW", "IN_REVIEW"):
                    blockers.append((sub_name or "Unnamed subscription", sub_state))
    except Exception as e:
        info(f"Warning: could not enumerate subscriptions for review: {e}")
        return

    if not blockers:
        return

    details = ", ".join(f"{name} [{state}]" for name, state in blockers)
    die(
        "Subscription review cannot be completed through this API submit path. "
        f"Pending subscription(s): {details}. "
        "Apple requires the first subscription to be submitted with the app binary "
        "through appstoreconnect.apple.com, and later subscription-only reviews use "
        "/v1/subscriptionSubmissions. Attach the subscription from the iOS App version "
        "page's In-App Purchases and Subscriptions section before retrying this workflow. "
        f"Reference: {SUBSCRIPTION_REVIEW_DOC_URL}"
    )

def submit_for_review(client: ASCClient, app_id: str, version_id: str, *, attach_subscriptions: bool = False) -> None:
    pending_subs: list[tuple[str, str]] = []
    if attach_subscriptions:
        info("--attach-subscriptions: bypassing subscription guard; will attach subscriptions to submission.")
        pending_subs = _find_pending_subscription_ids(client, app_id)
    else:
        _guard_pending_subscription_review(client, app_id=app_id)

    submission, item = _find_submission_for_version(client, app_id=app_id, version_id=version_id)
    if submission:
        sub_state = (submission.get("attributes") or {}).get("state", "UNKNOWN")
        info(f"Found existing review submission {submission.get('id')} (state={sub_state}).")
        if _is_terminal_review_submission_state(str(sub_state)):
            info(
                f"Ignoring terminal review submission {submission.get('id')} "
                f"(state={sub_state}); creating a fresh submission for this version."
            )
            submission = None
            item = None
        elif attach_subscriptions and sub_state in ("WAITING_FOR_REVIEW", "IN_REVIEW"):
            if pending_subs:
                pending_names = ", ".join(name or sub_id for sub_id, name in pending_subs)
                die(
                    "Existing review submission is already waiting for review, and App Store Connect "
                    "does not support deleting review submissions via API. "
                    f"Pending subscriptions still need manual handling: {pending_names}."
                )
            info(
                f"Existing review submission {submission.get('id')} is already waiting for review and "
                "no pending subscriptions were found; skipping resubmission."
            )
            return
    else:
        submission = _find_reusable_empty_submission(client, app_id=app_id)
        if submission:
            info(f"Reusing empty review submission {submission.get('id')} to avoid ASC concurrency-limit failures.")
        else:
            info("No existing review submission found for this version; creating one.")

    if not submission:
        submission = _create_review_submission(client, app_id=app_id)
        submission_id = str(submission.get("id") or "")
        if not submission_id:
            die("Failed to create review submission (missing submission id in response).")
        item = _create_review_submission_item(client, submission_id=submission_id, version_id=version_id)
    else:
        submission_id = str(submission.get("id") or "")
        if not submission_id:
            die("Existing review submission is missing an id.")
        if not item:
            item = _create_review_submission_item(client, submission_id=submission_id, version_id=version_id)

    item_id = str((item or {}).get("id") or "")
    item_state = ((item or {}).get("attributes") or {}).get("state", "UNKNOWN")
    if not item_id:
        die("Review submission item is missing an id.")

    if item_state == "REJECTED":
        info(f"Resolving rejected review submission item {item_id} for resubmission…")
        item = _mark_review_submission_item_resolved(client, item_id=item_id)
        item_state = ((item or {}).get("attributes") or {}).get("state", item_state)
        info(f"Review submission item {item_id} state: {item_state}")

    if attach_subscriptions:
        if pending_subs:
            for sub_id, sub_name in pending_subs:
                info(f"Attaching subscription '{sub_name}' (id={sub_id}) to review submission {submission_id}…")
                sub_item = _create_subscription_review_item(client, submission_id=submission_id, subscription_id=sub_id)
                sub_item_id = (sub_item or {}).get("id", "")
                info(f"Subscription review item created: {sub_item_id}")
        else:
            info("No pending subscriptions found to attach.")

    submission = _submit_review_submission(client, submission_id=submission_id)
    info(
        "Review submission "
        f"{submission_id} state: {((submission or {}).get('attributes') or {}).get('state', 'UNKNOWN')}"
    )


def hold_for_manual_release(client: ASCClient, version_id: str) -> None:
    """Make an approved version wait for a person instead of going live by itself."""
    try:
        result = apply_release_type(client, version_id=version_id, release_type="MANUAL")
    except AscClientError as exc:
        die(f"Could not set manual release, so the version could go live by itself after approval: {exc}")
    info(f"Release type: {result}")


def get_version_state(client: ASCClient, version_id: str) -> str:
    data = client.request(
        "GET",
        f"/appStoreVersions/{version_id}",
        params={"fields[appStoreVersions]": "versionString,appStoreState"},
    )
    attrs = (data.get("data") or {}).get("attributes") or {}
    return attrs.get("appStoreState", "UNKNOWN")


def wait_for_state(client: ASCClient, version_id: str, *, timeout: int, poll_interval: int) -> str:
    deadline = time.time() + timeout
    while True:
        state = get_version_state(client, version_id)
        info(f"App Store version state: {state}")
        if state in ("WAITING_FOR_REVIEW", "IN_REVIEW", "PENDING_DEVELOPER_RELEASE", "READY_FOR_SALE"):
            return state
        if state in ("REJECTED", "DEVELOPER_REJECTED", "INVALID_BINARY", "METADATA_REJECTED", "REMOVED_FROM_SALE"):
            die(f"Submission entered a terminal failure state: {state}")
        if time.time() >= deadline:
            die(f"Timed out waiting for submitted state; last state={state}")
        time.sleep(poll_interval)


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Submit an App Store version for review (App Store Connect API).")
    p.add_argument("--bundle-id", default="com.igorganapolsky.randomtimer")
    p.add_argument("--version", required=True, help="CFBundleShortVersionString to submit (e.g. 1.1.0).")
    p.add_argument("--build-number", default="",
                   help="CFBundleVersion of the tested build. Required to submit.")
    p.add_argument("--locale", default="en-US")
    p.add_argument("--dry-run", action="store_true", help="Run preflight only; do not attach/submit.")
    p.add_argument("--wait", action="store_true", help="Wait and read back submitted state.")
    p.add_argument("--attach-subscriptions", action="store_true",
                   help="Attach pending subscriptions to the review submission via API.")
    p.add_argument("--timeout", type=int, default=900)
    p.add_argument("--poll-interval", type=int, default=20)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    try:
        client = ASCClient.from_env(timeout=30)
    except AscClientError as exc:
        die(str(exc), code=2)

    app = get_app(client, args.bundle_id)
    app_id = app["id"]
    info(f"App: {args.bundle_id} (id={app_id})")

    # Hard preflight checks (fail fast if store listing is incomplete).
    app_info_loc_attrs = verify_app_info(client, app_id, args.locale)
    verify_pricing(client, app_id)

    version_id, state = find_or_create_app_store_version(client, app_id, args.version)
    info(f"App Store version id={version_id} state={state}")
    verify_review_detail(client, version_id)
    ensure_background_audio_review_note(client, version_id)
    if not args.dry_run:
        ensure_tester_unlock_review_note(client, version_id)
    verify_age_rating(client, app_id, version_id)

    # If already in a submitted/in-review state, do nothing — unless attaching subscriptions.
    if state in ("WAITING_FOR_REVIEW", "IN_REVIEW", "PENDING_DEVELOPER_RELEASE", "READY_FOR_SALE"):
        if args.attach_subscriptions:
            info(f"Already submitted ({state}) but --attach-subscriptions requested; will cancel and recreate.")
        else:
            info(f"Already submitted: {state}")
            if state in ("WAITING_FOR_REVIEW", "IN_REVIEW") and not args.dry_run:
                hold_for_manual_release(client, version_id)
            return 0

    if not args.dry_run and not args.build_number:
        die("Pass --build-number with the tested build; the newest upload may not be the tested one.")

    locale_codes = list_app_store_version_locale_codes(client, version_id)
    if not locale_codes:
        die("No App Store version localizations found for this version.")
    info(f"Syncing App Store version metadata for locales: {', '.join(locale_codes)}")
    primary_loc: dict[str, Any] | None = None
    for code in locale_codes:
        loc = get_version_localization(client, version_id, code)
        if code == args.locale:
            primary_loc = loc
    if primary_loc is None:
        die(f"Primary locale {args.locale!r} not found in version localizations: {locale_codes}")
    loc_id = primary_loc["id"]
    loc_attrs = primary_loc.get("attributes") or {}

    # Support URL may live on App Store version localization (newer ASC API) or on App Info localization
    # (older ASC API). Accept either, but require a non-empty https:// URL.
    support_url = (
        (loc_attrs.get("supportUrl") or "").strip()
        or (loc_attrs.get("supportURL") or "").strip()
        or (app_info_loc_attrs.get("supportUrl") or "").strip()
        or (app_info_loc_attrs.get("supportURL") or "").strip()
    )
    ensure_https(support_url, "Support URL")

    counts = screenshot_counts(client, loc_id)
    info(f"Screenshot counts: {counts}")
    verify_screenshots(counts)

    if args.dry_run:
        info("Dry-run mode: preflight passed; skipping build attach + submission.")
        return 0

    build_id = select_valid_build_id(client, app_id, args.version, args.build_number)
    # Skip build attachment if version is already submitted (build already attached)
    if state not in ("WAITING_FOR_REVIEW", "IN_REVIEW", "PENDING_DEVELOPER_RELEASE", "READY_FOR_SALE"):
        attach_build(client, version_id, build_id)
    elif attached_build_id(client, version_id) != build_id:
        die(f"Version is {state} with another build than {args.build_number}; not resubmitting it.")
    else:
        info(f"Version is {state}; build {args.build_number} is already attached.")
    if state not in ("PENDING_DEVELOPER_RELEASE", "READY_FOR_SALE"):
        hold_for_manual_release(client, version_id)
    submit_for_review(client, app_id, version_id, attach_subscriptions=args.attach_subscriptions)

    if args.wait:
        wait_for_state(client, version_id, timeout=args.timeout, poll_interval=args.poll_interval)

    info("Submit-for-review request sent.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
