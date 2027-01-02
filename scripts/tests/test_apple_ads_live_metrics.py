from __future__ import annotations

import json
from pathlib import Path

import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import apple_ads_live_metrics as aam


class _Resp:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self) -> dict:
        return self._payload


def test_run_skips_without_oauth(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    (repo_root / "marketing" / "data").mkdir(parents=True)
    monkeypatch.setattr(aam, "load_env", lambda _: None)
    monkeypatch.setattr(aam, "_oauth_access_token", lambda: ("", "missing creds"))

    result = aam.run(repo_root, window_days=30, adam_id=6758355312)

    assert result["status"] == "skipped"
    output = repo_root / "marketing" / "data" / "apple_ads_live_metrics.json"
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "skipped"
    assert "missing creds" in payload["status_reason"]


def test_run_writes_metrics_snapshot(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    (repo_root / "marketing" / "data").mkdir(parents=True)
    monkeypatch.setattr(aam, "load_env", lambda _: None)
    monkeypatch.setattr(aam, "_oauth_access_token", lambda: ("token", ""))
    monkeypatch.setattr(
        aam,
        "_ads_headers",
        lambda _: ({"Authorization": "Bearer token", "X-AP-Context": "adAccountId=1"}, ""),
    )

    campaigns_payload = {
        "result": [
            {
                "id": 101,
                "name": "Random Tactical Timer - Search v1",
                "promotedObjectId": "6758355312",
                "status": "ENABLED",
                "displayStatus": "RUNNING",
                "dailyBudget": {"value": {"amount": "10", "currency": "USD"}},
            }
        ]
    }
    report_payload = {
        "result": {
            "rows": [
                {
                    "metadata": {
                        "id": "101",
                        "name": "Random Tactical Timer - Search v1",
                        "status": "ENABLED",
                        "displayStatus": "RUNNING",
                    },
                    "totalMetrics": {
                        "impressions": 100,
                        "taps": 10,
                        "localSpend": {"amount": "12.34", "currency": "USD"},
                        "totalInstalls": 4,
                        "tapInstalls": 3,
                    },
                }
            ]
        }
    }

    seen_calls: list[tuple[str, dict]] = []

    def fake_post(path: str, _h: dict, q: dict) -> _Resp:
        seen_calls.append((path, q))
        if path == "/campaigns/query":
            return _Resp(200, campaigns_payload)
        if path == "/reports/apps/campaigns/query":
            return _Resp(200, report_payload)
        raise AssertionError(f"Unexpected path {path}")

    monkeypatch.setattr(aam, "_api_post", fake_post)

    result = aam.run(repo_root, window_days=30, adam_id=6758355312)
    assert result["status"] == "ok"
    assert result["campaign_count"] == 1
    assert result["active_campaign_count"] == 1
    assert result["taps_30d"] == 10
    assert [p for p, _ in seen_calls] == ["/campaigns/query", "/reports/apps/campaigns/query"]
    assert seen_calls[1][1]["filters"] == [{"field": "id", "operator": "IN", "value": ["101"]}]

    output = repo_root / "marketing" / "data" / "apple_ads_live_metrics.json"
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["metrics_30d"]["impressions"] == 100
    assert payload["metrics_30d"]["spend_usd"] == pytest.approx(12.34)
    assert payload["metrics_30d"]["installs"] == 4
    assert payload["metrics_30d"]["tap_install_cpi_usd"] > 0


def test_run_handles_empty_platform_api_report_object(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    (repo_root / "marketing" / "data").mkdir(parents=True)
    monkeypatch.setattr(aam, "load_env", lambda _: None)
    monkeypatch.setattr(aam, "_oauth_access_token", lambda: ("token", ""))
    monkeypatch.setattr(
        aam,
        "_ads_headers",
        lambda _: ({"Authorization": "Bearer token", "X-AP-Context": "adAccountId=1"}, ""),
    )

    def fake_post(path: str, _h: dict, _q: dict) -> _Resp:
        if path == "/campaigns/query":
            return _Resp(
                200,
                {
                    "result": [
                        {
                            "id": 2143440089,
                            "name": "Random Tactical Timer - Search v1",
                            "promotedObjectId": "6758355312",
                            "status": "PAUSED",
                            "displayStatus": "NOT_RUNNING",
                            "dailyBudget": {"value": {"amount": "10", "currency": "USD"}},
                        }
                    ]
                },
            )
        return _Resp(200, {"result": {}})

    monkeypatch.setattr(aam, "_api_post", fake_post)

    result = aam.run(repo_root, window_days=30, adam_id=6758355312)
    assert result["status"] == "ok"
    assert result["campaign_count"] == 1
    assert result["active_campaign_count"] == 0
    assert result["taps_30d"] == 0


def test_run_short_circuits_when_no_campaigns_match_adam_id(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    (repo_root / "marketing" / "data").mkdir(parents=True)
    monkeypatch.setattr(aam, "load_env", lambda _: None)
    monkeypatch.setattr(aam, "_oauth_access_token", lambda: ("token", ""))
    monkeypatch.setattr(
        aam,
        "_ads_headers",
        lambda _: ({"Authorization": "Bearer token", "X-AP-Context": "adAccountId=1"}, ""),
    )

    seen_paths: list[str] = []

    def fake_post(path: str, _h: dict, _q: dict) -> _Resp:
        seen_paths.append(path)
        if path == "/campaigns/query":
            return _Resp(
                200,
                {"result": [{"id": 777, "name": "Other App", "promotedObjectId": "999999999", "status": "ENABLED"}]},
            )
        raise AssertionError("Should not query unfiltered reports when 0 campaigns match adam_id")

    monkeypatch.setattr(aam, "_api_post", fake_post)
    result = aam.run(repo_root, window_days=30, adam_id=6758355312)
    assert result["status"] == "ok"
    assert result["campaign_count"] == 0
    assert seen_paths == ["/campaigns/query"]


def test_status_active_counts_limited_display_status() -> None:
    assert aam._status_active("ENABLED", "LIMITED") is True
    assert aam._status_active("PAUSED", "LIMITED") is False


def test_ads_headers_requires_account_id(monkeypatch) -> None:
    monkeypatch.delenv("APPLE_ADS_AD_ACCOUNT_ID", raising=False)
    monkeypatch.delenv("APPLE_ADS_ORG_ID", raising=False)
    headers, err = aam._ads_headers("token")
    assert headers == {}
    assert "APPLE_ADS_AD_ACCOUNT_ID" in err
    assert "APPLE_ADS_ORG_ID" in err


def test_ads_headers_uses_ad_account_id_context(monkeypatch) -> None:
    monkeypatch.setenv("APPLE_ADS_AD_ACCOUNT_ID", "20617940")
    headers, err = aam._ads_headers("token")
    assert err == ""
    assert headers["X-AP-Context"] == "adAccountId=20617940"


def test_read_private_key_from_relative_path(tmp_path: Path, monkeypatch) -> None:
    key_path = tmp_path / "keys" / "ads.p8"
    key_path.parent.mkdir(parents=True)
    key_path.write_text("line1\nline2\n", encoding="utf-8")
    monkeypatch.setenv("APPLE_ADS_PRIVATE_KEY_PATH", str(Path("keys") / "ads.p8"))
    monkeypatch.delenv("APPLE_ADS_PRIVATE_KEY", raising=False)

    key = aam._read_private_key(tmp_path)
    assert key == "line1\nline2\n"


def test_run_degraded_when_campaign_list_fails(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    (repo_root / "marketing" / "data").mkdir(parents=True)
    monkeypatch.setattr(aam, "load_env", lambda _: None)
    monkeypatch.setattr(aam, "_oauth_access_token", lambda: ("token", ""))
    monkeypatch.setattr(
        aam,
        "_ads_headers",
        lambda _: ({"Authorization": "Bearer token", "X-AP-Context": "adAccountId=1"}, ""),
    )
    monkeypatch.setattr(aam, "_api_post", lambda _p, _h, _q: _Resp(503, {}))

    result = aam.run(repo_root, window_days=30, adam_id=6758355312)

    assert result["status"] == "degraded"
    assert "campaign list failed" in result["reason"]
    output = repo_root / "marketing" / "data" / "apple_ads_live_metrics.json"
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "degraded"
    assert payload["campaign_count"] == 0


def test_run_trims_snapshots_to_120_entries(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path
    output = repo_root / "marketing" / "data" / "apple_ads_live_metrics.json"
    output.parent.mkdir(parents=True)
    output.write_text(
        json.dumps({"snapshots": [{"timestamp": f"t{i}"} for i in range(130)]}),
        encoding="utf-8",
    )

    monkeypatch.setattr(aam, "load_env", lambda _: None)
    monkeypatch.setattr(aam, "_oauth_access_token", lambda: ("token", ""))
    monkeypatch.setattr(
        aam,
        "_ads_headers",
        lambda _: ({"Authorization": "Bearer token", "X-AP-Context": "adAccountId=1"}, ""),
    )
    monkeypatch.setattr(
        aam,
        "_api_post",
        lambda path, _h, _q: _Resp(
            200,
            {"result": [{"id": 1, "status": "ENABLED", "displayStatus": "RUNNING"}]}
            if path == "/campaigns/query"
            else {"result": {}},
        ),
    )

    aam.run(repo_root, window_days=30, adam_id=6758355312)
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert len(payload["snapshots"]) == 120
