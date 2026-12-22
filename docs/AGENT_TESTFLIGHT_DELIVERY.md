# Agent-Driven Xcode Cloud & TestFlight Delivery

Any agent (Claude, Codex, Gemini, Grok, Muse, Instinct) can push an iOS build of **Random Timer** straight to Igor's iPhone via TestFlight with **zero manual approval clicks** from anywhere.

## 1. Automatic Delivery on Push to `develop`

Merging or pushing any change under `native-ios/**` or `content/pro_audio/**` to `develop` automatically triggers **`.github/workflows/xcode-cloud-testflight.yml`**:

1. **Primary rail (Xcode Cloud):** Runs `scripts/asc/xcode_cloud.py bootstrap` + `trigger --wait` to build on Apple's Xcode Cloud servers using `native-ios/ci_scripts/` (`ci_post_clone.sh`, `ci_pre_xcodebuild.sh`, `ci_post_xcodebuild.sh`), auto-generating `native-ios/TestFlight/WhatToTest.en-US.txt` and distributing to TestFlight Internal Testing.
2. **Automatic zero-wait fallback (Direct Fastlane on `macos-26`):** If Xcode Cloud's one-time GitHub App OAuth link or TestFlight Internal Testing post-action in App Store Connect (`https://appstoreconnect.apple.com/apps/6758355312/ci/workflows`) has not been completed yet — or when a pinned 40-char commit SHA is requested — the workflow immediately builds, signs via `fastlane match`, uploads via `fastlane beta`, waits for App Store Connect processing (`VALID`), and proves visibility for `iganapolsky@gmail.com` via `scripts/ensure_internal_distribution.py`.

## 2. PR Slash-Command & Label Push (`/testflight`)

Comment `/testflight` or `/ship-iphone` (or apply the `ship-testflight` label) on any same-repo PR in `IgorGanapolsky/Random-Timer`. **`.github/workflows/testflight-pr-command.yml`** dispatches `xcode-cloud-testflight.yml` against that exact PR head SHA and replies with the live Actions link (fork PRs are refused for secret safety).

## 3. One-Command On-Demand Push (Any Agent, Any Branch/SHA)

```bash
# Push develop (or any feature branch / commit SHA) to Igor's iPhone TestFlight:
gh workflow run xcode-cloud-testflight.yml \
  --repo IgorGanapolsky/Random-Timer \
  --ref develop \
  -f mode=auto \
  -f ref=develop
```

Other modes:
- `-f mode=xcode_cloud_status` — read-only audit of App Store Connect Xcode Cloud (`ciProducts`, `scmRepositories`, `ciWorkflows`, latest TestFlight builds).
- `-f mode=xcode_cloud_bootstrap` — idempotently create/update `Random Timer - Auto TestFlight (develop)` in Xcode Cloud and trigger a build.
- `-f mode=fastlane_direct` — skip Xcode Cloud and upload directly via Fastlane on `macos-26`.

## 4. Daily Health & Auto-Heal Routine

**`.github/workflows/testflight-health-routine.yml`** runs daily at 8:00 AM ET (`0 13 * * *` UTC) and via `workflow_dispatch`:
- Audits App Store Connect Xcode Cloud readiness and auto-runs `bootstrap` as soon as GitHub SCM is linked in App Store Connect.
- Verifies `iganapolsky@gmail.com` TestFlight visibility via `scripts/ensure_internal_distribution.py`.
- Auto-triggers a recovery `Xcode Cloud & TestFlight Push` if the latest `develop` run failed or TestFlight visibility is missing.

## 5. Xcode Cloud `ci_scripts` Guarantees

Located in `native-ios/ci_scripts/` alongside `RandomTimer.xcodeproj`:
- **`ci_post_clone.sh`**: fails fast if unprovisioned `com.apple.developer.private-cloud-compute` appears in `RandomTimer.entitlements`, hydrates optional `GoogleService-Info.plist`, guarantees strictly monotonic `CURRENT_PROJECT_VERSION` (`max(500, current) + CI_BUILD_NUMBER`) across both app + widget targets, and writes `native-ios/TestFlight/WhatToTest.en-US.txt`.
- **`ci_pre_xcodebuild.sh`**: verifies app & widget `MARKETING_VERSION` + `CURRENT_PROJECT_VERSION` parity and confirms `ITSAppUsesNonExemptEncryption=false` in both `Info.plist` files so TestFlight never stalls on Missing Compliance.
- **`ci_post_xcodebuild.sh`**: refreshes `native-ios/TestFlight/WhatToTest.en-US.txt` on archive completion.
