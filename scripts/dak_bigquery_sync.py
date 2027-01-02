#!/usr/bin/env python3
"""Google Cloud Data Agent Kit (DAK) BigQuery sync & SQL contract generator for Random Tactical Timer.

Generates governed, $0 BigQuery Sandbox SQL statements (one statement per execution,
zero PII, timestamped provenance) from repository telemetry artifacts for dataset
`random-timer-ios-2026.random_timer_analytics`.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROJECT = "random-timer-ios-2026"
DEFAULT_DATASET = "random_timer_analytics"


def build_warehouse_statements(
    repo_root: Path = REPO_ROOT,
    project_id: str = DEFAULT_PROJECT,
    dataset: str = DEFAULT_DATASET,
) -> List[Dict[str, str]]:
    """Build single-statement BigQuery DDL/DML payloads compliant with DAK MCP rules."""
    fq = f"`{project_id}.{dataset}`"
    play_path = repo_root / "marketing/data/play_iap_catalog.json"
    aeo_path = repo_root / "marketing/data/aeo_visibility_scored.json"
    baseline_path = repo_root / "marketing/data/aeo_visibility_baseline.json"
    play = json.loads(play_path.read_text(encoding="utf-8")) if play_path.is_file() else {}
    aeo = json.loads(aeo_path.read_text(encoding="utf-8")) if aeo_path.is_file() else {}
    baseline = json.loads(baseline_path.read_text(encoding="utf-8")) if baseline_path.is_file() else {}

    raw_measured = str(aeo.get("measured_at") or baseline.get("measured_at") or "").strip()
    audit_date_sql = f"DATE '{raw_measured[:10]}'" if len(raw_measured) >= 10 else "CAST(NULL AS DATE)"

    per_engine = aeo.get("per_engine") or {}
    aeo_structs = []
    for engine_name, metrics in sorted(per_engine.items()):
        safe_engine = str(engine_name).replace("'", "")
        aeo_structs.append(
            "STRUCT("
            f"{audit_date_sql} AS audit_date, "
            f"CURRENT_TIMESTAMP() AS ingested_at_utc, "
            f"'{safe_engine}' AS engine, "
            f"{int(metrics.get('prompts_tested', 0))} AS prompts_tested, "
            f"{int(metrics.get('mentions', 0))} AS mentions, "
            f"{int(metrics.get('top_three', 0))} AS top_three, "
            f"{float(metrics.get('mention_rate', 0.0))} AS mention_rate, "
            f"{float(metrics.get('recommendation_rate', 0.0))} AS recommendation_rate, "
            f"{float(metrics.get('share_of_voice', 0.0))} AS share_of_voice)"
        )
    aeo_sql_body = ",\n  ".join(aeo_structs) or (
        f"STRUCT({audit_date_sql} AS audit_date, CURRENT_TIMESTAMP() AS ingested_at_utc, 'none' AS engine, "
        "0 AS prompts_tested, 0 AS mentions, 0 AS top_three, 0.0 AS mention_rate, 0.0 AS recommendation_rate, 0.0 AS share_of_voice)"
    )

    play_status = str(play.get("status", "unknown")).replace("'", "")
    return [
        {
            "name": "ensure_schema",
            "sql": (
                f"CREATE SCHEMA IF NOT EXISTS {fq} "
                "OPTIONS (location = 'US', description = 'Random Tactical Timer DAK analytics warehouse');"
            ),
        },
        {
            "name": "sync_aeo_visibility",
            "sql": (
                f"CREATE OR REPLACE TABLE `{project_id}.{dataset}.aeo_visibility_scores` AS\n"
                f"SELECT * FROM UNNEST([\n  {aeo_sql_body}\n]);"
            ),
        },
        {
            "name": "verify_revenue_model",
            "sql": (
                f"SELECT snapshot_date, verified_daily_net_payout_usd, daily_net_gap_usd, "
                f"paywall_to_attempt_rate, daily_pro_sales_needed_small_biz_85pct, '{play_status}' AS play_catalog_status "
                f"FROM `{project_id}.{dataset}.revenue_north_star_model`;"
            ),
        },
        {
            "name": "traverse_bottleneck_graph",
            "sql": (
                f"GRAPH `{project_id}.{dataset}.random_timer_revenue_graph`\n"
                "MATCH (fix:Entity)-[r1:Relates]->(bug:Entity)-[r2:Relates]->(stage:Entity)\n"
                "WHERE r1.relation = 'RESOLVES' AND r2.relation = 'BLOCKS'\n"
                "RETURN fix.label AS shipped_fix, bug.label AS bottleneck, stage.label AS affected_stage, bug.metric_value AS impact_metric\n"
                "ORDER BY impact_metric DESC;"
            ),
        },
    ]


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Generate governed Google Cloud Data Agent Kit BigQuery SQL statements.")
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--project-id", default=DEFAULT_PROJECT)
    parser.add_argument("--dataset", default=DEFAULT_DATASET)
    parser.add_argument("--print-sql", action="store_true")
    args = parser.parse_args(argv)

    stmts = build_warehouse_statements(args.repo_root, args.project_id, args.dataset)
    # Enforce single-statement DAK MCP rule (no stacked multi-statement semicolons)
    for st in stmts:
        stripped = st["sql"].strip().rstrip(";")
        if ";" in stripped:
            raise RuntimeError(f"Statement {st['name']} contains multiple semicolons")

    if args.print_sql:
        for st in stmts:
            print(f"-- [{st['name']}]\n{st['sql']}\n")
    else:
        print(json.dumps({"ok": True, "project_id": args.project_id, "dataset": args.dataset, "statement_count": len(stmts), "names": [s["name"] for s in stmts]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
