# iOS Firebase App Distribution fallback

This manual fallback delivers a signed Ad Hoc IPA through Firebase App Distribution when TestFlight cannot be used. Neither workflow uploads to TestFlight or the App Store. Both run only when manually dispatched on `develop`, a `release/*` branch, or a `hotfix/*` branch, and both require the repository owner's approval of the `firebase-signoff` environment.

The workflows become available on the default branch after this change is merged.

## One-time provisioning

1. Choose the devices to register. The preferred option is to save a comma- or newline-separated list in the repository Actions secret `IOS_ADHOC_DEVICE_UDIDS`. Alternatively, enter the list in the provisioning workflow's `device_udids` input. This repository is public, so prefer the secret: workflow inputs should not be treated as secret storage. Never commit device identifiers.
2. New embedded targets, such as an Apple Watch app or its widget, must already have their App ID and required capabilities registered in Apple Developer. The workflows discover all signed application and extension targets from `native-ios/RandomTimer.xcodeproj`.
3. In GitHub Actions, open **iOS Ad Hoc Provisioning**, select `develop`, and run it. Approve the `firebase-signoff` deployment if you intend to provision the devices.
4. Check that the run succeeds. It stores Ad Hoc profiles under `profiles/adhoc` in the private `IgorGanapolsky/random-timer-certificates` repository.

Provisioning reuses the existing distribution certificate. It stops if that certificate is missing, and it does not revoke certificates or change App Store profiles. Existing registered devices are left unchanged. Do not use **iOS Cert Regen** for this setup; that workflow revokes and recreates certificates.

Rerun provisioning after adding a device or an embedded target, or when Ad Hoc profiles expire. Set `refresh_profiles` to force regeneration of Ad Hoc profiles only.

## Distribute a build

1. Open **iOS Firebase Ad Hoc Distribution**, select `develop`, and run it.
2. Optionally specify `build_number`. By default the build number is greater than the project version and, when available, the latest App Store Connect build.
3. Approve the `firebase-signoff` deployment.
4. Install the release from the Firebase App Distribution invitation on a registered device. If iOS asks to trust the developer certificate, follow the instructions shown by the Firebase app.

The distribution lane fetches profiles with read-only Fastlane match and fails if any target is missing a valid Ad Hoc profile. Before uploading, it verifies every embedded profile in the IPA. The IPA is not uploaded as a GitHub Actions artifact because Ad Hoc profiles contain device identifiers.

## Credentials

Distribution reuses existing repository secrets:

- `GOOGLE_SERVICE_INFO_PLIST`: supplies the iOS Firebase app ID in `GOOGLE_APP_ID`.
- `FIREBASE_SERVICE_ACCOUNT_JSON`: authenticates the Firebase upload. The service account needs permission to distribute Firebase App Distribution releases.
- `FIREBASE_INTERNAL_GROUPS` variable, `FIREBASE_INTERNAL_TESTERS` variable or secret, and `FIREBASE_REQUIRED_TESTER_EMAIL`: determine recipients. If none are set, the `internal-testers` group is used.
- `APPSTORE_KEY_ID`, `APPSTORE_ISSUER_ID`, `APPSTORE_PRIVATE_KEY`, and `APPLE_TEAM_ID`: App Store Connect access.
- `MATCH_GIT_URL`, `MATCH_PASSWORD`, `MATCH_GIT_BASIC_AUTHORIZATION`, and `ADMIN_TOKEN`: access to the private match repository.

## Tests

```sh
python3 -m pytest scripts/tests/test_ios_firebase_adhoc.py -q
```
