"""E2E conformance tests for A2A v1.0, DAK BigQuery SQL, Coralogix cx498, Gemma/AI Studio router, and EGM spec."""

from __future__ import annotations

import json
from pathlib import Path
import threading
import urllib.request

import pytest

from scripts import (
    a2a_agent_server,
    a2a_client,
    coralogix_telemetry,
    dak_bigquery_sync,
    gemma_aistudio_router,
)

ROOT = Path(__file__).resolve().parents[2]


def test_static_agent_card_conforms_to_a2a_v1() -> None:
    card_path = ROOT / "marketing/site/.well-known/agent-card.json"
    assert card_path.is_file()
    card = json.loads(card_path.read_text(encoding="utf-8"))
    assert card["name"] == "Random Tactical Timer Agent"
    iface = card["supportedInterfaces"][0]
    assert iface["protocolBinding"] == "JSONRPC"
    assert iface["protocolVersion"] == "1.0"
    skill_ids = {s["id"] for s in card["skills"]}
    assert {"drill-recommend", "funnel-telemetry", "store-release-status", "viral-video-brief", "dak-analytics-query"} <= skill_ids


def test_a2a_v1_live_http_roundtrip_and_errors() -> None:
    srv = a2a_agent_server.create_server("127.0.0.1", 0, repo_root=ROOT)
    port = srv.server_address[1]
    base = f"http://127.0.0.1:{port}"
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    try:
        card = a2a_client.fetch_agent_card(base)
        rpc_url = card["supportedInterfaces"][0]["url"]
        assert rpc_url == f"{base}/a2a/v1"

        sent = a2a_client.send_message(rpc_url, "Give me a boxing reaction drill", skill="drill-recommend")
        task = sent["result"]
        assert task["status"]["state"] == "completed"
        task_id = task["id"]
        assert task["artifacts"][0]["name"] == "drill-recommend"

        fetched = a2a_client.get_task(rpc_url, task_id)
        assert fetched["result"]["id"] == task_id

        # Negative path: unknown method returns JSON-RPC -32601
        bad_req = urllib.request.Request(
            rpc_url,
            data=json.dumps({"jsonrpc": "2.0", "id": 99, "method": "does/not/exist", "params": {}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(bad_req, timeout=5) as resp:
            err = json.loads(resp.read().decode("utf-8"))
        assert err["error"]["code"] == -32601
    finally:
        srv.shutdown()
        srv.server_close()


def test_dak_bigquery_statements_are_single_statement_and_valid() -> None:
    stmts = dak_bigquery_sync.build_warehouse_statements(repo_root=ROOT)
    assert len(stmts) == 4
    for st in stmts:
        body = st["sql"].strip().rstrip(";")
        assert ";" not in body, f"Multi-statement SQL forbidden in DAK MCP: {st['name']}"
    assert dak_bigquery_sync.main(["--repo-root", str(ROOT)]) == 0


def test_coralogix_telemetry_strips_secrets_and_dry_runs(capsys) -> None:
    entry = coralogix_telemetry.build_log_entry(
        subsystem="ci-ops",
        event_name="release_check",
        payload={
            "sha": "5d48b42f",
            "api_key": "SHOULD_BE_DROPPED",
            "nested": {"authToken": "DROP_NESTED", "API_KEY": "DROP_UPPER", "ok": True},
            "items": [{"password": "DROP_LIST", "stage": "paywall"}],
        },
        severity="info",
    )
    decoded = json.loads(entry["text"])
    assert decoded["data"] == {"sha": "5d48b42f", "nested": {"ok": True}, "items": [{"stage": "paywall"}]}
    for leaked in ("SHOULD_BE_DROPPED", "DROP_NESTED", "DROP_UPPER", "DROP_LIST"):
        assert leaked not in entry["text"]
    assert coralogix_telemetry.main(["--subsystem", "growth-funnel", "--event", "smoke", "--dry-run"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["dry_run"] is True
    assert "ingress.us2.coralogix.com" in out["endpoint"]


def test_landing_page_video_object_json_ld_parses_cleanly() -> None:
    import re

    html = (ROOT / "marketing/site/index.html").read_text(encoding="utf-8")
    blocks = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, flags=re.S)
    parsed = [json.loads(b) for b in blocks]
    video_objs = [obj for obj in parsed if obj.get("@type") == "VideoObject"]
    assert len(video_objs) == 1
    assert video_objs[0]["contentUrl"].endswith("assets/explainer-16x9.mp4")


def test_gemma_aistudio_router_routes_zero_cost_models(capsys) -> None:
    assert gemma_aistudio_router.resolve_route("local_triage")["model"] == "gemma4:e4b"
    assert gemma_aistudio_router.resolve_route("decision_gate")["model"] == "gemini-decision-2"
    assert gemma_aistudio_router.resolve_route("grounded_aso")["model"] == "gemini-4-hydrogen"
    assert gemma_aistudio_router.main(["--task", "local_triage", "--prompt", "test", "--dry-run"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["cost_usd"] == "0.00"


def test_egm_design_spec_present() -> None:
    spec = ROOT / "docs/designs/egm_v1_3_66_growth_platform_spec.md"
    assert spec.is_file()
    text = spec.read_text(encoding="utf-8")
    assert "Elephant-Goldfish Model" in text
    assert "Goldfish Checklist" in text
