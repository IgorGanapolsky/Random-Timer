---
name: rtt-firebase-delivery
description: Diagnose Random Tactical Timer iPhone and Android internal build delivery, verify Firebase App Distribution access or prepare a tester build. Use for missing installs, stale builds, distribution failures or a TestFlight outage.
---

# Check delivery for Random Tactical Timer

Start in the current IgorGanapolsky/Random-Timer checkout. Read AGENTS.md, docs/IOS_FIREBASE_ADHOC.md and the actual default-branch workflows. Check existing work and reuse its issue and branch ownership. A draft workflow may not be available yet.

1. Pin the requested revision and platform. Match the workflow run, source commit, app identifier, version and build. For an install failure locate the first missing step among access, signing, upload, assigned tester, download and launch. Distinguish a successful API call from a physical install. Never infer success from an invitation or a valid TestFlight build.
2. Start with the latest Timer delivery health jobs. Check each Firebase project separately. An iOS HTTP 403 means the caller could not access that endpoint. Verify the plist selects the intended iOS app and the uploader has App Distribution access there. An iOS-specific service account can be configured separately. Never repoint Android, print secret values, change IAM or retry a denied upload. Stop before signing when eligibility is uncertain.
3. For Firebase testing use the Internal Distribution target firebase, ios_firebase or android_firebase. Leave ref blank and choose an allowed branch. Direct iOS Firebase Ad Hoc Distribution checks readiness only. The separate store path uses ios, android_play, all or all_safe. Keep public release checks intact. For any Play Protect warning, stop installation and investigate the exact signed APK.
4. Run the focused tests for the affected paths. Resolve code or configuration defects in an owned draft and verify the new head. Never auto-approve firebase-signoff or testflight-signoff. Do not register devices, change profiles, start distribution, or send invitations on a diagnostic request. Before a separately authorized retry, check the exact existing release and avoid a duplicate send.
5. Record the evidence in the existing private issue and task board as required by AGENTS.md. Return only a changed outcome, the first real blocker or a decision required, with a run link. Omit device IDs, emails, profile contents and signed links.
