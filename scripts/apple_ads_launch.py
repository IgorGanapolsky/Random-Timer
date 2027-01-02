#!/usr/bin/env python3
"""Launch Apple Ads campaign via Apple Ads Platform API v1.

Reads campaign config from marketing/data/paid_campaigns.json,
authenticates via OAuth client_credentials JWT, creates campaign + ad groups +
keywords against https://api.ads.apple.com/v1, and verifies the campaign.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import jwt
    import requests
except ImportError:
    print("ERROR: pip install PyJWT cryptography requests")
    sys.exit(1)


BASE_URL = "https://api.ads.apple.com/v1"
ADAM_ID = 6758355312  # iOS App Store ID


def _extract_result(payload: Dict[str, Any]) -> Any:
    """Return Platform API v1 ``result`` envelope (with legacy ``data`` fallback)."""
    if "result" in payload:
        return payload["result"]
    return payload.get("data")


def resolve_ad_account_id() -> int:
    """Resolve Apple Ads Platform API adAccountId (fallback to legacy org id env var)."""
    raw = (
        os.environ.get("APPLE_ADS_AD_ACCOUNT_ID", "").strip()
        or os.environ.get("APPLE_ADS_ORG_ID", "").strip()
        or "20617940"
    )
    return int(raw)


def _safe_json(resp: requests.Response, context: str) -> Dict[str, Any]:
    try:
        data = resp.json()
    except Exception as exc:
        raise RuntimeError(
            f"{context} returned non-JSON payload: HTTP {resp.status_code} body={resp.text[:400]!r}"
        ) from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"{context} returned unexpected JSON type: {type(data).__name__}")
    return data


def load_env():
    """Load .env file into os.environ."""
    env_path = Path(__file__).resolve().parent.parent / ".env"
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" in line:
                key, _, val = line.partition("=")
                val = val.strip().strip("'\"")
                os.environ.setdefault(key.strip(), val)


def generate_jwt_token() -> str:
    """Generate ES256 client-secret JWT for Apple Ads Platform API OAuth."""
    key_id = os.environ["APPLE_ADS_KEY_ID"]
    client_id = os.environ["APPLE_ADS_CLIENT_ID"]
    team_id = os.environ["APPLE_ADS_TEAM_ID"]

    key_path = os.environ.get("APPLE_ADS_PRIVATE_KEY_PATH", "private-key.pem")
    if not os.path.isabs(key_path):
        key_path = str(Path(__file__).resolve().parent.parent / key_path)

    private_key = Path(key_path).read_text()

    now = int(time.time())
    payload = {
        "sub": client_id,
        "aud": "https://appleid.apple.com",
        "iat": now,
        "exp": now + 3600,
        "iss": team_id,
    }
    headers = {
        "alg": "ES256",
        "kid": key_id,
    }
    return jwt.encode(payload, private_key, algorithm="ES256", headers=headers)


def get_access_token(client_secret: str) -> str:
    """Exchange JWT for OAuth access token."""
    client_id = os.environ["APPLE_ADS_CLIENT_ID"]
    resp = requests.post(
        "https://appleid.apple.com/auth/oauth2/token",
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": "searchadsorg",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    resp.raise_for_status()
    data = _safe_json(resp, "OAuth token exchange")
    token = data.get("access_token")
    if not isinstance(token, str) or not token:
        raise RuntimeError("OAuth token exchange returned no access_token")
    return token


def api_headers(access_token: str, ad_account_id: int) -> Dict[str, str]:
    return {
        "Authorization": f"Bearer {access_token}",
        "X-AP-Context": f"adAccountId={ad_account_id}",
        "Content-Type": "application/json",
    }


def api_get(path: str, headers: Dict[str, str]) -> Dict[str, Any]:
    url = f"{BASE_URL}{path}"
    resp = requests.get(url, headers=headers, timeout=30)
    resp.raise_for_status()
    return _safe_json(resp, f"GET {path}")


def api_post(path: str, headers: Dict[str, str], payload: Any) -> Dict[str, Any]:
    url = f"{BASE_URL}{path}"
    resp = requests.post(url, headers=headers, json=payload, timeout=30)
    if resp.status_code >= 400:
        print(f"ERROR {resp.status_code}: {resp.text}")
        resp.raise_for_status()
    return _safe_json(resp, f"POST {path}")


def api_put(path: str, headers: Dict[str, str], payload: Any) -> Dict[str, Any]:
    url = f"{BASE_URL}{path}"
    resp = requests.put(url, headers=headers, json=payload, timeout=30)
    if resp.status_code >= 400:
        print(f"ERROR {resp.status_code}: {resp.text}")
        resp.raise_for_status()
    return _safe_json(resp, f"PUT {path}")


def list_campaigns(headers: Dict[str, str], page_size: int = 100) -> List[Dict[str, Any]]:
    """List campaigns via Platform API v1 POST /campaigns/query until an empty page."""
    campaigns: List[Dict[str, Any]] = []
    offset = 0
    while True:
        response = api_post(
            "/campaigns/query",
            headers,
            {"pagination": {"offset": offset, "pageSize": page_size}},
        )
        raw_page = _extract_result(response)
        if isinstance(raw_page, dict):
            page = raw_page.get("items") or raw_page.get("campaigns") or []
        elif isinstance(raw_page, list):
            page = raw_page
        else:
            page = []
        if not page:
            break
        campaigns.extend(item for item in page if isinstance(item, dict))
        if len(page) < page_size:
            break
        offset += len(page)
    return campaigns


def create_campaign(headers: Dict[str, str], budget: float, ad_account_id: Optional[int] = None) -> int:
    """Create a campaign via Platform API v1. Returns campaign ID."""
    account_id = ad_account_id if ad_account_id is not None else resolve_ad_account_id()
    payload = {
        "adAccountId": account_id,
        "name": "Random Tactical Timer - Search v1",
        "promotedObjectType": "APPSTORE_APP",
        "promotedObjectId": str(ADAM_ID),
        "billingEvent": "TAPS",
        "dailyBudget": {"value": {"amount": str(budget), "currency": "USD"}},
        "targeting": {
            "supplySource": {"include": ["APPSTORE"]},
            "supplyPlacement": {"include": ["APPSTORE_SEARCH_RESULTS"]},
            "countryOrRegion": {"include": ["US"]},
        },
        "bidStrategy": {
            "bidStrategyType": "MANUAL_CPT",
            "bidStrategyGoal": "TAP",
        },
        "status": "ENABLED",
    }
    print(f"Creating campaign with ${budget}/day budget...")
    response = api_post("/campaigns", headers, payload)
    created = _extract_result(response) or {}
    campaign_id = int(created["id"])
    print(f"  Campaign created: ID={campaign_id}")
    return campaign_id


def create_ad_group(
    headers: Dict[str, str],
    campaign_id: int,
    name: str,
    default_bid: float,
    auto_keywords: bool = False,
) -> int:
    """Create an ad group via Platform API v1. Returns ad group ID."""
    import datetime as dt

    start = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    payload = {
        "campaignId": campaign_id,
        "name": name,
        "bidStrategy": {"bid": {"amount": str(default_bid), "currency": "USD"}},
        "automatedKeywordsOptIn": auto_keywords,
        "pricingModel": "CPT",
        "status": "ENABLED",
        "startTime": start,
    }
    print(f"  Creating ad group: {name} (bid=${default_bid})...")
    response = api_post("/adgroups", headers, payload)
    created = _extract_result(response) or {}
    ag_id = int(created["id"])
    print(f"    Ad group created: ID={ag_id}")
    return ag_id


def _count_bulk_create_items(response: Dict[str, Any]) -> tuple[int, List[Any]]:
    raw = _extract_result(response)
    if isinstance(raw, dict):
        items = raw.get("items") or []
    elif isinstance(raw, list):
        items = raw
    else:
        items = []

    created = 0
    errors: List[Any] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        item_err = item.get("error")
        if item_err:
            errors.append(item_err)
        else:
            created += 1
    top_error = response.get("error")
    if top_error:
        errors.append(top_error)
    return created, errors


def add_keywords(
    headers: Dict[str, str],
    campaign_id: int,
    ad_group_id: int,
    keywords: List[Dict[str, Any]],
    match_type: str,
    bid: float,
) -> int:
    """Add targeting keywords via Platform API v1 bulk-create. Returns count added."""
    apple_match = "EXACT" if match_type == "exact" else "BROAD"
    items = []
    for idx, kw in enumerate(keywords, start=1):
        items.append(
            {
                "correlationId": idx,
                "data": {
                    "campaignId": campaign_id,
                    "adGroupId": ad_group_id,
                    "text": kw["text"],
                    "matchType": apple_match,
                    "bid": {"amount": str(bid), "currency": "USD"},
                    "status": "ENABLED",
                },
            }
        )

    response = api_post(
        "/keywords/bulk-create",
        headers,
        {"items": items, "allowPartialSuccess": True},
    )
    created, errors = _count_bulk_create_items(response)
    print(f"    Added {created} keywords ({apple_match}), {len(errors)} errors")
    if errors:
        for e in errors[:3]:
            print(f"      Error: {e}")
    return created


def add_negative_keywords(
    headers: Dict[str, str],
    campaign_id: int,
    negatives: List[str],
) -> int:
    """Add campaign-level negative keywords via Platform API v1 bulk-create."""
    items = [
        {
            "correlationId": idx,
            "data": {
                "campaignId": campaign_id,
                "text": kw,
                "matchType": "EXACT",
            },
        }
        for idx, kw in enumerate(negatives, start=1)
    ]
    response = api_post(
        "/negative-keywords/bulk-create",
        headers,
        {"items": items, "allowPartialSuccess": True},
    )
    created, errors = _count_bulk_create_items(response)
    print(f"  Added {created} negative keywords ({len(errors)} errors)")
    return created


def enable_campaign(headers: Dict[str, str], campaign_id: int) -> str:
    """Verify campaign is enabled (created with ENABLED status)."""
    response = api_get(f"/campaigns/{campaign_id}", headers)
    data = _extract_result(response) or {}
    status = data.get("status", "UNKNOWN")
    display = data.get("displayStatus") or data.get("systemStatus") or "UNKNOWN"
    print(f"  Campaign status: {status}, display: {display}")
    return status


def verify_campaign(headers: Dict[str, str], campaign_id: int) -> Dict[str, Any]:
    """Read back campaign to verify it's live."""
    response = api_get(f"/campaigns/{campaign_id}", headers)
    data = _extract_result(response) or {}
    daily_budget = data.get("dailyBudget")
    if isinstance(daily_budget, dict) and "value" in daily_budget:
        daily_budget = daily_budget.get("value")
    return {
        "id": data.get("id"),
        "name": data.get("name"),
        "status": data.get("status"),
        "displayStatus": data.get("displayStatus") or data.get("systemStatus"),
        "dailyBudget": daily_budget,
    }


def read_no_scale_lock(repo_root: Path) -> tuple[bool, str]:
    report_path = repo_root / "marketing" / "data" / "north_star.json"
    if not report_path.exists():
        return False, ""
    try:
        payload = json.loads(report_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError) as exc:
        return True, f"north_star.json unreadable ({exc})"
    paid = payload.get("paid", {}) if isinstance(payload, dict) else {}
    if not isinstance(paid, dict):
        return True, "paid section missing from north_star.json"
    lock = paid.get("no_scale_lock")
    if isinstance(lock, dict) and "active" in lock:
        active = bool(lock.get("active"))
        reasons = lock.get("reasons") if isinstance(lock.get("reasons"), list) else []
        reason = "; ".join(str(item) for item in reasons if item)
        if active:
            return True, reason or "no-scale lock active"
        return False, ""
    if paid.get("guardrail_violated"):
        return True, str(paid.get("guardrail_reason") or "paid attribution guardrail violated")
    return False, ""


def main() -> int:
    load_env()
    repo_root = Path(__file__).resolve().parent.parent

    locked, lock_reason = read_no_scale_lock(repo_root)
    if locked:
        print(f"ERROR: paid no-scale lock active; refusing launch. reason={lock_reason}")
        return 2

    required = ["APPLE_ADS_CLIENT_ID", "APPLE_ADS_TEAM_ID", "APPLE_ADS_KEY_ID"]
    missing = [k for k in required if not os.environ.get(k)]
    if missing:
        print(f"ERROR: Missing env vars: {missing}")
        return 1

    # Load campaign config
    config_path = repo_root / "marketing" / "data" / "paid_campaigns.json"
    config = json.loads(config_path.read_text())
    apple_campaign = None
    for c in config.get("campaigns", []):
        if c.get("platform") == "apple_search_ads":
            apple_campaign = c
            break

    if not apple_campaign:
        print("ERROR: No apple_search_ads campaign in paid_campaigns.json")
        return 1

    # Authenticate
    print("Authenticating with Apple Ads Platform API v1...")
    client_secret = generate_jwt_token()
    access_token = get_access_token(client_secret)
    ad_account_id = resolve_ad_account_id()
    hdrs = api_headers(access_token, ad_account_id)
    print(f"  Authenticated (adAccountId={ad_account_id})")

    # Check existing campaigns
    print("Checking existing campaigns...")
    existing_campaigns = list_campaigns(hdrs)
    print(f"  Found {len(existing_campaigns)} existing campaigns")

    # Reuse existing campaign or create new one
    budget = apple_campaign.get("daily_budget_usd", 10.0)
    campaign_id = None
    for ec in existing_campaigns:
        if "Random Tactical Timer" in ec.get("name", ""):
            campaign_id = ec["id"]
            print(f"  Reusing existing campaign: ID={campaign_id} ({ec['name']})")
            break
    if campaign_id is None:
        campaign_id = create_campaign(hdrs, budget, ad_account_id=ad_account_id)

    # Create ad groups and keywords
    total_keywords = 0
    for ag in apple_campaign.get("ad_groups", []):
        ag_name = ag["name"]
        match_type = ag.get("match_type", "exact")
        bid = ag.get("max_cpt_usd", 1.50)
        is_search = match_type == "search"

        ag_id = create_ad_group(hdrs, campaign_id, ag_name, bid, auto_keywords=is_search)
        keywords = ag.get("keywords", [])
        if keywords:
            count = add_keywords(hdrs, campaign_id, ag_id, keywords, match_type, bid)
            total_keywords += count

    # Add negative keywords
    negatives = apple_campaign.get("negative_keywords", [])
    if negatives:
        add_negative_keywords(hdrs, campaign_id, negatives)

    # Enable campaign
    print("Enabling campaign...")
    status = enable_campaign(hdrs, campaign_id)

    # Verify
    print("Verifying campaign...")
    verification = verify_campaign(hdrs, campaign_id)
    print(f"  Verification: {json.dumps(verification, indent=2)}")

    # Update config status
    apple_campaign["status"] = "active"
    apple_campaign["campaign_id"] = campaign_id
    apple_campaign["launched_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    config["history"].append({
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "action": "apple_search_ads_launched",
        "campaign_id": campaign_id,
        "keywords": total_keywords,
        "daily_budget_usd": budget,
    })
    config_path.write_text(json.dumps(config, indent=2) + "\n")
    print(f"Updated paid_campaigns.json: status=active, campaign_id={campaign_id}")

    print(f"\nDONE: Campaign {campaign_id} is {status} with {total_keywords} keywords at ${budget}/day")
    return 0


if __name__ == "__main__":
    sys.exit(main())
