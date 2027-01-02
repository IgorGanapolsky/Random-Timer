#!/usr/bin/env python3
"""A2A v1.0 discovery and JSON-RPC 2.0 task client for Random Tactical Timer."""

from __future__ import annotations

import argparse
import json
import urllib.parse
import urllib.request
import uuid
from typing import Any, Dict, Optional, Sequence, Tuple

TRUSTED_ORIGINS: Dict[Tuple[str, str], Tuple[str, str]] = {
    ("https", "igorganapolsky.github.io"): ("https", "igorganapolsky.github.io"),
    ("https", "randomtacticaltimer.io"): ("https", "randomtacticaltimer.io"),
    ("https", "www.randomtacticaltimer.io"): ("https", "www.randomtacticaltimer.io"),
    ("http", "127.0.0.1"): ("http", "127.0.0.1"),
    ("http", "localhost"): ("http", "localhost"),
}


def _resolve_trusted_origin(raw_url: str) -> Tuple[str, str, Optional[int]]:
    """Map an input URL strictly to a canonical trusted (scheme, host, port) tuple to prevent SSRF."""
    parsed = urllib.parse.urlsplit(raw_url.strip())
    key = (parsed.scheme.lower(), (parsed.hostname or "").lower())
    if key not in TRUSTED_ORIGINS:
        raise ValueError(f"Blocked untrusted A2A endpoint URL host/scheme: {key[0]}://{key[1]}")
    scheme, host = TRUSTED_ORIGINS[key]
    port = int(parsed.port) if parsed.port is not None else None
    if port is not None and not (1 <= port <= 65535):
        raise ValueError(f"Invalid port: {port}")
    return scheme, host, port


def validate_endpoint_url(raw_url: str, fixed_path: str = "/a2a/v1") -> str:
    """Reconstruct a safe canonical URL from trusted origin literals + fixed path."""
    scheme, host, port = _resolve_trusted_origin(raw_url)
    netloc = f"{host}:{port}" if port is not None else host
    return urllib.parse.urlunsplit((scheme, netloc, fixed_path, "", ""))


def fetch_agent_card(base_url: str, timeout: int = 10) -> Dict[str, Any]:
    url = validate_endpoint_url(base_url, fixed_path="/.well-known/agent-card.json")
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def send_message(rpc_url: str, text: str, skill: Optional[str] = None, timeout: int = 15) -> Dict[str, Any]:
    safe_rpc = validate_endpoint_url(rpc_url, fixed_path="/a2a/v1")
    params: Dict[str, Any] = {
        "message": {
            "role": "user",
            "messageId": f"msg-{uuid.uuid4().hex[:10]}",
            "parts": [{"kind": "text", "text": text}],
        }
    }
    if skill:
        params["metadata"] = {"skill": skill}
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": params}).encode("utf-8")
    req = urllib.request.Request(safe_rpc, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_task(rpc_url: str, task_id: str, timeout: int = 15) -> Dict[str, Any]:
    safe_rpc = validate_endpoint_url(rpc_url, fixed_path="/a2a/v1")
    body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": task_id}}).encode("utf-8")
    req = urllib.request.Request(safe_rpc, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def cancel_task(rpc_url: str, task_id: str, timeout: int = 15) -> Dict[str, Any]:
    safe_rpc = validate_endpoint_url(rpc_url, fixed_path="/a2a/v1")
    body = json.dumps({"jsonrpc": "2.0", "id": 3, "method": "CancelTask", "params": {"id": task_id}}).encode("utf-8")
    req = urllib.request.Request(safe_rpc, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Discover and invoke A2A v1.0 agents.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8765")
    parser.add_argument("--skill", default=None)
    parser.add_argument("--prompt", default="Recommend a boxing reaction drill")
    parser.add_argument("--card-only", action="store_true")
    args = parser.parse_args(argv)

    card = fetch_agent_card(args.base_url)
    if args.card_only:
        print(json.dumps(card, indent=2))
        return 0

    interfaces = card.get("supportedInterfaces") or []
    if not interfaces:
        raise RuntimeError("Agent card exposes no active RPC supportedInterfaces; run scripts/a2a_agent_server.py locally.")
    rpc_url = interfaces[0]["url"]
    resp = send_message(rpc_url, args.prompt, skill=args.skill)
    print(json.dumps(resp, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
