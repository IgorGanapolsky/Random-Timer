# Test on iPhone and Apple Watch with Firebase

Use **Internal Distribution** for tester builds. It defaults to Firebase on iOS and Android. Each platform runs independently. Store validation stays available through the [release targets](RELEASE.md#internal-testing).

## Check readiness

Run **iOS Firebase Ad Hoc Distribution** directly to check access without building or notifying anyone. Use develop, release/* or hotfix/*. The check allows a first build in a readable, empty iOS project. HTTP 403 means the release list was denied. Confirm the configured service account has App Distribution access to the project selected by the iOS plist. Avoid changing Android credentials to fix an iOS denial.

**Timer delivery health** runs two independent checks daily at 13:23 UTC on develop. The Firebase job reads the latest version and build for each platform. The Watch job checks the embedded target, companion ID, HealthKit and active Apple ad hoc profiles. The Watch job reports missing support until the companion is included on develop. An empty app has no release to verify. Both jobs use read-only requests. Neither job can establish whether a particular tester installed a build.

## Set up devices

1. Keep the approved device list in the private IOS_ADHOC_DEVICE_UDIDS repository secret. Never use a workflow input, public log, ticket or commit for device identifiers.
2. Confirm the iOS app and widget identifiers are registered. When the Watch is embedded, also confirm the .watchkitapp identifier is registered with HealthKit. Check the intended iPhone and Watch are each eligible.
3. Only for an explicitly authorized change, run **iOS Ad Hoc Provisioning** on an allowed branch. The protected firebase-signoff environment requires human approval. Verify the private match repository contains the ad hoc profiles and that the distribution certificate was reused. Refresh profiles only when needed. Never use certificate regeneration to repair missing profiles.

## Deliver an approved build

1. Select **Internal Distribution**, choose an allowed branch and leave the optional ref blank. Choose firebase for both phones, ios_firebase for iOS alone or android_firebase for Android alone.
2. Verify the expected commit. On iOS a successful preflight is required before the protected signing job. Each distribution needs its own human approval. The build number is 10000 plus the Internal Distribution run number. The iOS build uses read-only match.
3. Check the IPA contains the app, widget and all signed targets discovered in the project. The iPhone and widget must cover the same devices. A Watch and its extensions use their own set. Version, build, signing team, companion and HealthKit must agree. The IPA stays on the ephemeral runner.
4. Verify the Firebase response matches the exact app, version and build before granting tester access. Check the recorded commit in release notes. Before retrying a partially completed request, inspect the existing release to avoid duplicate invitations.
5. Verify physical installation and launch independently. Test a short drill and an immediate restart on the Watch. Confirm fresh settings arrive after reconnecting the phone. Keep hardware results distinct from simulator checks.

## Configuration

- GOOGLE_SERVICE_INFO_PLIST selects the iOS Firebase app. FIREBASE_IOS_SERVICE_ACCOUNT_JSON can provide a separate iOS credential. Otherwise the workflow uses FIREBASE_SERVICE_ACCOUNT_JSON. Only the explicitly configured FIREBASE_REQUIRED_TESTER_EMAIL addresses are passed to iOS distribution.
- APPSTORE_KEY_ID, APPSTORE_ISSUER_ID, APPSTORE_PRIVATE_KEY and APPLE_TEAM_ID select the Apple team. MATCH_GIT_URL, MATCH_PASSWORD and MATCH_GIT_BASIC_AUTHORIZATION provide access to its private signing repository.
- Keep tester addresses, accounts, profiles, device lists and signed download links out of public logs.

Run the offline tests with the following command.

~~~sh
python3 -m pytest -q scripts/tests/test_firebase_first.py scripts/tests/test_timer_delivery_health.py scripts/tests/test_ios_firebase_adhoc.py
~~~
