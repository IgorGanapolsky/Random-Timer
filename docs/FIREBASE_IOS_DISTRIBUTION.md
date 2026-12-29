# iPhone test builds through Firebase

iPhone test builds don't need TestFlight. `.github/workflows/ios-firebase-distribution.yml` builds an ad hoc IPA and sends it through Firebase App Distribution.

| Item | Value |
|---|---|
| Firebase project | `random-timer-ios-2026` (the project in `GOOGLE_SERVICE_INFO_PLIST`), not the Android tester project |
| Upload account | the one in `FIREBASE_SERVICE_ACCOUNT_JSON`, with only `roles/firebaseappdistro.admin` on that project |
| Testers | the Firebase group `iphone-testers`, edited under App Distribution, Testers & Groups. Use the Google account that Safari on the iPhone is signed in with |
| Build numbers | 10000 + run number, so they can't be confused with TestFlight's |

## Send a build

Run the workflow by hand and pass the branch, tag or commit as `ref`. `check_only` checks the Apple and Firebase setup without building.

There is no approval step: this only reaches registered test devices, never a store.

## Good to know

- An ad hoc build installs only on devices registered with Apple. After registering a device, run the workflow again: it makes fresh profiles every time.
- The signing certificate is the existing App Store one, read-only. The workflow never creates or revokes a certificate.
- The logs are public. Don't print device IDs, tester addresses or Firebase's signed links, and never upload the IPA as an artifact, because it lists device IDs.
- To take the upload account's access away, remove it under IAM in `random-timer-ios-2026`.
