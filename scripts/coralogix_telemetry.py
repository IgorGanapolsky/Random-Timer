#!/usr/bin/env python3
"""Coralogix (cx498 / US2) OTLP & REST Logs exporter for Random Tactical Timer.

Streams structured operational telemetry (CI releases, growth funnel snapshots,
A2A v1.0 task executions, and IAP billing health alerts) into Igor's Coralogix
tenant (`https://igor.app.cx498.coralogix.com`, cluster `cx498` / `us2`).

Security guardrails:
  - Reads `CORALOGIX_API_KEY` only from environment (never hardcoded or logged).
  - Never includes PII, customer emails, or secret values in payloads.
  - Supports `--dry-run` for zero-network CI verification.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time
from typing import Any, Dict, List, Optional, Sequence
import urllib.error
import urllib.request

CORALOGIX_REGION = "us2"
CORALOGIX_DOMAIN = "cx498.coralogix.com"
CORALOGIX_LOGS_ENDPOINT = "https://ingress.us2.coralogix.com/logs/v1/singles"
CORALOGIX_OTLP_ENDPOINT = "https://ingress.us2.coralogix.com:443/v1/traces"
DEFAULT_APP_NAME = "random-tactical-timer"
VALID_SUBSYSTEMS = ("ci-ops", "growth-funnel", "a2a-agent", "apple-webhook", "viral-video", "dak-bigquery")

# Coralogix Logs v1 severity levels (1=Debug .. 6=Critical)
SEVERITY_MAP = {
    "debug": 1,
    "verbose": 2,
    "info": 3,
    "warn": 4,
    "warning": 4,
    "error": 5,
    "critical": 6,
}


SECRET_KEY_SUBSTRINGS = ("token", "secret", "password", "api_key", "apikey", "private_key", "authorization")


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            k: _sanitize_value(v)
            for k, v in value.items()
            if not any(bad in str(k).lower() for bad in SECRET_KEY_SUBSTRINGS)
        }
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    return value


def build_log_entry(
    subsystem: str,
    event_name: str,
    payload: Dict[str, Any],
    severity: str = "info",
    application_name: str = DEFAULT_APP_NAME,
    timestamp_ms: Optional[int] = None,
) -> Dict[str, Any]:
    if subsystem not in VALID_SUBSYSTEMS:
        raise ValueError(f"Unsupported subsystem '{subsystem}'. Expected one of: {', '.join(VALID_SUBSYSTEMS)}")
    sev_num = SEVERITY_MAP.get(severity.lower())
    if sev_num is None:
        raise ValueError(f"Unsupported severity '{severity}'.")

    # Recursively and case-insensitively strip secret-looking keys
    safe_payload = _sanitize_value(payload)
    ts = timestamp_ms if timestamp_ms is not None else int(time.time() * 1000)
    return {
        "applicationName": application_name,
        "subsystemName": subsystem,
        "computerName": "random-timer-ops",
        "severity": sev_num,
        "timestamp": ts,
        "text": json.dumps(
            {
                "event": event_name,
                "service": application_name,
                "subsystem": subsystem,
                "emitted_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "data": safe_payload,
            },
            sort_keys=True,
        ),
    }


def send_logs(entries: Sequence[Dict[str, Any]], api_key: str, endpoint: str = CORALOGIX_LOGS_ENDPOINT) -> Dict[str, Any]:
    body = json.dumps(list(entries)).encode("utf-8")
    req = urllib.request.Request(
        endpoint,
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        return {"http_status": resp.status, "sent": len(entries), "endpoint": endpoint}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Emit structured telemetry to Coralogix cx498 (US2).")
    parser.add_argument("--subsystem", choices=VALID_SUBSYSTEMS, default="ci-ops")
    parser.add_argument("--event", required=True, help="Structured event name (e.g. funnel_snapshot, release_gate)")
    parser.add_argument("--severity", choices=("debug", "info", "warn", "error", "critical"), default="info")
    parser.add_argument("--data-json", default="{}", help="JSON object payload (secret keys are stripped).")
    parser.add_argument("--dry-run", action="store_true", help="Validate and print sanitized log payload without sending.")
    args = parser.parse_args(argv)

    data = json.loads(args.data_json)
    if not isinstance(data, dict):
        raise SystemExit("--data-json must decode to a JSON object")

    entry = build_log_entry(args.subsystem, args.event, data, severity=args.severity)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "endpoint": CORALOGIX_LOGS_ENDPOINT, "entries": [entry]}, indent=2))
        return 0

    api_key = os.environ.get("CORALOGIX_API_KEY", "").strip()
    if not api_key:
        print(
            json.dumps(
                {
                    "ok": False,
                    "error": "CORALOGIX_API_KEY not set in environment",
                    "console_url": "https://igor.app.cx498.coralogix.com/settings/api-keys",
                },
                indent=2,
            ),
            file=sys.stderr,
        )
        return 2

    try:
        res = send_logs([entry], api_key)
    except urllib.error.HTTPError as exc:
        print(json.dumps({"ok": False, "http_status": exc.code, "reason": str(exc.reason)}, indent=2), file=sys.stderr)
        return 1

    print(json.dumps({"ok": True, **res}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
