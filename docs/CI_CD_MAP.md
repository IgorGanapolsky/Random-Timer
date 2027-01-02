# Random Tactical Timer — Canonical CI/CD, Phone Delivery & E2E Map

This is the single-page operational contract for `IgorGanapolsky/Random-Timer`.

## 1. Phone Builds (How Igor Receives Test Builds)

| Platform | Channel | Trigger | Workflow |
| --- | --- | --- | --- |
| **iPhone** | **Firebase App Distribution (Ad Hoc)** | **Automatic** on push to `develop` touching `native-ios/**`, `content/pro_audio/**`, or `distribution/ios-firebase/**` (also manual `workflow_dispatch`) | `.github/workflows/ios-firebase-distribution.yml` |
| **iPhone** | **TestFlight (Xcode Cloud)** | **Automatic** on push to `develop` touching `native-ios/**` or `content/pro_audio/**`; PR slash-command `/testflight` or `/ship-iphone`; daily 8:00 AM ET watchdog | `.github/workflows/xcode-cloud-testflight.yml`, `testflight-pr-command.yml`, `testflight-health-routine.yml` |
| **Android** | **Google Play Internal Track** | **Automatic** on every push to `develop` or `main` (zero approval wait) | `.github/workflows/internal-distribution.yml` (`target=all_safe` on `develop` push) |
| **Android** | **Firebase App Distribution (APK)** | Automatic on `main` push (gated by `firebase-signoff`) or manual `workflow_dispatch` (`target=android_firebase` or `target=all`) | `.github/workflows/internal-distribution.yml` |

## 2. Public Store Releases (App Store & Google Play Production)

Public store releases **never** run automatically on `develop` or `main` pushes:

1. Cut a `release/vX.Y.Z` branch from `develop` (`enforce-develop-to-main.yml` enforces `release/*` → `main`).
2. Confirm `internal-signoff/testflight` and/or `internal-signoff/firebase` commit statuses exist on the exact release SHA (`scripts/internal_signoff_gate.py`).
3. Manually dispatch **Native App Release** (`.github/workflows/native-release.yml`) and approve the `production-signoff` GitHub environment gate:
   - Runs full Android 8-class emulator instrumentation (`scripts/device-tests/ci-connected-all.sh`).
   - Uploads Android AAB to Google Play `production` (`scripts/play_publish.py`).
   - Uploads iOS IPA to App Store Connect, verifies both stores, optionally submits App Review (`submit_review=true` + explicit `ios_build_number`), tags `vX.Y.Z`, creates the GitHub Release, and opens a version-bump PR to `develop`.
4. **Store Release Watcher** (`.github/workflows/store-release-watcher.yml`) polls App Store Connect and Google Play every 6 hours to verify public storefront propagation.

## 3. Automated E2E Testing (Both Platforms)

| Platform | PR Gate | What It Runs |
| --- | --- | --- |
| **iOS** | `.github/workflows/ios-e2e-regression.yml` (active, `macos-15` simulator) | Unit tests + **8 Maestro E2E flows** (`ios-smoke-test`, paywall open/sticky CTA, Pro locks, sound arsenal, custom vs settings, rounds persistence, rest between rounds) |
| **Apple Watch** | `.github/workflows/watch-app.yml` (active, `macos-15` `watchOS-11` simulator) | `xcodebuild test -scheme RandomTimerWatch` UI tests + screenshot evidence upload |
| **Android** | `.github/workflows/android-e2e-regression.yml` + `.github/workflows/device-tests.yml` (active, `ubuntu-latest` API 30 KVM emulator) | **All 8 `connectedDebugAndroidTest` Compose/Service/Notification classes** (`ci-connected-all.sh`) + **Maestro** `.maestro/ci-smoke-emulator.yaml` (`ci-maestro.sh`) |
| **Web + Repo Guards** | `.github/workflows/ci.yml` (active) | Android unit tests, iOS build check, Architecture Lint, Python workflow/script tests, Playwright web E2E, Gitleaks security scan |
