"""E2E conformance tests for A2A v1.0, DAK BigQuery SQL, Coralogix cx498, Gemma/AI Studio router, and EGM spec."""

from __future__ import annotations

import json
import threading
import urllib.request
from pathlib import Path

import pytest

from scripts import (
    a2a_agent_server,
    a2a_client,
    apify_viral_intel,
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
    assert "github.io" not in iface["url"], "Static GitHub Pages cannot serve JSON-RPC POSTs"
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

        # Canonical A2A v1.0 SendMessage + explicit skill hint dispatch (no substring collision on "exercises" -> "ci")
        sent = a2a_client.send_message(rpc_url, "Recommend HIIT exercises", skill="drill-recommend")
        task = sent["result"]["task"]
        assert task["status"]["state"] == "completed"
        task_id = task["id"]
        assert task["artifacts"][0]["name"] == "drill-recommend"

        # Explicit skill hint for dak-analytics-query even when prompt mentions revenue
        dak_sent = a2a_client.send_message(rpc_url, "Query the BigQuery revenue model", skill="dak-analytics-query")
        assert dak_sent["result"]["task"]["artifacts"][0]["name"] == "dak-analytics-query"

        # Funnel telemetry must preserve snapshot provenance instead of fabricating live $0.00
        funnel_sent = a2a_client.send_message(rpc_url, "Give me funnel revenue telemetry", skill="funnel-telemetry")
        funnel_data = funnel_sent["result"]["task"]["artifacts"][0]["parts"][1]["data"]
        assert "source_measured_at" in funnel_data
        assert "revenue_verification_status" in funnel_data

        # Canonical GetTask
        fetched = a2a_client.get_task(rpc_url, task_id)
        assert fetched["result"]["id"] == task_id

        # Canonical CancelTask on terminal completed task must return TaskNotCancelableError (-32002) without mutating state
        cancel_resp = a2a_client.cancel_task(rpc_url, task_id)
        assert cancel_resp["error"]["code"] == -32002
        after_cancel = a2a_client.get_task(rpc_url, task_id)
        assert after_cancel["result"]["status"]["state"] == "completed"

        # Negative path: unknown method returns JSON-RPC -32601 without reflecting input
        bad_req = urllib.request.Request(
            rpc_url,
            data=json.dumps({"jsonrpc": "2.0", "id": 99, "method": "<script>alert(1)</script>", "params": {}}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(bad_req, timeout=5) as resp:
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            raw = resp.read().decode("utf-8")
            err = json.loads(raw)
        assert err["error"]["code"] == -32601
        assert "<script>" not in raw
    finally:
        srv.shutdown()
        srv.server_close()


def test_security_guardrails_block_ssrf_traversal_and_arg_injection() -> None:
    with pytest.raises(ValueError, match="Blocked untrusted"):
        a2a_client.validate_endpoint_url("http://169.254.169.254/latest/meta-data")
    with pytest.raises(ValueError, match="Blocked untrusted"):
        a2a_client.validate_endpoint_url("file:///etc/passwd")
    assert a2a_client.validate_endpoint_url("https://igorganapolsky.github.io/Random-Timer")

    with pytest.raises(ValueError, match="must stay inside"):
        apify_viral_intel.resolve_safe_output_path(Path("/tmp/escape.json"))

    with pytest.raises(ValueError, match="Unsupported Gemini model"):
        gemma_aistudio_router.run_gemini_cli("gemini-api-generate", "--malicious-flag", "hello")
    assert gemma_aistudio_router._sanitize_prompt_arg("--flag-like") == " --flag-like"


def test_dak_bigquery_statements_preserve_measurement_date_and_single_statement() -> None:
    stmts = dak_bigquery_sync.build_warehouse_statements(repo_root=ROOT)
    assert len(stmts) == 4
    aeo_stmt = next(s["sql"] for s in stmts if s["name"] == "sync_aeo_visibility")
    assert "DATE '2026-09-06' AS audit_date" in aeo_stmt
    assert "CURRENT_DATE() AS audit_date" not in aeo_stmt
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
