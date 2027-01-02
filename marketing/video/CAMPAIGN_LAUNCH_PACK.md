# Random Tactical Timer — Viral Video & Explainer Launch Pack

All video masters are rendered locally at **$0.00** using `scripts/build_viral_videos.py` (real shipped Obsidian + Crimson iOS/Android/Apple Watch UI, real in-app alarms `buzzer.mp3` & `bell.mp3`, real Pro AI Coach voice callouts, and `gemini-3.8-flash-tts` narration) and designed for direct remixing in **Google Vids (Veo / Reimagine)**, **Kling AI**, and **Invideo**.

## 1. Rendered Masters (`~/Downloads/RandomTimer-Viral-Videos/`)

| Asset | Format | Target Channel | Core Hook |
| :--- | :--- | :--- | :--- |
| `00_youtube_explainer_1080p.mp4` | 1920×1080 (16:9) | YouTube main video + Google Vids base + Landing Page (720p web copy at `marketing/site/assets/explainer-16x9.mp4`) | *"Fixed round timers train rhythm. Real fights don't."* |
| `01_short_reaction_test_9x16.mp4` | 1080×1920 (9:16) | YouTube Shorts / TikTok / Instagram Reels | *"Don't blink. When the buzzer fires, throw a 1-2 combo."* (Interactive reflex test + comment bait) |
| `02_short_zero_ads_vs_subs_9x16.mp4` | 1080×1920 (9:16) | YouTube Shorts / TikTok / Instagram Reels | *"Why does a boxing timer want \$10/mo AND still show you ads?"* (Attacks #1 competitor review pain point) |
| `03_short_sparring_drill_9x16.mp4` | 1080×1920 (9:16) | YouTube Shorts / TikTok / Instagram Reels | *"Your sparring partner reads you because you train on a predictable clock."* (3-step saveable drill) |

## 2. Copy-Paste Platform Launch Copy (Honest Shipped Claims Only)

### A. YouTube Main Explainer (`00_youtube_explainer_1080p.mp4`)
- **Title:** `Random Tactical Timer — Train Reaction, Not Rhythm (iOS, Apple Watch & Android)`
- **Description:**
  > Fixed round clocks teach your brain to pace the bell. Real sparring, heavy bag work, BJJ scrambles, and HIIT don't wait for a 3:00 countdown.
  >
  > Random Tactical Timer hides the countdown and fires a loud alarm or AI coach voice callout at an unpredictable moment inside your chosen window (5s–30s free, up to 60 minutes with optional Pro).
  >
  > - Free on App Store (iPhone + Apple Watch): https://apps.apple.com/us/app/random-tactical-timer/id6758355312
  > - Free on Google Play (Android): https://play.google.com/store/apps/details?id=com.iganapolsky.randomtimer&referrer=utm_source%3Dyoutube%26utm_medium%3Dvideo%26utm_campaign%3Dexplainer
  > - Try in your browser right now: https://igorganapolsky.github.io/Random-Timer/
  > - Open-source repo: https://github.com/IgorGanapolsky/Random-Timer
  >
  > Zero ads. No account needed. Works on your lock screen and Apple Watch.
- **Tags:** `random timer, boxing reaction timer, mma sparring timer, bjj timer, hiit random interval timer, shadowboxing drills, apple watch boxing timer`

### B. Short #1 — Interactive Reflex Test (`01_short_reaction_test_9x16.mp4`)
- **YouTube Shorts / TikTok / IG Reels Caption:**
  `Test your fight reflexes right now 🥊 Wait for the random buzzer — did you flinch or fire clean? Comment FAST or SLOW 👇 Free on iOS, Apple Watch & Android (zero ads) — link in bio. #boxingdrills #mmadrills #reactiontraining #shadowboxing #bjj #hiit`
- **Pinned Comment:** `Try the random timer in your browser (or grab the free iOS/Android app): https://igorganapolsky.github.io/Random-Timer/`

### C. Short #2 — Zero Ads vs \$9.99/mo Subscriptions (`02_short_zero_ads_vs_subs_9x16.mp4`)
- **Caption:**
  `Stop renting a stopwatch for $9.99/mo + popup ads 💀 Random Tactical Timer is free with zero ads, lock-screen alerts, Apple Watch wrist haptics, and an optional one-time Pro upgrade. Link in bio. #boxingtraining #mmatraining #bjjtraining #fitnesstech #workouttimer`
- **Pinned Comment:** `Free forever with zero ads (iOS + Android): https://igorganapolsky.github.io/Random-Timer/`

### D. Short #3 — 1 Drill To Fix Slow Sparring Reactions (`03_short_sparring_drill_9x16.mp4`)
- **Caption:**
  `Save this 3-step bag drill for your next session 🔥 Set a 5–20s random window, flip Loop Mode ON, and explode every time the unpredictable buzzer or voice cue hits. Free app link in bio. #boxing #mma #muaythai #sparringdrills #reactiontime`

## 3. Google Vids (AI Ultra `$0`) + Kling AI (6 Credits) Hybrid Upgrade Workflow

1. **Google Vids (`https://docs.google.com/videos/d/1dVqYKzVAfJlh6Ukjes7d0dzFjC_CC-qPGsWO2DD_rL4/edit`):**
   - Click **Assets → Upload** (or **Google Drive**) and drop `00_youtube_explainer_1080p.mp4` into Scene 2–5.
   - Insert a **4-second Veo AI Video Cold Open** in Scene 1 using **AI Video**:
     > *Prompt:* `Cinematic dark gym shot, boxer wrapping hands under moody overhead light in obsidian shadows with subtle red rim lighting, suddenly snaps into an explosive jab-cross on a heavy bag, high contrast 24fps athletic commercial aesthetic, zero text overlay.`
   - Use **Reimagine your video** to test 3 visual color-grade / lighting variants for YouTube A/B thumbnail & hook testing.
2. **Kling AI (Conserve 6 Remaining Credits — Cold-Open Hooks Only):**
   - Spend at most **1 draft clip** per top-performing Short on a 5-second realistic combat-sports cold open (`480p Draft` first → `1080p` only for winning hook), then splice onto our `$0` deterministic app UI showcase using FFmpeg.
3. **Apify Viral Hook Mining (`scripts/apify_viral_intel.py`, `$5/mo` Free Credits):**
   - Weekly command:
     `python3 scripts/apify_viral_intel.py tiktok-hooks --max-items 15 --max-usd 0.10`
     `python3 scripts/apify_viral_intel.py youtube-shorts --max-items 15 --max-usd 0.10`
     `python3 scripts/apify_viral_intel.py gym-leads --location "Broward County, Florida, USA" --max-items 10 --max-usd 0.10`
   - Feeds proven winning hooks directly into the next batch of Shorts without guessing.
