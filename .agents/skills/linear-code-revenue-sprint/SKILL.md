---
name: linear-code-revenue-sprint
description: Revenue-first engineering workflow for Linear Code (Cloud and Local Workbench) on IgorGanapolsky/Random-Timer — check live funnel bottlenecks, enforce iOS/Android parity, verify tests, and open linked PRs against develop at $0 extra spend.
---

# Linear Code Revenue Sprint (`IgorGanapolsky/Random-Timer`)

1. **Scope before editing:** Confirm the Linear issue (`AGENT-<n>` in `P-AGENT-36`), exact target files, acceptance tests, and explicit out-of-scope boundaries.
2. **Choose the right execution surface:**
   - Use **Local Workbench** (`$0` Linear AI credits) for Xcode/iOS/watchOS builds, Android Gradle/emulator suites, or large refactors.
   - Use **Cloud (`Linear Code`)** for tight Linux/Python/workflow/web tasks, contract tests, and branch rebases; shut down previews/terminals immediately when done.
3. **Verify against real tests before opening a PR:**
   - Python / workflow / parity changes: `uv run pytest scripts/tests/ -q`
   - Android changes: `cd native-android && ./gradlew testDebugUnitTest --no-daemon -PenableFirebasePlugins=false`
   - iOS changes: `xcodebuild test -project native-ios/RandomTimer.xcodeproj -scheme RandomTimer ...`
4. **PR hygiene:** Target `develop`, include `AGENT-<n>` in the PR title, follow root `REVIEW.md`, never commit secrets or `[skip ci]`, and post exact SHA + test counts back to Linear.
