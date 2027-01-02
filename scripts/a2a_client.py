#!/usr/bin/env python3
"""A2A v1.0 discovery and JSON-RPC 2.0 task client for Random Tactical Timer."""

from __future__ import annotations

import argparse
import http.client
import json
import urllib.parse
import uuid
from typing import Any, Dict, Optional, Sequence, Tuple


def _resolve_trusted_origin(raw_url: str) -> Tuple[str, str, int]:
    """Map an input URL strictly to a hardcoded trusted (scheme, host, port) tuple to prevent SSRF."""
    parsed = urllib.parse.urlsplit(raw_url.strip())
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    raw_port = parsed.port

    if scheme == "https" and host == "igorganapolsky.github.io":
        return ("https", "igorganapolsky.github.io", 443)
    if scheme == "https" and host == "randomtacticaltimer.io":
        return ("https", "randomtacticaltimer.io", 443)
    if scheme == "https" and host == "www.randomtacticaltimer.io":
        return ("https", "www.randomtacticaltimer.io", 443)
    if scheme == "http" and host == "127.0.0.1":
        port = int(raw_port) if raw_port is not None else 8765
        if not (1 <= port <= 65535):
            raise ValueError(f"Invalid port: {port}")
        return ("http", "127.0.0.1", port)
    if scheme == "http" and host == "localhost":
        port = int(raw_port) if raw_port is not None else 8765
        if not (1 <= port <= 65535):
            raise ValueError(f"Invalid port: {port}")
        return ("http", "localhost", port)
    raise ValueError(f"Blocked untrusted A2A endpoint URL host/scheme: {scheme}://{host}")


def validate_endpoint_url(raw_url: str, fixed_path: str = "/a2a/v1") -> str:
    """Reconstruct a safe canonical URL from trusted origin literals + fixed path."""
    scheme, host, port = _resolve_trusted_origin(raw_url)
    netloc = host if (scheme == "https" and port == 443) else f"{host}:{port}"
    return urllib.parse.urlunsplit((scheme, netloc, fixed_path, "", ""))


def _request_json(
    raw_url: str,
    fixed_path: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: int = 15,
) -> Dict[str, Any]:
    scheme, host, port = _resolve_trusted_origin(raw_url)
    if scheme == "https":
        conn: http.client.HTTPConnection = http.client.HTTPSConnection(host, port=port, timeout=timeout)
    else:
        conn = http.client.HTTPConnection(host, port=port, timeout=timeout)
    try:
        headers = {"Accept": "application/json"}
        body: Optional[bytes] = None
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")
        conn.request(method, fixed_path, body=body, headers=headers)
        resp = conn.getresponse()
        raw = resp.read().decode("utf-8")
        if resp.status >= 400:
            raise RuntimeError(f"A2A HTTP {resp.status}")
        return json.loads(raw)
    finally:
        conn.close()


def fetch_agent_card(base_url: str, timeout: int = 10) -> Dict[str, Any]:
    return _request_json(base_url, "/.well-known/agent-card.json", method="GET", timeout=timeout)


def send_message(rpc_url: str, text: str, skill: Optional[str] = None, timeout: int = 15) -> Dict[str, Any]:
    params: Dict[str, Any] = {
        "message": {
            "role": "user",
            "messageId": f"msg-{uuid.uuid4().hex[:10]}",
            "parts": [{"kind": "text", "text": text}],
        }
    }
    if skill:
        params["metadata"] = {"skill": skill}
    return _request_json(
        rpc_url,
        "/a2a/v1",
        method="POST",
        payload={"jsonrpc": "2.0", "id": 1, "method": "SendMessage", "params": params},
        timeout=timeout,
    )


def get_task(rpc_url: str, task_id: str, timeout: int = 15) -> Dict[str, Any]:
    return _request_json(
        rpc_url,
        "/a2a/v1",
        method="POST",
        payload={"jsonrpc": "2.0", "id": 2, "method": "GetTask", "params": {"id": task_id}},
        timeout=timeout,
    )


def cancel_task(rpc_url: str, task_id: str, timeout: int = 15) -> Dict[str, Any]:
    return _request_json(
        rpc_url,
        "/a2a/v1",
        method="POST",
        payload={"jsonrpc": "2.0", "id": 3, "method": "CancelTask", "params": {"id": task_id}},
        timeout=timeout,
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Discover and invoke A2A v1.0 agents.")
    parser.add_argument("--target", choices=("local", "pages"), default="local")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--skill", default=None)
    parser.add_argument("--prompt", default="Recommend a boxing reaction drill")
    parser.add_argument("--card-only", action="store_true")
    args = parser.parse_args(argv)

    base_url = (
        f"http://127.0.0.1:{int(args.port)}"
        if args.target == "local"
        else "https://igorganapolsky.github.io"
    )
    card_path = "/.well-known/agent-card.json" if args.target == "local" else "/Random-Timer/.well-known/agent-card.json"
    card = _request_json(base_url, card_path, method="GET")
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
