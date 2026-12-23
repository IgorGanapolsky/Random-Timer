#!/usr/bin/env python3
"""Fetch live Apple Search Ads metrics and persist a local snapshot.

Outputs: marketing/data/apple_ads_live_metrics.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

try:
    import jwt
except ImportError:
    jwt = None  # type: ignore[assignment]

try:
    import requests
except ImportError:
    requests = None  # type: ignore[assignment]


APPLE_AUTH_URL = "https://appleid.apple.com/auth/oauth2/token"
APPLE_AUD = "https://appleid.apple.com"
APPLE_SCOPE = "searchadsorg"
APPLE_API_BASE = "https://api.ads.apple.com/v1"
DEFAULT_ADAM_ID = 6758355312


def _safe_json(resp: Any, context: str) -> Dict[str, Any]:
    try:
        data = resp.json()
    except Exception as exc:
        raise RuntimeError(
            f"{context} returned non-JSON payload: HTTP {getattr(resp, 'status_code', '?')} "
            f"body={str(getattr(resp, 'text', ''))[:400]!r}"
        ) from exc
    if not isinstance(data, dict):
        raise RuntimeError(f"{context} returned unexpected JSON type: {type(data).__name__}")
    return data


def load_env(repo_root: Path) -> None:
    env_path = repo_root / ".env"
    if not env_path.exists():
        return
    for line in env_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, raw = line.partition("=")
        key = key.strip()
        value = raw.strip().strip("'\"")
        os.environ.setdefault(key, value)


def _read_private_key(repo_root: Path) -> Optional[str]:
    inline = os.getenv("APPLE_ADS_PRIVATE_KEY", "").strip()
    if inline:
        return inline.replace("\\n", "\n")

    key_path = os.getenv("APPLE_ADS_PRIVATE_KEY_PATH", "").strip()
    if not key_path:
        return None
    p = Path(key_path)
    if not p.is_absolute():
        p = repo_root / key_path
    if not p.exists():
        return None
    return p.read_text(encoding="utf-8")


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _amount(value: Any) -> float:
    if isinstance(value, dict):
        if "value" in value and isinstance(value["value"], dict):
            return _to_float(value["value"].get("amount"))
        return _to_float(value.get("amount"))
    return _to_float(value)


def _extract_result(payload: Dict[str, Any]) -> Any:
    if "result" in payload:
        return payload["result"]
    return payload.get("data")


def _oauth_access_token() -> tuple[str, str]:
    if jwt is None or requests is None:
        return "", "missing dependencies: install PyJWT and requests"
    required = ["APPLE_ADS_CLIENT_ID", "APPLE_ADS_TEAM_ID", "APPLE_ADS_KEY_ID"]
    missing = [k for k in required if not os.getenv(k, "").strip()]
    if missing:
        return "", f"missing env vars: {', '.join(missing)}"

    repo_root = Path(__file__).resolve().parent.parent
    private_key = _read_private_key(repo_root)
    if not private_key:
        return "", "missing APPLE_ADS_PRIVATE_KEY or APPLE_ADS_PRIVATE_KEY_PATH"

    now = int(time.time())
    client_id = os.environ["APPLE_ADS_CLIENT_ID"].strip()
    key_id = os.environ["APPLE_ADS_KEY_ID"].strip()
    team_id = os.environ["APPLE_ADS_TEAM_ID"].strip()
    payload = {
        "sub": client_id,
        "aud": APPLE_AUD,
        "iat": now,
        "exp": now + 3600,
        "iss": team_id,
    }
    headers = {"alg": "ES256", "kid": key_id}
    client_secret = jwt.encode(payload, private_key, algorithm="ES256", headers=headers)

    resp = requests.post(
        APPLE_AUTH_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
            "scope": APPLE_SCOPE,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=30,
    )
    if resp.status_code >= 400:
        return "", f"oauth failed: HTTP {resp.status_code}"
    try:
        data = _safe_json(resp, "Apple Ads OAuth")
    except RuntimeError as exc:
        return "", str(exc)
    token = data.get("access_token", "")
    if not token:
        return "", "oauth failed: access token missing"
    return token, ""


def _ads_headers(access_token: str) -> tuple[Dict[str, str], str]:
    ad_account_id = (
        os.getenv("APPLE_ADS_AD_ACCOUNT_ID", "").strip()
        or os.getenv("APPLE_ADS_ORG_ID", "").strip()
    )
    if not ad_account_id:
        return {}, "missing APPLE_ADS_AD_ACCOUNT_ID / APPLE_ADS_ORG_ID"
    return {
        "Authorization": f"Bearer {access_token}",
        "X-AP-Context": f"adAccountId={ad_account_id}",
        "Content-Type": "application/json",
    }, ""


def _api_get(path: str, headers: Dict[str, str]) -> requests.Response:
    return requests.get(f"{APPLE_API_BASE}{path}", headers=headers, timeout=30)


def _api_post(path: str, headers: Dict[str, str], payload: Dict[str, Any]) -> requests.Response:
    return requests.post(f"{APPLE_API_BASE}{path}", headers=headers, json=payload, timeout=30)


def _query_campaigns(headers: Dict[str, str], page_size: int = 100) -> tuple[List[Dict[str, Any]], str]:
    """Query campaigns via Platform API v1 POST /campaigns/query until an empty page."""
    campaigns: List[Dict[str, Any]] = []
    offset = 0
    while True:
        resp = _api_post(
            "/campaigns/query",
            headers,
            {"pagination": {"offset": offset, "pageSize": page_size}},
        )
        if resp.status_code >= 400:
            return [], f"campaign list failed: HTTP {resp.status_code}"
        try:
            payload = _safe_json(resp, "Apple Ads campaign list")
        except RuntimeError as exc:
            return [], str(exc)
        raw_result = _extract_result(payload)
        if isinstance(raw_result, dict):
            page = raw_result.get("items") or raw_result.get("campaigns") or []
        elif isinstance(raw_result, list):
            page = raw_result
        else:
            page = []
        if not page:
            break
        campaigns.extend(item for item in page if isinstance(item, dict))
        if len(page) < page_size:
            break
        offset += len(page)
    return campaigns, ""


def _report_payload(window_days: int, campaign_ids: Optional[List[int]] = None) -> Dict[str, Any]:
    end = dt.date.today()
    start = end - dt.timedelta(days=max(1, window_days))
    payload: Dict[str, Any] = {
        "timeRange": {
            "start": start.isoformat(),
            "end": end.isoformat(),
            "timeZone": "UTC",
        },
        "pagination": {"offset": 0, "pageSize": 100},
    }
    if campaign_ids:
        payload["filters"] = [
            {"field": "id", "operator": "IN", "value": [str(cid) for cid in campaign_ids]}
        ]
    return payload


def _status_active(status: str, serving_status: str) -> bool:
    s = (status or "").upper()
    serving = (serving_status or "").upper()
    return s in {"ENABLED", "ACTIVE"} and serving in {"RUNNING", "ELIGIBLE", "SERVING", "LIMITED", ""}


def run(repo_root: Path, window_days: int = 30, adam_id: int = DEFAULT_ADAM_ID) -> Dict[str, Any]:
    output_path = repo_root / "marketing" / "data" / "apple_ads_live_metrics.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat()

    load_env(repo_root)
    token, err = _oauth_access_token()
    if not token:
        payload = {
            "generated_at": now,
            "source": "apple_ads_api",
            "status": "skipped",
            "status_reason": err,
            "window_days": window_days,
            "adam_id": adam_id,
            "campaign_count": 0,
            "active_campaign_count": 0,
            "campaigns": [],
            "metrics_30d": {
                "impressions": 0,
                "taps": 0,
                "spend_usd": 0.0,
                "installs": 0,
                "avg_cpt_usd": 0.0,
                "tap_install_cpi_usd": 0.0,
                "ttr": 0.0,
                "tap_install_rate": 0.0,
            },
            "finding": f"Apple Ads live check skipped: {err}",
            "snapshots": [],
        }
        output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return {
            "status": payload["status"],
            "output": str(output_path),
            "reason": payload["status_reason"],
            "campaign_count": 0,
            "active_campaign_count": 0,
        }

    headers, hdr_err = _ads_headers(token)
    if hdr_err:
        payload = {
            "generated_at": now,
            "source": "apple_ads_api",
            "status": "skipped",
            "status_reason": hdr_err,
            "window_days": window_days,
            "adam_id": adam_id,
            "campaign_count": 0,
            "active_campaign_count": 0,
            "campaigns": [],
            "metrics_30d": {
                "impressions": 0,
                "taps": 0,
                "spend_usd": 0.0,
                "installs": 0,
                "avg_cpt_usd": 0.0,
                "tap_install_cpi_usd": 0.0,
                "ttr": 0.0,
                "tap_install_rate": 0.0,
            },
            "finding": f"Apple Ads live check skipped: {hdr_err}",
            "snapshots": [],
        }
        output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return {
            "status": payload["status"],
            "output": str(output_path),
            "reason": payload["status_reason"],
            "campaign_count": 0,
            "active_campaign_count": 0,
        }

    all_campaigns, list_err = _query_campaigns(headers)
    if list_err:
        payload = {
            "generated_at": now,
            "source": "apple_ads_api",
            "status": "degraded",
            "status_reason": list_err,
            "window_days": window_days,
            "adam_id": adam_id,
            "campaign_count": 0,
            "active_campaign_count": 0,
            "campaigns": [],
            "metrics_30d": {
                "impressions": 0,
                "taps": 0,
                "spend_usd": 0.0,
                "installs": 0,
                "avg_cpt_usd": 0.0,
                "tap_install_cpi_usd": 0.0,
                "ttr": 0.0,
                "tap_install_rate": 0.0,
            },
            "finding": f"Apple Ads campaign API error: {list_err}",
            "snapshots": [],
        }
        output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
        return {
            "status": payload["status"],
            "output": str(output_path),
            "reason": payload["status_reason"],
            "campaign_count": 0,
            "active_campaign_count": 0,
        }

    matched_campaigns = [
        c
        for c in all_campaigns
        if c.get("promotedObjectId") is None or str(c.get("promotedObjectId")) == str(adam_id)
    ]
    campaigns_by_id = {
        int(c["id"]): c for c in matched_campaigns if c.get("id") is not None
    }

    if not campaigns_by_id:
        report_payload: Dict[str, Any] = {"result": {}}
    else:
        report_resp = _api_post(
            "/reports/apps/campaigns/query",
            headers,
            _report_payload(window_days, sorted(campaigns_by_id.keys())),
        )
        if report_resp.status_code >= 400:
            payload = {
                "generated_at": now,
                "source": "apple_ads_api",
                "status": "degraded",
                "status_reason": f"report failed: HTTP {report_resp.status_code}",
                "window_days": window_days,
                "adam_id": adam_id,
                "campaign_count": 0,
                "active_campaign_count": 0,
                "campaigns": [],
                "metrics_30d": {
                    "impressions": 0,
                    "taps": 0,
                    "spend_usd": 0.0,
                    "installs": 0,
                    "avg_cpt_usd": 0.0,
                    "tap_install_cpi_usd": 0.0,
                    "ttr": 0.0,
                    "tap_install_rate": 0.0,
                },
                "finding": f"Apple Ads reporting API error: HTTP {report_resp.status_code}",
                "snapshots": [],
            }
            output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            return {
                "status": payload["status"],
                "output": str(output_path),
                "reason": payload["status_reason"],
                "campaign_count": 0,
                "active_campaign_count": 0,
            }

        try:
            report_payload = _safe_json(report_resp, "Apple Ads report")
        except RuntimeError as exc:
            payload = {
                "generated_at": now,
                "source": "apple_ads_api",
                "status": "degraded",
                "status_reason": str(exc),
                "window_days": window_days,
                "adam_id": adam_id,
                "campaign_count": 0,
                "active_campaign_count": 0,
                "campaigns": [],
                "metrics_30d": {
                    "impressions": 0,
                    "taps": 0,
                    "spend_usd": 0.0,
                    "installs": 0,
                    "avg_cpt_usd": 0.0,
                    "tap_install_cpi_usd": 0.0,
                    "ttr": 0.0,
                    "tap_install_rate": 0.0,
                },
                "finding": f"Apple Ads reporting API error: {exc}",
                "snapshots": [],
            }
            output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
            return {
                "status": payload["status"],
                "output": str(output_path),
                "reason": payload["status_reason"],
                "campaign_count": 0,
                "active_campaign_count": 0,
            }
    # Platform API v1 returns result: { rows: [...] } or result: {} when empty.
    raw_report = _extract_result(report_payload)
    if isinstance(raw_report, dict):
        if "rows" in raw_report and isinstance(raw_report["rows"], list):
            rows = raw_report["rows"]
        elif isinstance(raw_report.get("reportingDataResponse"), dict):
            rows = raw_report["reportingDataResponse"].get("row", [])
        else:
            rows = []
    elif isinstance(raw_report, list):
        rows = raw_report
    else:
        rows = []

    campaign_rows: List[Dict[str, Any]] = []
    totals = {
        "impressions": 0,
        "taps": 0,
        "spend_usd": 0.0,
        "installs": 0,
        "tap_installs": 0,
    }
    seen_ids: set[int] = set()
    for row in rows:
        md = row.get("metadata") if isinstance(row.get("metadata"), dict) else row
        total = (
            row.get("totalMetrics")
            if isinstance(row.get("totalMetrics"), dict)
            else row.get("total", {})
        )

        campaign_id = int(md.get("id") or md.get("campaignId") or 0)
        if campaign_id not in campaigns_by_id:
            continue
        seen_ids.add(campaign_id)
        from_list = campaigns_by_id.get(campaign_id, {})
        status = str(md.get("status") or md.get("campaignStatus") or from_list.get("status") or "")
        serving = str(
            md.get("displayStatus")
            or md.get("systemStatus")
            or from_list.get("displayStatus")
            or from_list.get("systemStatus")
            or ""
        )
        daily_budget = _amount(from_list.get("dailyBudget"))

        impressions = int(total.get("impressions", 0) or 0)
        taps = int(total.get("taps", 0) or 0)
        spend = _amount(total.get("localSpend"))
        installs = int(total.get("totalInstalls", 0) or 0)
        tap_installs = int(total.get("tapInstalls", 0) or 0)

        totals["impressions"] += impressions
        totals["taps"] += taps
        totals["spend_usd"] += spend
        totals["installs"] += installs
        totals["tap_installs"] += tap_installs

        campaign_rows.append(
            {
                "id": campaign_id,
                "name": md.get("name") or md.get("campaignName") or from_list.get("name") or "",
                "status": status,
                "serving_status": serving,
                "daily_budget_usd": daily_budget,
                "impressions": impressions,
                "taps": taps,
                "spend_usd": round(spend, 2),
                "installs": installs,
                "tap_installs": tap_installs,
            }
        )

    # Platform API omits zero-metric campaigns from report rows; preserve known campaigns with 0 metrics.
    for cid, c in campaigns_by_id.items():
        if cid in seen_ids:
            continue
        campaign_rows.append(
            {
                "id": cid,
                "name": c.get("name") or "",
                "status": str(c.get("status") or ""),
                "serving_status": str(c.get("displayStatus") or c.get("systemStatus") or ""),
                "daily_budget_usd": _amount(c.get("dailyBudget")),
                "impressions": 0,
                "taps": 0,
                "spend_usd": 0.0,
                "installs": 0,
                "tap_installs": 0,
            }
        )

    active_count = sum(
        1 for c in campaign_rows if _status_active(c.get("status", ""), c.get("serving_status", ""))
    )
    avg_cpt = totals["spend_usd"] / totals["taps"] if totals["taps"] > 0 else 0.0
    tap_install_cpi = (
        totals["spend_usd"] / totals["tap_installs"] if totals["tap_installs"] > 0 else 0.0
    )
    ttr = (totals["taps"] / totals["impressions"]) if totals["impressions"] > 0 else 0.0
    tap_install_rate = (totals["tap_installs"] / totals["taps"]) if totals["taps"] > 0 else 0.0

    if len(campaign_rows) == 0:
        finding = f"API reports 0 campaign(s) for adamId {adam_id}."
    else:
        finding = (
            f"API reports {len(campaign_rows)} campaign(s), {active_count} active; "
            f"30d taps {totals['taps']}, spend ${totals['spend_usd']:.2f}, installs {totals['installs']}."
        )

    payload = {
        "generated_at": now,
        "source": "apple_ads_api",
        "status": "ok",
        "status_reason": "",
        "window_days": window_days,
        "adam_id": adam_id,
        "campaign_count": len(campaign_rows),
        "active_campaign_count": active_count,
        "campaigns": campaign_rows,
        "metrics_30d": {
            "impressions": totals["impressions"],
            "taps": totals["taps"],
            "spend_usd": round(totals["spend_usd"], 2),
            "installs": totals["installs"],
            "avg_cpt_usd": round(avg_cpt, 4),
            "tap_install_cpi_usd": round(tap_install_cpi, 4),
            "ttr": round(ttr, 6),
            "tap_install_rate": round(tap_install_rate, 6),
        },
        "finding": finding,
        "snapshots": [],
    }

    if output_path.exists():
        try:
            existing = json.loads(output_path.read_text(encoding="utf-8"))
            snapshots = existing.get("snapshots", [])
            if isinstance(snapshots, list):
                payload["snapshots"] = snapshots
        except (json.JSONDecodeError, OSError):
            payload["snapshots"] = []

    payload["snapshots"].append(
        {
            "timestamp": now,
            "campaign_count": payload["campaign_count"],
            "active_campaign_count": payload["active_campaign_count"],
            "impressions": payload["metrics_30d"]["impressions"],
            "taps": payload["metrics_30d"]["taps"],
            "spend_usd": payload["metrics_30d"]["spend_usd"],
            "installs": payload["metrics_30d"]["installs"],
        }
    )
    payload["snapshots"] = payload["snapshots"][-120:]

    output_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    return {
        "status": payload["status"],
        "output": str(output_path),
        "campaign_count": payload["campaign_count"],
        "active_campaign_count": payload["active_campaign_count"],
        "taps_30d": payload["metrics_30d"]["taps"],
        "spend_usd_30d": payload["metrics_30d"]["spend_usd"],
        "installs_30d": payload["metrics_30d"]["installs"],
        "finding": payload["finding"],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Build Apple Ads live metrics snapshot")
    parser.add_argument("--repo-root", default=".", help="Repository root")
    parser.add_argument("--window-days", type=int, default=30, help="Rolling reporting window")
    parser.add_argument(
        "--adam-id",
        type=int,
        default=DEFAULT_ADAM_ID,
        help="App Store app ID (adamId)",
    )
    args = parser.parse_args()
    result = run(Path(args.repo_root).resolve(), window_days=args.window_days, adam_id=args.adam_id)
    print(json.dumps(result, indent=2))
    return 0 if result.get("status") in {"ok", "skipped"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
