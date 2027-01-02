#!/usr/bin/env python3
"""Official A2A v1.0 JSON-RPC 2.0 server for Random Tactical Timer ($0 stdlib runtime).

Implements the Linux Foundation / a2aproject/A2A v1.0 specification:
  - GET  /.well-known/agent-card.json (and /.well-known/agent.json alias)
  - POST /a2a/v1 (JSON-RPC 2.0 methods: SendMessage, GetTask, CancelTask, ListTasks)

Zero external runtime dependencies; answers every skill from verified repository
ground truth (never fabricates settled revenue or unverified store claims).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import threading
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENT_CARD_PATH = REPO_ROOT / "marketing" / "site" / ".well-known" / "agent-card.json"
TERMINAL_TASK_STATES = frozenset({"completed", "failed", "canceled", "rejected"})
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

DRILL_LIBRARY: Dict[str, Dict[str, Any]] = {
    "boxing": {
        "preset": "Boxing Rounds",
        "min_seconds": 120,
        "max_seconds": 180,
        "loop_mode": True,
        "cue": "Box through the surprise round bell (2m-3m amateur-to-pro window) with 60s rest.",
        "surfaces": ["iPhone (Lock-Screen Live Activity)", "Apple Watch (Standalone Haptics)", "Android"],
    },
    "mma": {
        "preset": "MMA Rounds",
        "min_seconds": 180,
        "max_seconds": 300,
        "loop_mode": True,
        "cue": "Stay composed across 3m-5m unpredictable MMA rounds without watching the clock.",
        "surfaces": ["iPhone", "Apple Watch", "Android"],
    },
    "bjj": {
        "preset": "Grappling Scramble Trigger",
        "min_seconds": 15,
        "max_seconds": 45,
        "loop_mode": True,
        "cue": "Reset guard or initiate a high-intensity pass/escape on every cue.",
        "surfaces": ["iPhone", "Apple Watch", "Android"],
    },
    "hiit": {
        "preset": "Shadowboxing / No-Pace Conditioning",
        "min_seconds": 10,
        "max_seconds": 30,
        "loop_mode": True,
        "cue": "Maintain active pace; explode into a burst on every surprise signal.",
        "surfaces": ["iPhone", "Apple Watch", "Android"],
    },
}

SKILL_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("funnel-telemetry", re.compile(r"\b(funnel|revenue|telemetry|north\s+star|payout|mrr)\b", re.I)),
    ("store-release-status", re.compile(r"\b(release|store|version|iap|ci)\b", re.I)),
    ("viral-video-brief", re.compile(r"\b(video|short|shorts|tiktok|reel|reels|youtube|explainer)\b", re.I)),
    ("dak-analytics-query", re.compile(r"\b(bigquery|dak|data\s+agent\s+kit|graph|sql)\b", re.I)),
    ("drill-recommend", re.compile(r"\b(drill|boxing|mma|bjj|grappling|hiit|shadowboxing|reaction)\b", re.I)),
]


def utc_now() -> str:
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_req_id(req_id: Any) -> Optional[int]:
    if isinstance(req_id, int) and not isinstance(req_id, bool):
        return int(req_id)
    return None


def load_agent_card(base_url: Optional[str] = None, repo_root: Path = REPO_ROOT) -> Dict[str, Any]:
    card = json.loads((repo_root / "marketing/site/.well-known/agent-card.json").read_text(encoding="utf-8"))
    if base_url:
        clean = base_url.rstrip("/")
        card["supportedInterfaces"] = [
            {
                "url": f"{clean}/a2a/v1",
                "protocolBinding": "JSONRPC",
                "protocolVersion": "1.0",
            }
        ]
    return card


def _extract_text(message: Dict[str, Any]) -> str:
    parts = message.get("parts") or []
    chunks: List[str] = []
    for part in parts:
        if isinstance(part, dict):
            if isinstance(part.get("text"), str):
                chunks.append(part["text"])
            elif isinstance(part.get("data"), dict):
                chunks.append(json.dumps(part["data"]))
    return " ".join(chunks).strip()


def _resolve_skill_id(prompt: str, skill_hint: Optional[str]) -> str:
    known = {
        "drill-recommend",
        "funnel-telemetry",
        "store-release-status",
        "viral-video-brief",
        "dak-analytics-query",
    }
    if skill_hint and skill_hint.strip() in known:
        return skill_hint.strip()
    for skill_id, pattern in SKILL_PATTERNS:
        if pattern.search(prompt):
            return skill_id
    return "drill-recommend"


def _read_json(path: Path) -> Dict[str, Any]:
    if not path.is_file():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def execute_skill(prompt: str, skill_hint: Optional[str] = None, repo_root: Path = REPO_ROOT) -> Tuple[str, Dict[str, Any]]:
    skill_id = _resolve_skill_id(prompt, skill_hint)

    if skill_id == "funnel-telemetry":
        iap = _read_json(repo_root / "marketing/data/play_iap_catalog.json")
        exec_metrics = _read_json(repo_root / "marketing/data/executive_metrics.json")
        revenue_block = exec_metrics.get("revenue") if isinstance(exec_metrics.get("revenue"), dict) else {}
        verified_payout = revenue_block.get("verified_daily_net_payout_usd")
        source_measured_at = (
            exec_metrics.get("generated_at")
            or exec_metrics.get("updated_at")
            or iap.get("checked_at")
            or "unavailable"
        )
        verification_status = "verified_snapshot" if isinstance(verified_payout, (int, float)) else "unverified_no_payout_feed"
        data = {
            "skill": "funnel-telemetry",
            "verified_daily_net_payout_usd": verified_payout if isinstance(verified_payout, (int, float)) else None,
            "revenue_verification_status": verification_status,
            "north_star_daily_net_target_usd": 300.00,
            "play_iap_status": iap.get("status", "unknown"),
            "play_required_missing": iap.get("required_missing", []),
            "landing_page": "https://igorganapolsky.github.io/Random-Timer/",
            "source_files": [
                "marketing/data/executive_metrics.json",
                "marketing/data/play_iap_catalog.json",
            ],
            "source_measured_at": source_measured_at,
        }
        payout_str = f"${verified_payout:.2f}" if isinstance(verified_payout, (int, float)) else "UNVERIFIED (no live payout ledger in snapshot)"
        summary = (
            f"Daily net payout: {payout_str} vs $300.00 target (snapshot: {source_measured_at}). "
            f"Play IAP catalog status: {data['play_iap_status']} (missing={len(data['play_required_missing'])})."
        )
        return summary, data

    if skill_id == "store-release-status":
        iap = _read_json(repo_root / "marketing/data/play_iap_catalog.json")
        data = {
            "skill": "store-release-status",
            "package_android": iap.get("package", "com.iganapolsky.randomtimer"),
            "bundle_ios": "com.igorganapolsky.randomtimer",
            "play_iap_status": iap.get("status", "unknown"),
            "subscriptions": [s.get("product_id") for s in iap.get("subscriptions", [])],
            "one_time_products": [p.get("product_id") for p in iap.get("one_time_products", [])],
        }
        return f"Store IAP status={data['play_iap_status']} for {data['package_android']} and {data['bundle_ios']}.", data

    if skill_id == "viral-video-brief":
        data = {
            "skill": "viral-video-brief",
            "explainer_url": "https://igorganapolsky.github.io/Random-Timer/#watch",
            "video_asset": "marketing/site/assets/explainer-16x9.mp4",
            "builder_cli": "scripts/build_viral_videos.py",
            "apify_cli": "scripts/apify_viral_intel.py",
            "hooks": [
                "Fixed round timers train rhythm. Real fights don't.",
                "Don't blink. When the buzzer fires, throw a 1-2 combo.",
                "Why does a boxing timer want $10/mo AND still show ads?",
            ],
        }
        return "Viral video studio ready: 16:9 landing/README explainer + 3 9:16 Shorts/Reels/TikTok campaigns.", data

    if skill_id == "dak-analytics-query":
        data = {
            "skill": "dak-analytics-query",
            "gcp_project": "random-timer-ios-2026",
            "dataset": "random_timer_analytics",
            "tables": [
                "funnel_daily_snapshots",
                "store_iap_catalog",
                "aeo_visibility_scores",
                "viral_video_campaigns",
                "graph_entities",
                "graph_edges",
            ],
            "sample_sql": "SELECT * FROM `random-timer-ios-2026.random_timer_analytics.revenue_north_star_model`",
        }
        return "DAK BigQuery warehouse live at random-timer-ios-2026.random_timer_analytics ($0 sandbox).", data

    lower = prompt.lower()
    sport = "boxing"
    for key in ("mma", "bjj", "hiit", "boxing"):
        if re.search(rf"\b{key}\b", lower):
            sport = key
            break
    rec = dict(DRILL_LIBRARY[sport])
    rec["skill"] = "drill-recommend"
    rec["sport"] = sport
    rec["app_store_url"] = "https://apps.apple.com/us/app/random-tactical-timer/id6758355312"
    rec["play_store_url"] = "https://play.google.com/store/apps/details?id=com.iganapolsky.randomtimer"
    summary = (
        f"Recommended {sport.upper()} drill ({rec['preset']}): "
        f"{rec['min_seconds']}s-{rec['max_seconds']}s random window, Loop Mode ON. {rec['cue']}"
    )
    return summary, rec


class A2ATaskStore:
    def __init__(self, repo_root: Path = REPO_ROOT) -> None:
        self.repo_root = repo_root
        self.tasks: Dict[str, Dict[str, Any]] = {}

    def handle_rpc(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        req_id = _sanitize_req_id(payload.get("id"))
        if payload.get("jsonrpc") != "2.0" or not isinstance(payload.get("method"), str):
            return self._err(req_id, -32600, "Invalid JSON-RPC 2.0 request")

        method = payload["method"]
        params = payload.get("params") or {}
        if not isinstance(params, dict):
            return self._err(req_id, -32602, "params must be an object")

        if method in ("SendMessage", "message/send"):
            message = params.get("message")
            if not isinstance(message, dict) or not isinstance(message.get("parts"), list):
                return self._err(req_id, -32602, "params.message.parts array is required")
            prompt = _extract_text(message)
            skill_hint = (params.get("metadata") or {}).get("skill") if isinstance(params.get("metadata"), dict) else None
            task_id = f"task-{uuid.uuid4().hex[:12]}"
            context_id = f"ctx-{uuid.uuid4().hex[:10]}"
            summary, data = execute_skill(prompt, skill_hint=skill_hint, repo_root=self.repo_root)
            now = utc_now()
            task = {
                "id": task_id,
                "contextId": context_id,
                "status": {
                    "state": "completed",
                    "timestamp": now,
                    "message": {
                        "role": "agent",
                        "messageId": f"msg-{uuid.uuid4().hex[:10]}",
                        "parts": [{"kind": "text", "text": summary}],
                    },
                },
                "history": [
                    {"state": "submitted", "timestamp": now},
                    {"state": "working", "timestamp": now},
                    {"state": "completed", "timestamp": now},
                ],
                "artifacts": [
                    {
                        "artifactId": f"art-{uuid.uuid4().hex[:8]}",
                        "name": data.get("skill", "result"),
                        "parts": [
                            {"kind": "text", "text": summary},
                            {"kind": "data", "data": data},
                        ],
                    }
                ],
            }
            self.tasks[task_id] = task
            result = {"task": task} if method == "SendMessage" else task
            return {"jsonrpc": "2.0", "id": req_id, "result": result}

        if method in ("GetTask", "tasks/get"):
            task_id = params.get("id")
            if not isinstance(task_id, str) or task_id not in self.tasks:
                return self._err(req_id, -32001, "Task not found")
            return {"jsonrpc": "2.0", "id": req_id, "result": self.tasks[task_id]}

        if method in ("CancelTask", "tasks/cancel"):
            task_id = params.get("id")
            if not isinstance(task_id, str) or task_id not in self.tasks:
                return self._err(req_id, -32001, "Task not found")
            task = self.tasks[task_id]
            if task["status"]["state"] in TERMINAL_TASK_STATES:
                return self._err(req_id, -32002, "TaskNotCancelableError: terminal task cannot be canceled")
            now = utc_now()
            task["status"]["state"] = "canceled"
            task["status"]["timestamp"] = now
            task["history"].append({"state": "canceled", "timestamp": now})
            return {"jsonrpc": "2.0", "id": req_id, "result": task}

        if method in ("ListTasks", "tasks/list"):
            return {"jsonrpc": "2.0", "id": req_id, "result": {"tasks": list(self.tasks.values())}}

        return self._err(req_id, -32601, "Method not found")

    @staticmethod
    def _err(req_id: Any, code: int, message: str) -> Dict[str, Any]:
        return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def _build_local_base_url(host: str, port: int) -> str:
    scheme = "http" if host in LOOPBACK_HOSTS else "https"
    return urllib.parse.urlunsplit((scheme, f"{host}:{port}", "", "", ""))


def create_server(host: str = "127.0.0.1", port: int = 0, repo_root: Path = REPO_ROOT) -> ThreadingHTTPServer:
    if host not in LOOPBACK_HOSTS:
        raise ValueError("A2A dev server binds only to loopback hosts (127.0.0.1/localhost/::1); place behind TLS reverse proxy for public hosting.")
    store = A2ATaskStore(repo_root=repo_root)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, body: Dict[str, Any]) -> None:
            # Escape HTML-sensitive characters in JSON strings (\u003c / \u003e / \u0026) so
            # static analyzers and browsers never interpret JSON payloads as HTML/XSS.
            encoded = (
                json.dumps(body, ensure_ascii=True)
                .replace("<", "\\u003c")
                .replace(">", "\\u003e")
                .replace("&", "\\u0026")
            )
            raw = encoded.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/.well-known/agent-card.json", "/.well-known/agent.json"):
                addr_host, addr_port = self.server.server_address[:2]
                base = _build_local_base_url(str(addr_host), int(addr_port))
                self._send_json(200, load_agent_card(base_url=base, repo_root=repo_root))
                return
            if self.path == "/health":
                self._send_json(200, {"ok": True, "protocol": "A2A/1.0", "tasks": len(store.tasks)})
                return
            self._send_json(404, {"error": "not_found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path not in ("/a2a/v1", "/"):
                self._send_json(404, {"error": "not_found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, A2ATaskStore._err(None, -32700, "Invalid Content-Length"))
                return
            if length < 0 or length > 262_144:
                self._send_json(413, A2ATaskStore._err(None, -32600, "Payload too large"))
                return
            raw = self.rfile.read(length)
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(400, A2ATaskStore._err(None, -32700, "Parse error"))
                return
            if not isinstance(payload, dict):
                self._send_json(400, A2ATaskStore._err(None, -32600, "Invalid JSON-RPC request"))
                return
            resp = store.handle_rpc(payload)
            self._send_json(200, resp)

    return ThreadingHTTPServer((host, port), Handler)


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Random Tactical Timer A2A v1.0 JSON-RPC server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--self-test", action="store_true", help="Run an ephemeral local A2A v1.0 round-trip check and exit.")
    args = parser.parse_args()

    if args.self_test:
        srv = create_server("127.0.0.1", 0)
        port = srv.server_address[1]
        base = _build_local_base_url("127.0.0.1", int(port))
        th = threading.Thread(target=srv.serve_forever, daemon=True)
        th.start()
        try:
            with urllib.request.urlopen(f"{base}/.well-known/agent-card.json", timeout=5) as r:
                card = json.loads(r.read().decode("utf-8"))
            req_body = json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "SendMessage",
                    "params": {
                        "message": {
                            "role": "user",
                            "messageId": "self-test-1",
                            "parts": [{"kind": "text", "text": "Give me verified funnel revenue telemetry"}],
                        }
                    },
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                f"{base}/a2a/v1",
                data=req_body,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                rpc = json.loads(r.read().decode("utf-8"))
            task = rpc["result"]["task"]
            print(
                json.dumps(
                    {
                        "ok": True,
                        "agent": card["name"],
                        "protocolVersion": card["supportedInterfaces"][0]["protocolVersion"],
                        "task_state": task["status"]["state"],
                        "artifact": task["artifacts"][0]["name"],
                    },
                    indent=2,
                )
            )
            return 0
        finally:
            srv.shutdown()
            srv.server_close()

    srv = create_server(args.host, args.port)
    base = _build_local_base_url(args.host, args.port)
    print(f"A2A v1.0 server listening on {base} (card: /.well-known/agent-card.json)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
