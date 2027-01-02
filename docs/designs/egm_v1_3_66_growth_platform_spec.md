# EGM Spec: Random Tactical Timer Growth, Video, DAK, A2A & Observability Architecture (v1.3.66)

- **Owner:** Autonomous CEO/CTO (Antigravity)
- **Date:** 2027-01-02
- **Methodology:** Google Elephant-Goldfish Model (`google/elephant-goldfish-model`) — Elephant authors explicit spec + invariants; stateless Goldfish reviewer audits cold with zero chat history before promotion.
- **North Star:** `$300/day` verified settled external net payouts (`$0.00/day` baseline as of 2027-01-02).

## 1. Problem Statement & Verified Bottlenecks
1. **Zero Video Conversion Asset on Landing Page & README:** `marketing/site/index.html` and `README.md` only display static images, with no audible demonstration of the unpredictable cue + Pro voice callouts.
2. **Analytics Silos (`DAK` Score 15/100 baseline):** `random-timer-ios-2026` had zero BigQuery datasets, zero revenue sensitivity views, and zero GraphRAG bottleneck lineage.
3. **Zero A2A v1.0 Interoperability (`0/100` baseline):** External agents cannot discover Random Tactical Timer skills via `/.well-known/agent-card.json` or invoke JSON-RPC `message/send`.
4. **Telemetry & Model Spend Gaps:** Coralogix (`cx498` / US2) had 0 ingested logs; local `gemma4:e4b` (`$0`) and AI Studio `gemini-decision-2` / `gemini-4-hydrogen` were unrouted; `Random-Timer` was unindexed in local Spanner Omni (`spannercg`).
   *(Note: `internal-distribution.yml` `main`-branch trigger alignment is tracked in a separate surgical CI PR outside this spec.)*

## 2. Explicit Scope & Non-Goals
- **In Scope (`$0` extra spend):**
  - Deterministic Pillow + FFmpeg studio (`scripts/build_viral_videos.py`) + landing-page video hero + `VideoObject` JSON-LD + `README.md` animated preview + Apify budget-guarded hook miner (`scripts/apify_viral_intel.py`, hard `$0.25` cap).
  - Live `$0` BigQuery Sandbox warehouse (`random-timer-ios-2026.random_timer_analytics`: 6 tables, `revenue_north_star_model` view, `random_timer_revenue_graph` Property Graph) + `scripts/dak_bigquery_sync.py`.
  - Official A2A v1.0 Agent Card (`marketing/site/.well-known/agent-card.json`) + runnable stdlib JSON-RPC server/client (`scripts/a2a_agent_server.py`, `scripts/a2a_client.py`).
  - Coralogix `cx498` telemetry exporter (`scripts/coralogix_telemetry.py`, defensive secret key stripping, zero hardcoded keys).
  - Hybrid `$0` Gemma 4 E4B + Google AI Studio router (`scripts/gemma_aistudio_router.py`).
- **Non-Goals (Hard Guardrails):**
  - No live store pricing or billing gateway mutations.
  - No auto-publishing to external social/email channels without explicit authorization.
  - No paid GCP billing activation, paid Spanner Cloud provisioning, or paid Apify overages.
  - No weakening of GitHub deployment environment branch policies or self-approval of CEO gates.

## 3. Acceptance & Failure-Mode Criteria (Goldfish Checklist)
1. **Apify Budget Enforcement:** `scripts/apify_viral_intel.py` rejects `max_usd > 0.25` or `max_items > 25` with `ValueError`, passes `maxTotalChargeUsd` and `maxItems` query parameters server-side to Apify, supports `--dry-run` (exit `0` without token), and exits `2` cleanly with structured JSON error when `APIFY_TOKEN` is unset.
2. **Coralogix Recursive Secret Safety:** `scripts/coralogix_telemetry.py` recursively and case-insensitively strips any `token`/`secret`/`password`/`api_key`/`authorization` keys across nested dicts and lists (verified by `test_coralogix_telemetry_strips_secrets_and_dry_runs`) and exits `2` cleanly when `CORALOGIX_API_KEY` is absent without `--dry-run`.
3. **A2A v1.0 Conformance:** Live local HTTP round-trip verifies `GET /.well-known/agent-card.json` (`protocolVersion == "1.0"`), `POST /a2a/v1` `message/send`, `tasks/get`, `tasks/cancel`, and JSON-RPC error `-32601` / `-32001`.
4. **DAK BigQuery Sandbox & Property Graph Verification:** `scripts/dak_bigquery_sync.py` validates single-statement SQL rules (`test_dak_bigquery_statements_are_single_statement_and_valid`), and live BigQuery Sandbox (`random-timer-ios-2026.random_timer_analytics`) verifies 100% edge join resolution and live GQL `GRAPH ... MATCH` execution at `$0` billed.
5. **Gemma + AI Studio Router Verification:** `scripts/gemma_aistudio_router.py` routes `local_triage` -> `gemma4:e4b`, `decision_gate` -> `gemini-decision-2`, `grounded_aso` -> `gemini-4-hydrogen` (`cost_usd == "0.00"`), verifies `--dry-run`, and fails closed with non-zero exit when Ollama/AI Studio is unreachable.
6. **Web Performance, Schema & Honesty Contract:** `explainer-16x9.mp4 <= 6 MB`, `explainer-preview.gif <= 4 MB`, `explainer.vtt` valid `WEBVTT`, `VideoObject` JSON-LD in `marketing/site/index.html` parses cleanly (`test_landing_page_video_object_json_ld_parses_cleanly`), and `pytest scripts/tests/test_home_timer.py scripts/tests/test_viral_video_assets.py scripts/tests/test_platform_integrations.py -q` passes 100%. No fabricated revenue, testimonials, or unshipped claims.
