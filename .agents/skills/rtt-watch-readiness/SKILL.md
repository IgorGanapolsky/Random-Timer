---
name: rtt-watch-readiness
description: Verify the Random Tactical Timer Apple Watch companion, watchOS signing, paired installation, wrist cues and iPhone settings sync. Use for Watch regressions or a Watch missing from an iPhone test build.
---

# Verify the Timer companion

Use the existing companion and its current integration branch. Read AGENTS.md and compare open pull requests at their current commits. Avoid starting a second Watch app.

- Inspect the Watch job in Timer delivery health. Check both build configurations, Embed Watch Content, WKCompanionAppBundleIdentifier, and the HealthKit capability. A phone-only release can pass its own checks while Watch support remains absent.
- Check the signing team, app, widget and Watch identifiers, profile expiration, and matching version and build. Compare the iPhone and widget device sets with each other. Check Watch eligibility separately. Never expose device identifiers, profiles, private URLs or health records. Use read-only checks. Escalate an actual Apple account or device enrollment requirement before distribution.
- Run the repository tests for iOS ad hoc delivery and Timer delivery health. Inspect the Watch simulator and iOS jobs for the same revision. An unsigned archive proves compilation only.
- On a paired test device when available and authorized, verify the matching build opens on both devices. Exercise a short drill, pause, resume, cancel, immediate restart and repeat. Verify a delayed notification cannot cancel the replacement cue, a second Siri start leaves an active drill intact, and reconnecting syncs fresh iPhone settings without overwriting local changes with a stale update. Test the alert fallback with existing permissions. Do not change Health permissions or save a real workout without consent.
- Record simulator, signed build, install, physical haptics, Siri and reconnect results separately. Report missing evidence plainly. Use the existing private tracking issue and project board for updates. Do not publish a release, post public logs or approve a deployment.
