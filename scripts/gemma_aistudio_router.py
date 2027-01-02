#!/usr/bin/env python3
"""Hybrid $0 AI router: Local Gemma 4 E4B (Ollama) + Google AI Studio (Hydrogen / Helium / Decision-2 / Gemma 4).

Routes each Random Tactical Timer operational task to the highest-ROI $0 tier:
  1. Offline / zero-token local triage, draft critique, PR diff summaries -> Ollama `gemma4:e4b` (127.0.0.1:11434)
  2. Calibrated binary/rubric ship-or-hold decisions (0 output tokens) -> AI Studio `gemini-decision-2`
  3. Grounded web/ASO research & coding -> AI Studio `gemini-4-hydrogen` / `gemini-helium`
  4. High-volume free-tier open-weight synthesis -> AI Studio `gemma-4-26b-a4b-it` / `gemma-4-31b-it`
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from typing import Any, Dict, Optional, Sequence
import urllib.error
import urllib.request

OLLAMA_URL = "http://127.0.0.1:11434/api/generate"
DEFAULT_LOCAL_GEMMA = "gemma4:e4b"
GEMINI_API_BIN = "/Users/iganapolsky/.local/bin/gemini-api"

ROUTE_TABLE: Dict[str, Dict[str, str]] = {
    "local_triage": {"backend": "ollama", "model": DEFAULT_LOCAL_GEMMA, "cost_usd": "0.00"},
    "mobile_coach_proto": {"backend": "ollama", "model": DEFAULT_LOCAL_GEMMA, "cost_usd": "0.00"},
    "decision_gate": {"backend": "gemini-api-decide", "model": "gemini-decision-2", "cost_usd": "0.00"},
    "grounded_aso": {"backend": "gemini-api-generate", "model": "gemini-4-hydrogen", "cost_usd": "0.00"},
    "fast_eval": {"backend": "gemini-api-generate", "model": "gemini-helium", "cost_usd": "0.00"},
    "cloud_gemma": {"backend": "gemini-api-generate", "model": "gemma-4-26b-a4b-it", "cost_usd": "0.00"},
}


def resolve_route(task_kind: str) -> Dict[str, str]:
    if task_kind not in ROUTE_TABLE:
        raise ValueError(f"Unknown task kind '{task_kind}'. Valid: {', '.join(sorted(ROUTE_TABLE))}")
    return dict(ROUTE_TABLE[task_kind])


def run_local_gemma(prompt: str, model: str = DEFAULT_LOCAL_GEMMA, timeout: int = 45) -> Dict[str, Any]:
    body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
    req = urllib.request.Request(OLLAMA_URL, data=body, method="POST", headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    return {
        "backend": "ollama",
        "model": model,
        "response": (data.get("response") or "").strip(),
        "eval_count": data.get("eval_count", 0),
    }


def run_gemini_cli(backend: str, model: str, prompt: str, grounding: bool = False, input_file: Optional[str] = None) -> Dict[str, Any]:
    cli = GEMINI_API_BIN if shutil.which(GEMINI_API_BIN) or subprocess.os.path.exists(GEMINI_API_BIN) else "gemini-api"
    stdin_data: Optional[str] = None
    if backend == "gemini-api-decide":
        cmd = [cli, "decide", prompt, "-m", model, "-o", "json"]
        if input_file:
            cmd.extend(["-i", input_file])
        else:
            cmd.append("--stdin")
            stdin_data = prompt
    else:
        cmd = [cli, "generate", prompt, "-m", model, "--stream=false", "-o", "json"]
        if grounding:
            cmd.extend(["--body", '{"tools":[{"google_search":{}}],"store":false}'])
    proc = subprocess.run(cmd, input=stdin_data, capture_output=True, text=True, check=False, timeout=90)
    if proc.returncode != 0:
        raise RuntimeError(f"gemini-api failed ({proc.returncode}): {proc.stderr.strip()[:400]}")
    return {"backend": backend, "model": model, "raw": json.loads(proc.stdout)}


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Hybrid $0 Gemma 4 E4B + Google AI Studio router.")
    parser.add_argument("--task", choices=sorted(ROUTE_TABLE.keys()), default="local_triage")
    parser.add_argument("--prompt", required=True)
    parser.add_argument("--grounding", action="store_true", help="Attach Google Search grounding for AI Studio routes.")
    parser.add_argument("--dry-run", action="store_true", help="Show routing decision without executing inference.")
    args = parser.parse_args(argv)

    route = resolve_route(args.task)
    if args.dry_run:
        print(json.dumps({"dry_run": True, "task": args.task, **route, "grounding": args.grounding}, indent=2))
        return 0

    if route["backend"] == "ollama":
        res = run_local_gemma(args.prompt, model=route["model"])
    else:
        res = run_gemini_cli(route["backend"], route["model"], args.prompt, grounding=args.grounding)
    print(json.dumps({"ok": True, "task": args.task, **res}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
