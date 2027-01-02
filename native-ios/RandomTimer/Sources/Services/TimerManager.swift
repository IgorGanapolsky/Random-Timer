import Foundation
import Combine
import os

/// Main timer management class using Swift 6 concurrency
@MainActor
final class TimerManager: ObservableObject { // swiftlint:disable:this no_observable_object

    // MARK: - Published State

    @Published private(set) var config: TimerConfig = .default
    @Published private(set) var timerState: TimerState?
    @Published private(set) var isAlarmSilenced: Bool = false
    @Published private(set) var qualifiedTrainingPaywallPending = false

    // MARK: - Private Properties

    private var timerTask: Task<Void, Never>?
    nonisolated private let storageService: TimerStorage
    private let notificationService: TimerNotificationHandling
    private let liveActivityService: TimerLiveActivityHandling
    private let backgroundVoiceKeepAliveService: BackgroundVoiceKeepAliveHandling
    private let proManager: ProManager
    private var isAppBackgrounded = false
    /// Saved Pro settings that wait for the App Store to confirm Pro, which takes a moment after every launch.
    private var heldBackConfig: TimerConfig?
    private var entitlementObserver: AnyCancellable?

    func consumeQualifiedTrainingPaywallPending() {
        qualifiedTrainingPaywallPending = false
    }

    private func recordTrainingSessionCompleted() {
        TrainingStatsService.shared.recordSession()
        let completedCount = TrainingStatsService.shared.totalSessions
        if QualifiedTrainingPaywallPolicy.shouldPresent(
            completedSessionCount: completedCount,
            isPro: ProManager.shared.isPro,
            alreadyPresented: QualifiedTrainingPaywallStore.hasPresented()
        ) {
            qualifiedTrainingPaywallPending = true
        }
        // Zero-cost Apple Intelligence tip (on-device / future PCC) to drive another rep.
        let lastDuration = timerState.map { Int($0.targetDuration.rounded()) }
        AppleIntelligenceCoachService.shared.refreshTipAfterSession(
            lastDurationSeconds: lastDuration
        )
    }

    // MARK: - Initialization

    init(
        storageService: TimerStorage = StorageService(),
        notificationService: TimerNotificationHandling = NotificationService(),
        liveActivityService: TimerLiveActivityHandling = LiveActivityService(),
        backgroundVoiceKeepAliveService: BackgroundVoiceKeepAliveHandling = BackgroundVoiceKeepAliveService.shared,
        proManager: ProManager = .shared
    ) {
        self.storageService = storageService
        self.notificationService = notificationService
        self.liveActivityService = liveActivityService
        self.backgroundVoiceKeepAliveService = backgroundVoiceKeepAliveService
        self.proManager = proManager

        // Load config synchronously from storage to avoid UI flicker.
        // Clamp to current Pro entitlement so expired Pro users don't retain Pro-only values.
        let rawConfig = storageService.loadConfigSync() ?? .default
        let allowedConfig = rawConfig.clamped(isPro: proManager.isPro)
        self.config = allowedConfig
        if allowedConfig != rawConfig {
            heldBackConfig = rawConfig
            entitlementObserver = proManager.$entitlementLevel.sink { [weak self] level in
                self?.restoreHeldBackConfig(isPro: level.isPro)
            }
        }

        // Wire Bluetooth/CarPlay media button and notification action callbacks.
        // Media button behavior must match timer-circle tap (silence + stay on timer screen).
        if let notificationService = notificationService as? NotificationService {
            notificationService.onMediaButtonSilence = { [weak self] in
                Task { @MainActor in
                    self?.silenceAlarm()
                }
            }
            notificationService.onNotificationStop = { [weak self] in
                Task { @MainActor in
                    await self?.dismissAlarm()
                }
            }
            notificationService.onNotificationSilence = { [weak self] in
                Task { @MainActor in
                    self?.silenceAlarm()
                }
            }
            notificationService.alarmVolumePolicyState = { [weak self] in
                guard let self else { return (nil, false) }
                return (self.timerState?.status, self.isAlarmSilenced)
            }
        }

        // Stop any alarm/vibration that might still be playing from a previous session
        notificationService.stopAlarmSound()
        notificationService.stopVibration()

        // Check synchronously if there's a stale alarm/complete state and clear it
        // This prevents showing the alarm screen when reopening after force close
        if let savedState = storageService.loadTimerStateSync() {
            if savedState.status == .alarm || savedState.status == .complete {
                storageService.clearTimerStateSync()
                // timerState stays nil - go to home screen
            } else {
                // There's an active timer - restore it async
                Task {
                    await endAllLiveActivities()
                    await restoreActiveTimer()
                }
            }
        }

        Task {
            // End any stale Live Activities from previous sessions
            await endAllLiveActivities()
        }
    }

    // MARK: - Public Methods

    private static let activationRangeNudgeAppliedKey = "activation_first_run_range_nudge_applied"

    /// Migrates legacy 30–120s to 5–30s once (free range), independent of any completion milestone.
    func applyLegacyActivationRangePresetIfNeeded() {
        if UserDefaults.standard.bool(forKey: Self.activationRangeNudgeAppliedKey) { return }
        guard let next = config.applyingLegacyActivationRangePresetIfEligible() else {
            return
        }
        updateConfig(next)
        UserDefaults.standard.set(true, forKey: Self.activationRangeNudgeAppliedKey)
    }

    func updateConfig(_ newConfig: TimerConfig) {
        let previousConfig = config
        config = newConfig
        // The user's newest choice wins over what was saved last time.
        heldBackConfig = nil

        // A range the user picks is final: the one-time move away from the old 30-120s default
        // must not undo it.
        if newConfig.minSeconds != previousConfig.minSeconds || newConfig.maxSeconds != previousConfig.maxSeconds {
            UserDefaults.standard.set(true, forKey: Self.activationRangeNudgeAppliedKey)
        }

        // Sync config into running timer state so alarmTick sees the change
        if var state = timerState {
            state.config = newConfig
            timerState = state
            let voiceSettingsChanged = newConfig.voiceEnabled != previousConfig.voiceEnabled
                || newConfig.voiceGender != previousConfig.voiceGender
            if voiceSettingsChanged, !state.isResting, [.running, .warning, .danger].contains(state.status) {
                if !newConfig.voiceEnabled {
                    notificationService.cancelVoiceCalloutNotifications()
                }
                let updatedState = state
                Task {
                    await scheduleBackgroundVoiceNotificationsIfNeeded(for: updatedState)
                }
            }
        }

        trackSettingsChanges(from: previousConfig, to: newConfig)
        updateBackgroundVoiceKeepAliveIfNeeded()

        Task {
            await storageService.saveConfig(newConfig)
        }
    }

    private func trackSettingsChanges(from oldConfig: TimerConfig, to newConfig: TimerConfig) {
        let baseProperties: [String: Any] = [
            AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
        ]

        func emit(_ name: String, previousValue: Any, newValue: Any) {
            guard String(describing: previousValue) != String(describing: newValue) else { return }
            AnalyticsService.shared.track(AnalyticsEvents.settingsChanged, properties: baseProperties.merging([
                AnalyticsProperties.settingName: name,
                AnalyticsProperties.previousValue: previousValue,
                AnalyticsProperties.settingValue: newValue,
            ]) { _, new in new })
        }

        emit("min_seconds", previousValue: oldConfig.minSeconds, newValue: newConfig.minSeconds)
        emit("max_seconds", previousValue: oldConfig.maxSeconds, newValue: newConfig.maxSeconds)
        emit("alarm_duration", previousValue: oldConfig.alarmDuration, newValue: newConfig.alarmDuration)
        emit("repeat_enabled", previousValue: oldConfig.repeatEnabled, newValue: newConfig.repeatEnabled)
        emit("sound_type", previousValue: oldConfig.soundType.rawValue, newValue: newConfig.soundType.rawValue)
        emit("volume", previousValue: oldConfig.volume, newValue: newConfig.volume)
        emit("vibration_enabled", previousValue: oldConfig.vibrationEnabled, newValue: newConfig.vibrationEnabled)
        emit("use_extended_range", previousValue: oldConfig.useExtendedRange, newValue: newConfig.useExtendedRange)
        emit("voice_callouts_enabled", previousValue: oldConfig.voiceEnabled, newValue: newConfig.voiceEnabled)
        emit("voice_gender", previousValue: oldConfig.voiceGender.rawValue, newValue: newConfig.voiceGender.rawValue)
        emit("repeat_rounds", previousValue: oldConfig.repeatRounds, newValue: newConfig.repeatRounds)
        emit("rest_seconds", previousValue: oldConfig.restSeconds, newValue: newConfig.restSeconds)
    }

    func startTimer(roundCount: Int = 1) async {
        // Reset silence flag for new timer
        isAlarmSilenced = false

        // Reset voice callout session for fresh chaos drill timing
        AIVoiceCalloutService.shared.resetSession()

        // Stop any preview sound
        notificationService.stopPreview()

        // Generate random duration
        let randomDuration = generateRandomDuration(
            min: config.minDuration,
            max: config.maxDuration
        )

        let state = TimerState(
            config: config,
            targetDuration: randomDuration,
            roundCount: roundCount
        )

        timerState = state
        beginVoiceSessionIfNeeded(for: state)
        updateBackgroundVoiceKeepAliveIfNeeded()

        AnalyticsService.shared.track(AnalyticsEvents.timerStarted, properties: [
            "min_duration": config.minDuration,
            "max_duration": config.maxDuration,
            "target_duration": randomDuration,
            AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
        ])
        AnalyticsService.shared.trackFirstTimerConfiguredIfNeeded()

        // Save state for recovery
        await storageService.saveTimerState(state)

        // Count down before asking for permission: the first timer must not wait for the answer.
        startCountdown()

        // Start Live Activity
        await startLiveActivity(state: state)

        await notificationService.requestNotificationPermission()
        // The timer may have gone off, been paused or been stopped while the question was open.
        guard let current = timerState, current.startedAt == state.startedAt,
              ![.alarm, .complete, .paused].contains(current.status) else { return }

        // Schedule notification with the configured alarm sound
        await notificationService.scheduleAlarmNotification(at: state.endDate, soundType: state.config.soundType)
        await scheduleBackgroundVoiceNotificationsIfNeeded(for: current)
    }

    private func beginVoiceSessionIfNeeded(for state: TimerState) {
        guard ProManager.shared.isPro, state.config.voiceEnabled else { return }
        AIVoiceCalloutService.shared.beginSession(
            totalDurationSeconds: Int(state.targetDuration),
            gender: state.config.voiceGender
        )
    }

    func cancelTimer() async {
        AnalyticsService.shared.track(AnalyticsEvents.timerStopped)
        if let state = timerState, state.status != .alarm, state.status != .complete, !state.isResting {
            AnalyticsService.shared.track(AnalyticsEvents.timerAbandoned, properties: [
                "target_duration": state.targetDuration,
                "remaining_duration": state.remainingDuration,
                "status": state.status.rawValue,
                AnalyticsProperties.abandonReason: AnalyticsValues.abandonReasonUserCancelled,
                AnalyticsProperties.abandonSource: AnalyticsValues.abandonSourceTimerControls,
            ])
        }
        stopCountdown()
        AIVoiceCalloutService.shared.resetSession()
        timerState = nil
        updateBackgroundVoiceKeepAliveIfNeeded()

        await storageService.clearTimerState()
        await endLiveActivity()
        await notificationService.cancelPendingNotifications()
    }

    func dismissAlarm() async {
        // Calculate alarm response time (seconds between alarm_triggered and dismissed)
        var dismissProperties: [String: Any] = [:]
        if let alarmStart = timerState?.alarmStartedAt {
            let responseTime = Date().timeIntervalSince(alarmStart)
            dismissProperties[AnalyticsProperties.alarmResponseTime] = round(responseTime * 10) / 10
        }
        AnalyticsService.shared.track(AnalyticsEvents.alarmDismissed, properties: dismissProperties)
        // Track completion — user heard the alarm and acknowledged it
        if let state = timerState, state.status == .alarm {
            StoreReviewManager.shared.recordCompletion()
            recordTrainingSessionCompleted()
            AnalyticsService.shared.track(AnalyticsEvents.timerCompleted, properties: [
                "target_duration": state.targetDuration,
                "source": "alarm_dismissed",
                AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
            ])
            AnalyticsService.shared.trackFirstTimerCompletedIfNeeded()
        }
        notificationService.stopAlarmSound()
        notificationService.stopVibration()
        // Schedule re-engagement reminders before clearing timer state
        notificationService.scheduleReengagementReminder()
        await cancelTimer()
    }

    /// Stops sound and vibration but keeps alarm state and countdown active
    func silenceAlarm() {
        notificationService.silenceAlarm()
        if timerState?.status == .alarm {
            isAlarmSilenced = true
        }
    }

    func pauseTimer() {
        guard var state = timerState, state.status != .paused else { return }
        AnalyticsService.shared.track(AnalyticsEvents.timerPaused)
        stopCountdown()
        state.status = .paused
        timerState = state
        Task { [state] in
            // Not if the timer was stopped or resumed before this ran: that would bring it back.
            if timerState == state {
                await storageService.saveTimerState(state)
            }
            await notificationService.cancelPendingNotifications()
        }
        updateBackgroundVoiceKeepAliveIfNeeded()
    }

    func resumeTimer() {
        guard var state = timerState, state.status == .paused else { return }
        AnalyticsService.shared.track(AnalyticsEvents.timerResumed)
        // Move the start forward by the paused time. handleForeground() and restoreActiveTimer()
        // work out the time left from startedAt, so a stale start would fire the alarm early.
        state.startedAt = Date().addingTimeInterval(state.remainingDuration - state.targetDuration)
        state.status = TimerStatus.from(
            remainingSeconds: state.remainingDuration,
            currentStatus: .running
        )
        timerState = state
        updateBackgroundVoiceKeepAliveIfNeeded()
        Task {
            await storageService.saveTimerState(state)
            await scheduleEndNotification(for: state)
            await scheduleBackgroundVoiceNotificationsIfNeeded(for: state)
        }
        startCountdown()
    }

    /// Goes on with a loop after a round's alarm: first the rest, if there is one, then the next round.
    private func continueLoop(alarmEndedAt: Date) async {
        let currentRound = timerState?.roundCount ?? 1
        let roundDuration = timerState?.targetDuration ?? 0

        AnalyticsService.shared.track(AnalyticsEvents.loopRoundCompleted, properties: [
            AnalyticsProperties.roundNumber: currentRound,
            AnalyticsProperties.roundDurationSeconds: roundDuration,
        ])

        notificationService.stopAlarmSound()

        // The rest may have passed, in part or in full, while the app was in the background.
        let restDuration = TimeInterval(timerState?.config.restSeconds ?? 0)
        let restLeft = restDuration - Date().timeIntervalSince(alarmEndedAt)
        if restDuration > 0, restLeft > 0 {
            await startRest(duration: restDuration, startedAt: alarmEndedAt, remaining: restLeft)
        } else {
            await startNextRound()
        }
    }

    private func startRest(duration: TimeInterval, startedAt: Date, remaining: TimeInterval) async {
        guard let round = timerState else { return }
        stopCountdown()
        isAlarmSilenced = false
        AIVoiceCalloutService.shared.resetSession()
        let rest = TimerState(
            config: round.config,
            targetDuration: duration,
            startedAt: startedAt,
            remainingDuration: remaining,
            roundCount: round.roundCount,
            isResting: true
        )
        timerState = rest
        startCountdown()
        await storageService.saveTimerState(rest)
        await scheduleEndNotification(for: rest)
    }

    /// Starts the loop's next round with a new random duration, at the end of a rest or when it is skipped.
    func startNextRound() async {
        guard let previous = timerState else { return }
        stopCountdown()
        notificationService.clearNotificationTapFlag()
        await endLiveActivity()
        await notificationService.cancelPendingNotifications()
        // Not if the timer was stopped in the meantime.
        guard timerState != nil else { return }
        if previous.isResting, !isAppBackgrounded { playRoundStartSignal(config: previous.config) }
        await startTimer(roundCount: previous.roundCount + 1)
    }

    /// Sounds a short start signal, because nobody looks at the phone while resting.
    private func playRoundStartSignal(config: TimerConfig) {
        if config.volume > 0 {
            notificationService.playAlarmSound(type: config.soundType, volume: config.volume)
        }
        if config.vibrationEnabled {
            notificationService.startVibration()
        }
        Task {
            try? await Task.sleep(for: .seconds(1))
            // Every round is longer than the signal, so this can't cut off an alarm.
            notificationService.stopAlarmSound()
            notificationService.stopVibration()
        }
    }

    private func scheduleEndNotification(for state: TimerState) async {
        let date = Date().addingTimeInterval(state.remainingDuration)
        if state.isResting {
            await notificationService.scheduleRestOverNotification(at: date, nextRound: state.roundCount + 1)
        } else {
            await notificationService.scheduleAlarmNotification(at: date, soundType: state.config.soundType)
        }
    }

    /// Announces a coming Pro audio pack, or clears the reminder, based on entitlement and hosted manifest.
    func configureMonthlyContentReminderIfNeeded() async {
        guard ProManager.shared.isPro else {
            notificationService.cancelMonthlyContentReminder()
            return
        }
        guard let releaseMonth = await ProMonthlyContentManifestProvider.shared.fetchReleaseMonth() else {
            return
        }
        notificationService.scheduleMonthlyContentReminder(releaseMonth: releaseMonth, now: Date())
    }

    /// Call synchronously when app enters background to prevent AVAudioPlayer auto-resume.
    /// Treats backgrounding during alarm as a silence action (like Android's ScreenOffReceiver)
    /// so the alarm does NOT restart when returning to foreground.
    func handleBackground() {
        isAppBackgrounded = true
        // When a running timer is backgrounded, the countdown continues and the alarm will still
        // fire via the scheduled notification. This is NOT abandonment — fire timer_backgrounded
        // (informational only) so we can measure background rate without inflating abandon rate.
        // timer_abandoned is only fired on explicit user cancellation (cancelTimer / dismissAlarm).
        if let state = timerState,
           [.running, .warning, .danger, .paused].contains(state.status) {
            AnalyticsService.shared.track(AnalyticsEvents.timerBackgrounded, properties: [
                "target_duration": state.targetDuration,
                "remaining_duration": state.remainingDuration,
                "status": state.status.rawValue,
            ])
        }
        updateBackgroundVoiceKeepAliveIfNeeded()
        if let state = timerState,
           !state.isResting,
           [.running, .warning, .danger].contains(state.status),
           !state.config.voiceEnabled {
            notificationService.cancelVoiceCalloutNotifications()
        }

        guard let state = timerState, state.status == .alarm else { return }
        // Silence alarm — stops sound/vibration AND marks as silenced so
        // handleForeground() won't restart the alarm when the user returns.
        silenceAlarm()
    }

    /// Check for pending actions from Live Activity intents (via shared App Group UserDefaults)
    func processPendingLiveActivityAction() async {
        let defaults = UserDefaults(suiteName: timerAppGroupSuite)
        guard let rawAction = defaults?.string(forKey: timerPendingActionKey),
              let action = TimerAction(rawValue: rawAction) else { return }

        // Clear the pending action immediately
        defaults?.removeObject(forKey: timerPendingActionKey)

        switch action {
        case .stop:
            if timerState?.status == .alarm {
                await dismissAlarm()
            } else {
                await cancelTimer()
            }
        case .pause:
            pauseTimer()
        case .resume:
            resumeTimer()
        }
    }

    /// Counts a round whose alarm ended while the app was in the background, also when the loop goes on.
    private func recordBackgroundCompletion(of round: TimerState, source: String) {
        StoreReviewManager.shared.recordCompletion()
        recordTrainingSessionCompleted()
        AnalyticsService.shared.track(AnalyticsEvents.timerCompleted, properties: [
            "target_duration": round.targetDuration,
            "source": source,
            AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
        ])
        AnalyticsService.shared.trackFirstTimerCompletedIfNeeded()
    }

    func handleForeground() async {
        isAppBackgrounded = false
        updateBackgroundVoiceKeepAliveIfNeeded()
        // User is back — cancel any pending re-engagement reminders
        notificationService.cancelReengagementReminders()

        // Process any pending actions from Live Activity buttons
        await processPendingLiveActivityAction()

        // Handle returning to foreground while alarm is already active
        // (alarm started in foreground, user backgrounded, then returned)
        if var state = timerState, state.status == .alarm {
            if let alarmStart = state.alarmStartedAt {
                let elapsed = Date().timeIntervalSince(alarmStart)
                let alarmDuration = TimeInterval(state.config.alarmDuration)
                if elapsed >= alarmDuration {
                    // Alarm should have finished while we were backgrounded
                    stopCountdown()
                    notificationService.stopAlarmSound()
                    notificationService.stopVibration()
                    await notificationService.cancelPendingNotifications()
                    notificationService.clearNotificationTapFlag()
                    isAlarmSilenced = true

                    recordBackgroundCompletion(of: state, source: "foreground_return_alarm_expired")
                    if state.hasNextRound {
                        await continueLoop(alarmEndedAt: alarmStart.addingTimeInterval(alarmDuration))
                    } else {
                        state.status = .complete
                        state.alarmTimeRemaining = 0
                        timerState = state
                    }
                    return
                } else {
                    // Alarm is still within its duration
                    let remaining = alarmDuration - elapsed
                    state.alarmTimeRemaining = remaining

                    if notificationService.didTapAlarmNotification {
                        // User tapped notification — silence everything
                        notificationService.stopAlarmSound()
                        notificationService.stopVibration()
                        notificationService.clearNotificationTapFlag()
                        isAlarmSilenced = true
                    } else if !isAlarmSilenced {
                        // Returning via task switcher — restart sound + vibration
                        // (handleBackground stopped them)
                        notificationService.playAlarmSound(
                            type: state.config.soundType,
                            volume: state.config.volume
                        )
                        if state.config.vibrationEnabled {
                            notificationService.startVibration()
                        }
                    }

                    timerState = state
                    return
                }
            }
            return
        }

        guard var state = timerState,
              state.status != .alarm && state.status != .complete && state.status != .paused else { return }

        // Recalculate remaining time from the real clock
        let elapsed = Date().timeIntervalSince(state.startedAt)
        let remaining = state.targetDuration - elapsed

        if remaining <= 0, state.isResting {
            await startNextRound()
        } else if remaining <= 0 {
            // Timer expired while backgrounded
            // The alarm would have started at endDate (wall clock)
            let alarmStartDate = state.endDate
            let alarmDuration = TimeInterval(state.config.alarmDuration)
            let alarmElapsed = Date().timeIntervalSince(alarmStartDate)

            if alarmElapsed >= alarmDuration {
                // Alarm duration already passed while backgrounded — go straight to complete
                stopCountdown()
                notificationService.stopAlarmSound()
                notificationService.stopVibration()
                await notificationService.cancelPendingNotifications()
                notificationService.clearNotificationTapFlag()
                await endLiveActivity()

                recordBackgroundCompletion(of: state, source: "foreground_return_timer_and_alarm_expired")
                if state.hasNextRound {
                    await continueLoop(alarmEndedAt: alarmStartDate.addingTimeInterval(alarmDuration))
                } else {
                    state.remainingDuration = 0
                    state.status = .complete
                    state.alarmTimeRemaining = 0
                    state.alarmStartedAt = alarmStartDate
                    timerState = state
                }
                return
            }

            // Alarm is still within its duration — show alarm with correct remaining time
            state.remainingDuration = 0
            state.status = .alarm
            state.alarmStartedAt = alarmStartDate
            state.alarmTimeRemaining = alarmDuration - alarmElapsed

            // Check notification tap BEFORE setting timerState so both
            // isAlarmSilenced and timerState update in the same UI frame
            let wasNotificationTap = notificationService.didTapAlarmNotification
            if wasNotificationTap {
                isAlarmSilenced = true
            }
            timerState = state

            stopCountdown()

            if wasNotificationTap {
                // User tapped the notification to get here — don't replay alarm sound
                notificationService.stopAlarmSound()
                notificationService.stopVibration()
                await notificationService.cancelPendingNotifications()
                notificationService.clearNotificationTapFlag()
            } else {
                // App came to foreground some other way (e.g. task switcher) — play alarm
                notificationService.playAlarmSound(type: state.config.soundType, volume: state.config.volume)
                if state.config.vibrationEnabled {
                    notificationService.startVibration()
                }
            }
            await storageService.saveTimerState(state)
            await endLiveActivity()
            startAlarmCountdown()
        } else {
            // Update remaining time and restart countdown
            state.remainingDuration = remaining
            state.status = TimerStatus.from(remainingSeconds: remaining, currentStatus: .running)
            timerState = state
            startCountdown()
        }
    }

    func resetTimer() async {
        AnalyticsService.shared.track(AnalyticsEvents.timerReset)
        // Reset to the SAME duration (restart from beginning)
        guard let currentState = timerState else { return }
        let sameDuration = currentState.targetDuration

        AIVoiceCalloutService.shared.resetSession()

        // Reset silence flag for new timer
        isAlarmSilenced = false

        // If an alarm is currently active, stop sound/vibration before restarting
        notificationService.stopAlarmSound()
        notificationService.stopVibration()
        notificationService.clearNotificationTapFlag()
        stopCountdown()
        await endLiveActivity()
        await notificationService.cancelPendingNotifications()

        // Create new state with same duration
        let newState = TimerState(
            config: currentState.config,
            targetDuration: sameDuration,
            roundCount: currentState.roundCount
        )

        timerState = newState
        beginVoiceSessionIfNeeded(for: newState)
        updateBackgroundVoiceKeepAliveIfNeeded()

        // Save state for recovery
        await storageService.saveTimerState(newState)

        // Start Live Activity
        await startLiveActivity(state: newState)

        // Schedule notification with the configured alarm sound
        await notificationService.scheduleAlarmNotification(
            at: newState.endDate,
            soundType: currentState.config.soundType
        )
        await scheduleBackgroundVoiceNotificationsIfNeeded(for: newState)

        // Start countdown
        startCountdown()
    }

    func previewSound() {
        notificationService.playPreviewSound(
            type: config.soundType,
            volume: config.volume
        )
    }

    func previewSound(type: SoundType) {
        notificationService.playPreviewSound(
            type: type,
            volume: config.volume
        )
    }

    func previewCommandCue() {
        previewCommandCue(gender: config.voiceGender)
    }

    func previewCommandCue(gender: VoiceGender) {
        // Stop any sound-arsenal preview first so it cannot deactivate the session mid-voice.
        notificationService.stopPreview()
        AIVoiceCalloutService.shared.previewCommandCue(gender: gender)
    }

    func updatePreviewVolume() {
        notificationService.updatePreviewVolume(config.volume)
    }

    func previewVolume() {
        notificationService.previewVolume(
            type: config.soundType,
            volume: config.volume
        )
    }

    /// Test-only hook for setting timer state without waiting on async countdowns.
    func _setTimerStateForTesting(_ state: TimerState?) {
        timerState = state
    }

    /// Test-only hook for simulating notification tap.
    func setNotificationTapFlagForTesting() {
        if let ns = notificationService as? NotificationService {
            ns.setDidTapAlarmNotificationForTesting(true)
        }
    }

    // MARK: - Private Methods

    private func generateRandomDuration(min: TimeInterval, max: TimeInterval) -> TimeInterval {
        guard min < max else { return min }
        let lowerCandidate = max >= 1.0 ? Swift.max(min, 1.0) : min
        let lower = Swift.min(lowerCandidate, max)
        return TimeInterval.random(in: lower...max)
    }

    private func restoreHeldBackConfig(isPro: Bool) {
        guard isPro, let saved = heldBackConfig else { return }
        heldBackConfig = nil
        config = saved.clamped(isPro: true)
    }

    private func restoreActiveTimer() async {
        // A timer started while the app was still opening wins over the one from last time.
        // Nothing may wait between this check and the last change to timerState, so read and clear directly.
        guard timerState == nil, let saved = storageService.loadTimerStateSync() else { return }

        // If the saved state was already in alarm or complete, clear it and go to home
        // This prevents alarm from replaying when force-closing during alarm and reopening
        if saved.status == .alarm || saved.status == .complete {
            // Timer was in alarm or already complete when app was killed — count as completed
            StoreReviewManager.shared.recordCompletion()
            recordTrainingSessionCompleted()
            AnalyticsService.shared.track(AnalyticsEvents.timerCompleted, properties: [
                "target_duration": saved.targetDuration,
                "source": "restore_alarm_or_complete",
                AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
            ])
            AnalyticsService.shared.trackFirstTimerCompletedIfNeeded()
            storageService.clearTimerStateSync()
            return
        }

        // Time doesn't pass for a paused timer, so it comes back as it was.
        if saved.status == .paused {
            timerState = saved
            await startLiveActivity(state: saved)
            return
        }

        // Calculate remaining time
        let elapsed = Date().timeIntervalSince(saved.startedAt)
        let remaining = saved.targetDuration - elapsed

        if remaining > 0 {
            var restored = saved
            restored.remainingDuration = remaining
            restored.status = TimerStatus.from(remainingSeconds: remaining, currentStatus: .running)
            timerState = restored

            await startLiveActivity(state: restored)
            startCountdown()
        } else if saved.isResting {
            // The rest ended while the app was closed, so the loop is over.
            storageService.clearTimerStateSync()
        } else {
            // Timer completed while app was closed — track as completion, not abandonment
            StoreReviewManager.shared.recordCompletion()
            recordTrainingSessionCompleted()
            AnalyticsService.shared.track(AnalyticsEvents.timerCompleted, properties: [
                "target_duration": saved.targetDuration,
                "source": "background_completion",
                AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
            ])
            AnalyticsService.shared.trackFirstTimerCompletedIfNeeded()
            storageService.clearTimerStateSync()
        }
    }

    private func startCountdown() {
        timerTask?.cancel()

        timerTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))

                guard !Task.isCancelled else { break }

                await self?.processPendingLiveActivityAction()
                await self?.tick()
            }
        }
    }

    private func stopCountdown() {
        timerTask?.cancel()
        timerTask = nil
    }

    private func tick() async {
        guard var state = timerState else {
            Logger.timer.debug("tick: no timerState")
            return
        }

        state.remainingDuration -= 1
        Logger.timer.debug("tick: remaining = \(state.remainingDuration)")

        // Drive bundled drill-sergeant clips from elapsed time so cue assets line up with runtime milestones.
        if ProManager.shared.isPro && state.config.voiceEnabled && !state.isResting {
            let elapsedSeconds = max(0, Int(state.targetDuration - state.remainingDuration))
            AIVoiceCalloutService.shared.triggerCallout(elapsedSeconds: elapsedSeconds)
        }

        if state.remainingDuration <= 0, state.isResting {
            await startNextRound()
        } else if state.remainingDuration <= 0 {
            state.remainingDuration = 0
            state.status = .alarm
            state.alarmTimeRemaining = TimeInterval(state.config.alarmDuration)
            state.alarmStartedAt = Date()
            timerState = state
            updateBackgroundVoiceKeepAliveIfNeeded()

            // Save alarm state so we can detect it on app restart
            await storageService.saveTimerState(state)

            stopCountdown()

            AnalyticsService.shared.track(AnalyticsEvents.timerCountdownFinished, properties: [
                "target_duration": state.targetDuration,
            ])
            AnalyticsService.shared.track(AnalyticsEvents.alarmTriggered, properties: [
                "target_duration": state.targetDuration,
            ])

            let soundDesc = String(describing: state.config.soundType)
            Logger.timer.info("ALARM! Playing sound type: \(soundDesc), volume: \(state.config.volume)")
            notificationService.playAlarmSound(
                type: state.config.soundType,
                volume: state.config.volume
            )
            notificationService.cancelVoiceCalloutNotifications()
            if state.config.vibrationEnabled {
                Logger.timer.info("Starting vibration...")
                notificationService.startVibration()
            }
            // End Live Activity when alarm triggers - we don't need it anymore
            await endLiveActivity()

            // Start alarm duration countdown
            startAlarmCountdown()

        } else {
            state.status = TimerStatus.from(
                remainingSeconds: state.remainingDuration,
                currentStatus: state.status
            )
            timerState = state
            updateBackgroundVoiceKeepAliveIfNeeded()

            await storageService.saveTimerState(state)
            await updateLiveActivity(state: state)
        }
    }

    private func startAlarmCountdown() {
        timerTask?.cancel()

        timerTask = Task { [weak self] in
            while !Task.isCancelled {
                try? await Task.sleep(for: .seconds(1))
                guard !Task.isCancelled else { break }

                await self?.alarmTick()
            }
        }
    }

    private func alarmTick() async {
        guard var state = timerState, state.status == .alarm else { return }

        state.alarmTimeRemaining -= 1

        if state.alarmTimeRemaining <= 0 {
            state.alarmTimeRemaining = 0
            state.status = .complete
            timerState = state
            updateBackgroundVoiceKeepAliveIfNeeded()

            stopCountdown()
            notificationService.stopAlarmSound()
            notificationService.stopVibration()
            StoreReviewManager.shared.recordCompletion()
            recordTrainingSessionCompleted()
            AnalyticsService.shared.track(AnalyticsEvents.timerCompleted, properties: [
                "target_duration": state.targetDuration,
                AnalyticsProperties.entitlementLevel: ProManager.shared.entitlementLevel.rawValue,
            ])
            AnalyticsService.shared.trackFirstTimerCompletedIfNeeded()

            // Schedule re-engagement reminders so user gets nudged back
            notificationService.scheduleReengagementReminder()

            // Auto-repeat if enabled
            if state.config.repeatEnabled {
                if state.hasNextRound {
                    await continueLoop(alarmEndedAt: Date())
                } else {
                    AnalyticsService.shared.track("loop_limit_reached", properties: [
                        "rounds": state.roundCount
                    ])
                }
            }
        } else {
            timerState = state
        }
    }

    private func updateBackgroundVoiceKeepAliveIfNeeded() {
        // App Review 2.5.4 does not allow silent audio as a background keepalive.
        // Locked/background voice cues are scheduled as local notifications instead.
        backgroundVoiceKeepAliveService.stop()
    }

    private func scheduleBackgroundVoiceNotificationsIfNeeded(for state: TimerState) async {
        guard proManager.isPro, state.config.voiceEnabled, !state.isResting else {
            notificationService.cancelVoiceCalloutNotifications()
            return
        }
        let elapsedSeconds = max(0, Int(state.targetDuration - state.remainingDuration))
        await notificationService.scheduleVoiceCalloutNotifications(
            totalDurationSeconds: Int(state.targetDuration),
            elapsedSeconds: elapsedSeconds,
            gender: state.config.voiceGender
        )
    }

    // MARK: - Live Activity Handling

    private func startLiveActivity(state: TimerState) async {
        // It shows the range of a round, which would be wrong during a rest.
        guard !state.isResting else { return }
        await liveActivityService.start(state: state)
    }

    private func updateLiveActivity(state: TimerState) async {
        await liveActivityService.update(state: state)
    }

    private func endLiveActivity() async {
        await liveActivityService.end()
    }

    private func endAllLiveActivities() async {
        await liveActivityService.endAll()
    }
}
