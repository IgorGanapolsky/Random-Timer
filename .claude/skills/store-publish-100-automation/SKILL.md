---
name: store-publish-100-automation
description: >-
  What is automatic and what waits in Random Timer store publishing. Use when the CEO asks
  for full automation, why publish is not automatic, AFTER_APPROVAL vs MANUAL,
  PENDING_DEVELOPER_RELEASE, or store-release-watcher.
---

# Store publish automation

## Release mandate

Igor, December 24, 2026, permanent: before anything is released to any store, the exact
build must be fully tested end to end on iPhone and Android, including payments, links,
and the store texts, screenshots and videos. Anything failed or untested holds the
release. A yes to a release does not skip the test.

So the work up to and after the release is automated, and the release itself is a
deliberate step.

| Stage | Automatic? | How |
|-------|------------|-----|
| Build and upload to testers | Yes | `native-release.yml`, TestFlight workflows |
| Mandate test and report | Agent work | Every item in the mandate, on the exact build |
| Submit for review | After the test passes and Igor says yes | `ios-submit-review.yml` with `build_number` = the tested build |
| App Review | No | Apple |
| Approved version goes public (iPhone) | No, `releaseType: MANUAL` | `ios-release-approved-version.yml` |
| Google Play production | After the test passes and Igor says yes | `play-promote-to-production.yml` with the tested `version_code` and `commit`, after both sign-offs. The Firebase one is recorded on that commit by `internal-distribution.yml`. `native-release.yml` builds a new bundle, so don't use it for a tested release |
| Store state reports | Yes, read-only | `store-release-watcher.yml` |
| Rejection | Mostly | Skill `store-rejection-auto-heal` |

## Required repo state

1. `asc_submit_for_review.py` sets `MANUAL` before it submits and stops if it can't. It only
   submits the build named with `--build-number`.
2. `store-release-watcher.yml` prefers versions in review over the develop version, and
   never changes a release type or releases a version.
3. `ios-release-approved-version.yml` is the only workflow that releases an approved
   version, and it only runs when started by hand.

`scripts/tests/test_store_publish_automation.py` checks these.

## Checklist

```
- [ ] The mandate's test passed on this exact build, and Igor has the report
- [ ] Igor said yes to this version and these stores
- [ ] The submitted build is the tested build
- [ ] releaseType reads MANUAL on the submitted version
- [ ] After approval: release on purpose, then check the public page
- [ ] Google Play: check the public page, not only the upload result
```

## Do not

- Treat `PENDING_DEVELOPER_RELEASE` as stuck. It is where an approved version waits.
- Ask Igor to click "Release This Version". Run the workflow once the conditions are met.
- Try to get past a sign-off. `skip_internal_signoff` stops the run, and the production sign-off has no skip option.
- Spend against the $20/mo cap for paid release tooling.

## Related skills

- `asc-after-approval-auto-release`: release type and the release step.
- `store-rejection-auto-heal`: rejection, fix, resubmit.
