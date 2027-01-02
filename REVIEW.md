# Random Tactical Timer — Linear Code & Review Guidelines

Apply these checks on every pull request and Linear Code session in `IgorGanapolsky/Random-Timer`:

## 1. Billing, Paywall & Revenue Safety
- Never fabricate revenue, ratings, download counts, or testimonial numbers in UI copy or store metadata.
- Keep iOS StoreKit 2 (`ProManager.swift`) and Android Play Billing (`ProManager.kt`) as the authoritative entitlement source; never gate existing paid users out of unlocked Pro features.
- Keep iOS (`native-ios/`) and Android (`native-android/`) conversion, paywall, and timer-default changes in parity and verify `scripts/tests/test_mobile_design_parity.py`, `test_mobile_feature_parity.py`, and `test_timer_defaults_parity.py`.

## 2. CI, Security & Workflow Contracts
- Never bypass branch protection, use `[skip ci]`, or weaken required checks.
- Any edit under `.github/workflows/**` must pass `scripts/tests/test_workflow_security_contracts.py` (no `${{ inputs.* }}` inside `run:`, no `${{ secrets.* }}` inside `if:`, pinned third-party action SHAs, least-privilege `permissions:`, verified checksums for downloaded binaries).
- Never commit live secrets, API keys, service accounts, or real user PII; CI placeholders must be visibly synthetic.

## 3. Store & Distribution Guardrails
- Keep `develop` green before merging; do not trigger live App Store / Google Play production uploads or paid ad spend without explicit approval.
- Link every PR to its Linear issue (`AGENT-<n>`) in the title, branch, or description and record exact local/CI verification counts before requesting merge.
