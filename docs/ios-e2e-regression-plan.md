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
| L2 | Paywall opens from Pro tap, Restore works, no crash | `.maestro/regression-pro-paywall-opens-ios.yaml` (new) plus existing paywall flows | every PR touching `native-ios/**` |
| L3 | StoreKit purchase / restore / entitlement unlock | XCUITest + `RandomTimer.storekit` (new config, tests are phase 2) | every PR touching `native-ios/**` |
| L4 | Release gate: L0-L3 green on the exact commit that gets built | required status check on `develop` and `main` | before any TestFlight or App Store submission |
| L5 | Real device TestFlight check by owner (sandbox account) | manual, 5 steps | before pressing Submit |

## What this PR adds

- `.github/workflows/ios-e2e-regression.yml`: macOS 15 job. Builds the app for simulator (no signing), runs unit tests, runs L1 and L2 Maestro flows, fails on any `RandomTimer` crash report, uploads xcresult, JUnit and screenshots. **Manual trigger only.** The `pull_request` trigger is commented out. No secrets, no upload, no release steps.
- `.maestro/regression-pro-paywall-opens-ios.yaml`: taps Pro, asserts paywall, taps Restore, closes.
- `native-ios/RandomTimer/StoreKit/RandomTimer.storekit`: test-only catalog for `com.iganapolsky.randomtimer.pro` (non-consumable), `.pro.monthly` ($3.99/mo) and `.elite` ($29.99/yr, the annual SKU). The Pro one-time price (9.99) is a placeholder, only used locally.

Nothing in this PR is wired into the Xcode project, so app behavior and builds are unchanged.

## Phase 2 (needs Xcode on a Mac, not done here)

1. Add the `.storekit` file to the `RandomTimer` scheme: Edit Scheme, Run, Options, StoreKit Configuration. (Apple: [Setting up StoreKit testing in Xcode](https://developer.apple.com/documentation/xcode/setting-up-storekit-testing-in-xcode)). Use `SKTestSession` ([docs](https://developer.apple.com/documentation/storekittest/sktestsession)) in the UI test target to reset transactions per test and to buy with `buyProduct(identifier:)` without a purchase sheet.
2. Add `PaywallPurchaseUITests.swift` (needs adding to `project.pbxproj`):
   - open paywall, assert plans and prices from the StoreKit catalog show (catches the "products EMPTY" state);
   - buy Pro with `SKTestSession`, assert Pro locks disappear;
   - relaunch, assert entitlement persists;
   - clear transactions, tap Restore, assert no crash and a sensible message;
   - failure cases: `failTransactionsEnabled`, `.userCancelled`, deferred (Ask to Buy).
3. Flip the workflow to run on `pull_request` and mark it a required check in branch protection. In a public repo standard macOS runners are free ([GitHub billing](https://docs.github.com/en/actions/concepts/billing-and-usage)). Expect 15-25 min per run, so keep `concurrency` cancel-in-progress.
4. Stop skipping `RandomTimerUITests` in `ci.yml` once they are stable on the CI simulator, or move them into this workflow.
5. Re-enable `ci.yml` and `device-tests.yml` only after the above passes. Keep release workflows (`ios-submit-review.yml` etc.) disabled; make them depend on the L4 check.
6. Make crash detection stronger: `DeepLinkRouter` already supports paywall deep links, so `xcrun simctl openurl` can drive the paywall directly, then assert the process is still alive.

## Known limits

- The simulator cannot prove Apple's real sandbox purchase. L5 stays manual (sandbox tester on a TestFlight build).
- The new workflow and StoreKit file were not run here (no Mac). First run is a dispatch from the PR branch; expect to tune selectors and timeouts.
- Maestro is installed from `get.maestro.mobile.dev` at run time, same as the existing device-tests script. Pin a version in phase 2.

## Sources

- https://developer.apple.com/documentation/xcode/setting-up-storekit-testing-in-xcode
- https://developer.apple.com/documentation/storekittest/sktestsession
- https://docs.github.com/en/actions/reference/runners/github-hosted-runners
- https://docs.maestro.dev/maestro-cloud/ci-cd-integration/github-actions
