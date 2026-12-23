from __future__ import annotations

import importlib
import sys
import types
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


class _Resp:
    def __init__(self, status_code: int = 200, payload=None, text: str = ""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


def _import_module(monkeypatch):
    fake_jwt = types.SimpleNamespace(encode=lambda *_a, **_k: "tok")
    fake_requests = types.SimpleNamespace(post=lambda *_a, **_k: _Resp())
    monkeypatch.setitem(sys.modules, "jwt", fake_jwt)
    monkeypatch.setitem(sys.modules, "requests", fake_requests)
    sys.modules.pop("apple_ads_launch", None)
    return importlib.import_module("apple_ads_launch")


def test_safe_json_rejects_non_dict(monkeypatch):
    mod = _import_module(monkeypatch)
    with pytest.raises(RuntimeError):
        mod._safe_json(_Resp(200, payload=[1, 2, 3]), "ctx")


def test_get_access_token_requires_access_token(monkeypatch):
    mod = _import_module(monkeypatch)
    monkeypatch.setenv("APPLE_ADS_CLIENT_ID", "cid")

    def fake_post(*_a, **_k):
        return _Resp(200, payload={"token_type": "Bearer"})

    monkeypatch.setattr(mod.requests, "post", fake_post)
    with pytest.raises(RuntimeError):
        mod.get_access_token("secret")


def test_base_url_and_context_header_use_platform_api_v1(monkeypatch):
    mod = _import_module(monkeypatch)
    assert mod.BASE_URL == "https://api.ads.apple.com/v1"
    hdrs = mod.api_headers("tok", 20617940)
    assert hdrs["X-AP-Context"] == "adAccountId=20617940"


def test_create_campaign_uses_platform_api_v1_fields(monkeypatch):
    mod = _import_module(monkeypatch)
    captured = {}

    def fake_post(path, _headers, payload):
        captured["path"] = path
        captured["payload"] = payload
        return {"result": {"id": 999}}

    monkeypatch.setattr(mod, "api_post", fake_post)
    cid = mod.create_campaign({"Authorization": "x"}, 10.0, ad_account_id=20617940)
    assert cid == 999
    assert captured["path"] == "/campaigns"
    assert captured["payload"]["adAccountId"] == 20617940
    assert captured["payload"]["billingEvent"] == "TAPS"
    assert captured["payload"]["promotedObjectType"] == "APPSTORE_APP"
    assert captured["payload"]["promotedObjectId"] == str(mod.ADAM_ID)
    assert captured["payload"]["dailyBudget"] == {"value": {"amount": "10.0", "currency": "USD"}}
    assert captured["payload"]["targeting"]["countryOrRegion"] == {"include": ["US"]}


def test_create_ad_group_posts_to_v1_adgroups_endpoint(monkeypatch):
    mod = _import_module(monkeypatch)
    captured = {}

    def fake_post(path, _headers, payload):
        captured["path"] = path
        captured["payload"] = payload
        return {"result": {"id": 456}}

    monkeypatch.setattr(mod, "api_post", fake_post)
    ag_id = mod.create_ad_group({"Authorization": "x"}, 999, "Exact Core", 1.5)
    assert ag_id == 456
    assert captured["path"] == "/adgroups"
    assert captured["payload"]["campaignId"] == 999
    assert captured["payload"]["pricingModel"] == "CPT"
    assert captured["payload"]["bidStrategy"] == {"bid": {"amount": "1.5", "currency": "USD"}}


def test_add_keywords_uses_bulk_create_integer_correlation_ids_and_enabled_status(monkeypatch):
    mod = _import_module(monkeypatch)
    captured = {}

    def fake_post(path, _headers, payload):
        captured["path"] = path
        captured["payload"] = payload
        return {"result": {"items": [{"correlationId": 1, "data": {"id": 1}}, {"correlationId": 2, "error": {"code": "DUPLICATE"}}]}}

    monkeypatch.setattr(mod, "api_post", fake_post)
    created = mod.add_keywords(
        {"Authorization": "x"},
        123,
        456,
        [{"text": "tactical timer"}, {"text": "random timer"}],
        "exact",
        1.5,
    )
    assert created == 1
    assert captured["path"] == "/keywords/bulk-create"
    assert captured["payload"]["allowPartialSuccess"] is True
    assert captured["payload"]["items"][0]["correlationId"] == 1
    assert isinstance(captured["payload"]["items"][0]["correlationId"], int)
    assert captured["payload"]["items"][0]["data"]["status"] == "ENABLED"
    assert captured["payload"]["items"][0]["data"]["bid"] == {"amount": "1.5", "currency": "USD"}


def test_add_negative_keywords_counts_created(monkeypatch):
    mod = _import_module(monkeypatch)
    captured = {}

    def fake_post(path, _headers, payload):
        captured["path"] = path
        captured["payload"] = payload
        return {"result": {"items": [{"correlationId": 1, "data": {"id": 1}}, {"correlationId": 2, "data": {"id": 2}}]}}

    monkeypatch.setattr(mod, "api_post", fake_post)
    created = mod.add_negative_keywords({"Authorization": "x"}, 123, ["free", "music"])
    assert created == 2
    assert captured["path"] == "/negative-keywords/bulk-create"
    assert captured["payload"]["allowPartialSuccess"] is True
    assert captured["payload"]["items"][0]["correlationId"] == 1
    assert isinstance(captured["payload"]["items"][0]["correlationId"], int)


def test_read_no_scale_lock_detects_lock(tmp_path, monkeypatch):
    mod = _import_module(monkeypatch)
    report = tmp_path / "marketing" / "data" / "north_star.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        '{"paid":{"no_scale_lock":{"active":true,"reasons":["zero paid users"],"enforceable_status":"enforceable"}}}',
        encoding="utf-8",
    )
    locked, reason = mod.read_no_scale_lock(tmp_path)
    assert locked is True
    assert "zero paid users" in reason


def test_read_no_scale_lock_legacy_fallback(tmp_path, monkeypatch):
    mod = _import_module(monkeypatch)
    report = tmp_path / "marketing" / "data" / "north_star.json"
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(
        '{"paid":{"guardrail_violated":true,"guardrail_reason":"legacy violation"}}',
        encoding="utf-8",
    )
    locked, reason = mod.read_no_scale_lock(tmp_path)
    assert locked is True
    assert reason == "legacy violation"
