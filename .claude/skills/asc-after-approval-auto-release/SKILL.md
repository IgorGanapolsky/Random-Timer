---
name: asc-after-approval-auto-release
description: >-
  How an approved Random Timer iPhone version goes public: App Store Connect releaseType
  MANUAL by default, and the deliberate release step. Use for releaseType, AFTER_APPROVAL
  vs MANUAL, appStoreVersionReleaseRequests, or when a version sits in
  PENDING_DEVELOPER_RELEASE after Apple approval.
---

# Releasing an approved iPhone version

The folder keeps its old name so that links to it still work. Automatic release after
approval is no longer the default.

App: `com.igorganapolsky.randomtimer`, ASC app id `6758355312`.

## Release mandate

Igor, December 24, 2026, permanent: before anything is released to any store, the exact
build must be fully tested end to end on iPhone and Android, including payments, links,
and the store texts, screenshots and videos. Anything failed or untested holds the
release. A yes to a release does not skip the test.

## Default: MANUAL

1. `asc_submit_for_review.py` sets `releaseType: MANUAL` right before it submits, reads it
   back, and does not submit if that fails. `ios-submit-review.yml` and
   `native-release.yml` both submit through it.
2. After Apple approves, the version waits in `PENDING_DEVELOPER_RELEASE`. That is the
   expected state, not a fault to repair.
3. `store-release-watcher.yml` only reports the state. It never changes the release type
   and never releases.

Hold a version that is already waiting for or in review (the command fails if App Store
Connect refuses the change):

```bash
python3 scripts/asc/asc_set_release_type.py --version <X.Y.Z> --release-type MANUAL --json
```

If it is refused, say so at once: the version can go live by itself on approval.

## Releasing

Release only when both are true:

- the mandate's test has passed on this exact build, and Igor has the report;
- Igor has said yes to releasing this version.

Then run `ios-release-approved-version.yml` with the version. It posts
`/v1/appStoreVersionReleaseRequests`. Do not ask Igor to click in App Store Connect.

Use `--release-type AFTER_APPROVAL` only when both conditions are already met before Apple
approves and Igor asked for automatic release of that version.

## Evidence

- Never say LIVE until the public store page or the App Store Connect state shows it.
- The public page can lag by hours. "Approved" and "released" are different facts.

## Don't

- Don't use the Fastfile lane `submit_review`: it still has `automatic_release: true`.
  The workflows don't call it.
- Don't add a schedule, a watcher step or a retry that releases a version.
- Don't watch only the develop version when an older version is still in review.
