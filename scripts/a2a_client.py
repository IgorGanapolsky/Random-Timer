#!/usr/bin/env python3
"""A2A v1.0 discovery and JSON-RPC 2.0 task client for Random Tactical Timer."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any, Dict, Optional, Sequence
import urllib.request
import uuid


def fetch_agent_card(base_url: str, timeout: int = 10) -> Dict[str, Any]:
    url = f"{base_url.rstrip('/')}/.well-known/agent-card.json"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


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
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "message/send", "params": params}).encode("utf-8")
    req = urllib.request.Request(rpc_url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def get_task(rpc_url: str, task_id: str, timeout: int = 15) -> Dict[str, Any]:
    body = json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tasks/get", "params": {"id": task_id}}).encode("utf-8")
    req = urllib.request.Request(rpc_url, data=body, headers={"Content-Type": "application/json"}, method="POST")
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

    rpc_url = card["supportedInterfaces"][0]["url"]
    resp = send_message(rpc_url, args.prompt, skill=args.skill)
    print(json.dumps(resp, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
