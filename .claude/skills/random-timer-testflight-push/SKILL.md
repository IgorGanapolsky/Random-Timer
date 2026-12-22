---
name: random-timer-testflight-push
description: Push Random Timer iOS builds to Igor's iPhone via Xcode Cloud / zero-approval TestFlight delivery from any agent or workspace, check Xcode Cloud readiness, and verify live TestFlight visibility.
---

# Random Timer — Agent TestFlight Push Routine

Use this routine whenever shipping or verifying an iOS update for `IgorGanapolsky/Random-Timer` to Igor's iPhone (`iganapolsky@gmail.com`).

## 3 Zero-Approval Ways to Push to Igor's iPhone

1. **Merge/push to `develop`** (any change under `native-ios/**` or `content/pro_audio/**`):
   - Automatically triggers `.github/workflows/xcode-cloud-testflight.yml` (`mode=auto`).
2. **Comment on any same-repo PR:**
   - Post `/testflight` or `/ship-iphone` (or add label `ship-testflight`) on a PR in `IgorGanapolsky/Random-Timer`.
   - `.github/workflows/testflight-pr-command.yml` automatically dispatches a build for that exact PR commit SHA and replies with the run link.
3. **One-command CLI dispatch from anywhere (any agent, any branch or SHA):**
   ```bash
   gh workflow run xcode-cloud-testflight.yml \
     --repo IgorGanapolsky/Random-Timer \
     --ref develop \
     -f mode=auto \
     -f ref=develop
   ```

## Modes
- `mode=auto` (default): tries native Xcode Cloud first; if GitHub SCM or the TestFlight Internal Testing post-action isn't enabled in App Store Connect yet (or a 40-char SHA is pinned), automatically falls back to signed Fastlane `beta` on `macos-26` + `verify_release.py` + `ensure_internal_distribution.py`.
- `mode=xcode_cloud_status`: read-only ASC Xcode Cloud + TestFlight build audit.
- `mode=xcode_cloud_bootstrap`: idempotently creates/updates `Random Timer - Auto TestFlight (develop)` in App Store Connect (`https://appstoreconnect.apple.com/apps/6758355312/ci/workflows`).
- `mode=fastlane_direct`: forces direct signed Fastlane upload on `macos-26`.

## Mandatory Verification Before Claiming "Shipped to iPhone"
Never claim a build is on Igor's iPhone until the GitHub Actions run reaches `conclusion: success` and logs:
- `✅ iOS: VISIBLE — TestFlight <version> build <N> is attached to groups ... and required tester membership is present.`

## Guardrails
- Never reintroduce `com.apple.developer.private-cloud-compute` into `native-ios/RandomTimer/RandomTimer.entitlements` (caught by `ci_post_clone.sh` and `scripts/apple_pcc_gate.py`).
- Keep `ITSAppUsesNonExemptEncryption=false` in both `Info.plist` files so builds never stall in Missing Compliance.
- Never allow fork PRs to dispatch signed TestFlight builds.
