# iOS E2E regression plan (Random Tactical Timer)

Goal: a crash like the Dec 2026 Pro paywall crash (1.3.60) cannot reach the App Store.

## Why it shipped (findings from the repo and GitHub API)

1. `ci.yml`, `device-tests.yml` and `main.yml` are disabled on GitHub (`disabled_manually`). The last `ci.yml` run on `develop` was Sep 16, 2026. Nothing gated the 1.3.60 changes.
2. Even when enabled, `device-tests.yml` runs the **smoke tier** on PRs (`CI_IOS_DEVICE_TIER=smoke`). Paywall Maestro flows only ran on manual dispatch.
3. `ci.yml` iOS job skips `RandomTimerUITests` (`-skip-testing:RandomTimerUITests`). The paywall is never opened by an automated test in a PR.
4. No StoreKit configuration file exists, so `Product.products(for:)` returns empty in simulator and purchase/restore paths are untested.

## Test layers

| Layer | What | Where | Gate |
|---|---|---|---|
| L0 | Unit tests (`RandomTimerTests`) | `ci.yml` ios job | every PR |
| L1 | Launch smoke: app starts, Start First Drill visible | `.maestro/ios-smoke-test.yaml` | every PR |
| L2 | Paywall opens from Pro tap, Restore works, no crash | `.maestro/regression-pro-paywall-opens-ios.yaml` plus existing paywall flows | every PR |
| L3 | StoreKit purchase / restore / entitlement unlock | XCUITest + `RandomTimer.storekit` (config added, tests are phase 2) | every PR |
| L4 | Release gate: L0-L3 green on the exact commit that gets built | required status check on `develop` and `main` | before any TestFlight or App Store submission |
| L5 | Real device TestFlight check by owner (sandbox account) | manual, 5 steps | before pressing Submit |

## What shipped (PR #1993)

- `.github/workflows/ios-e2e-regression.yml`: macOS 15 job ("iOS launch + paywall + StoreKit regression"). Builds the app for simulator (no signing), runs unit tests, runs L1 and L2 Maestro flows, fails on any `RandomTimer` crash report, uploads xcresult, JUnit and screenshots. Triggers: `pull_request` into develop/main/release/hotfix, `merge_group`, and `workflow_dispatch`. No secrets, no upload, no release steps.
- `.maestro/regression-pro-paywall-opens-ios.yaml`: taps Pro, asserts paywall, taps Restore, closes.
- `native-ios/RandomTimer/StoreKit/RandomTimer.storekit`: test-only catalog for `com.iganapolsky.randomtimer.pro` (non-consumable), `.pro.monthly` ($3.99/mo) and `.elite` ($29.99/yr, the annual SKU). The Pro one-time price (9.99) is a placeholder, only used locally.
- `@MainActor` fixes in `RandomTimerUITests.swift`.

Nothing here is wired into the Xcode project beyond test code, so app behavior and builds are unchanged.

## Verified in CI

- Green on the fixed branch: https://github.com/IgorGanapolsky/Random-Timer/actions/runs/47200099319 (earlier greens: runs/47173600368, runs/47185346108). A full run takes about 20-30 min on the free macOS runners.
- Crash-catching proof: the same workflow run against the pre-fix commit fails with a `RandomTimer` crash report: https://github.com/IgorGanapolsky/Random-Timer/actions/runs/47200153956. The gate catches the 1.3.60-class paywall crash.
- CI needs PostHog initialized: the workflow sets a dummy `POSTHOG_API_KEY` and does not set `RT_SKIP_FIREBASE_FOR_CI` (a dummy Firebase plist crashes the app at launch).

## Required check on develop: created, enforcement pending

Ruleset https://github.com/IgorGanapolsky/Random-Timer/settings/rules/28697258 targets `develop`, requires the "iOS launch + paywall + StoreKit regression" check, and bypasses Dependabot. **Enforcement is DISABLED on purpose.** GitHub Actions cannot be added as a bypass actor in the ruleset UI (only installed apps are offered; Dependabot is), and enabling the ruleset as-is would reject the `github-actions[bot]` direct pushes to `develop` (`wiki-sync`, `admob_status`, `play_iap_catalog`, `ROSE-lite`), because a required status check blocks ref updates whose commits have no passing check. Enforcement stays off until those automations are converted from direct pushes to PR-based updates. Until then the gate still runs on every PR but a red PR can technically be merged.

## Phase 2 (needs Xcode on a Mac, not done here)

1. Add the `.storekit` file to the `RandomTimer` scheme: Edit Scheme, Run, Options, StoreKit Configuration. (Apple: [Setting up StoreKit testing in Xcode](https://developer.apple.com/documentation/xcode/setting-up-storekit-testing-in-xcode)). Use `SKTestSession` ([docs](https://developer.apple.com/documentation/storekittest/sktestsession)) in the UI test target to reset transactions per test and to buy with `buyProduct(identifier:)` without a purchase sheet.
2. Add `PaywallPurchaseUITests.swift` (needs adding to `project.pbxproj`):
   - open paywall, assert plans and prices from the StoreKit catalog show (catches the "products EMPTY" state);
   - buy Pro with `SKTestSession`, assert Pro locks disappear;
   - relaunch, assert entitlement persists;
   - clear transactions, tap Restore, assert no crash and a sensible message;
   - failure cases: `failTransactionsEnabled`, `.userCancelled`, deferred (Ask to Buy).
3. Convert the four `github-actions[bot]` automations on develop to PR-based updates, then flip the ruleset above to Active. Also consider the same ruleset on `main`.
4. Stop skipping `RandomTimerUITests` in `ci.yml` once they are stable on the CI simulator, or move them into this workflow.
5. Re-enable `ci.yml` and `device-tests.yml` only after the above passes. Keep release workflows (`ios-submit-review.yml` etc.) disabled; make them depend on the L4 check.
6. Make crash detection stronger: `DeepLinkRouter` already supports paywall deep links, so `xcrun simctl openurl` can drive the paywall directly, then assert the process is still alive.

## Known limits

- The simulator cannot prove Apple's real sandbox purchase. L5 stays manual (sandbox tester on a TestFlight build).
- Maestro is installed from `get.maestro.mobile.dev` at run time, same as the existing device-tests script. Pin a version in phase 2.

## Sources

- https://developer.apple.com/documentation/xcode/setting-up-storekit-testing-in-xcode
- https://developer.apple.com/documentation/storekittest/sktestsession
- https://docs.github.com/en/actions/reference/runners/github-hosted-runners
- https://docs.maestro.dev/maestro-cloud/ci-cd-integration/github-actions
