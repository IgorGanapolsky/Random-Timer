# Agent-Driven Xcode Cloud & TestFlight Delivery

## 1. Automatic delivery on pushes to develop

Apple starts the Xcode Cloud workflow for changes under `native-ios/**` or `content/pro_audio/**` on `develop`. Its post-action distributes to internal TestFlight testers.

GitHub checks the Apple workflow, branch, exact commit, build number, marketing version and internal tester visibility. The standalone `observe` command is read-only by default.

With `--recover-after 600`, the push workflow waits ten minutes for an Apple start. An existing matching manual run can also satisfy the check. Only the first attempt on the current `develop` head can request one recovery build. An active or ambiguous run, a verification error or a failed build prevents automatic recovery. GitHub never retries an uncertain submission. Check Apple before making any manual request.

The scheduled health check reports delivery gaps. The Xcode Cloud post-clone log warns when the Firebase configuration or PostHog environment setting is missing. A successful TestFlight upload alone does not confirm crash reporting or analytics.

The separate Internal Distribution workflow still handles Android. Its iOS signoff and upload run only on `main` pushes or manual requests. Direct Fastlane delivery remains available for explicit requests, including pinned commits.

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
- `-f mode=xcode_cloud_bootstrap` — idempotently create/update `Random Timer - Auto TestFlight (develop)` in Xcode Cloud.
- `-f mode=fastlane_direct` — skip Xcode Cloud and upload directly via Fastlane on `macos-26`.

## 4. Daily health and manual recovery

**`.github/workflows/testflight-health-routine.yml`** runs daily at 13:00 UTC and via `workflow_dispatch`:
- Audits App Store Connect Xcode Cloud readiness and auto-runs `bootstrap` as soon as GitHub SCM is linked in App Store Connect.
- Verifies `iganapolsky@gmail.com` TestFlight visibility via `scripts/ensure_internal_distribution.py`.
- Reports missing delivery or visibility on schedule. To request recovery after checking Apple, run the routine manually with `auto_heal` enabled.

## 5. Xcode Cloud `ci_scripts` Guarantees

Located in `native-ios/ci_scripts/` alongside `RandomTimer.xcodeproj`:
- **`ci_post_clone.sh`**: fails fast if unprovisioned `com.apple.developer.private-cloud-compute` appears in `RandomTimer.entitlements`, hydrates optional `GoogleService-Info.plist`, guarantees strictly monotonic `CURRENT_PROJECT_VERSION` (`max(500, current) + CI_BUILD_NUMBER`) across both app + widget targets, and writes `native-ios/TestFlight/WhatToTest.en-US.txt`.
- **`ci_pre_xcodebuild.sh`**: verifies app & widget `MARKETING_VERSION` + `CURRENT_PROJECT_VERSION` parity and confirms `ITSAppUsesNonExemptEncryption=false` in both `Info.plist` files so TestFlight never stalls on Missing Compliance.
- **`ci_post_xcodebuild.sh`**: refreshes `native-ios/TestFlight/WhatToTest.en-US.txt` on archive completion.
