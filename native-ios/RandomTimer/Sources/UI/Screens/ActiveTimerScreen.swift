import SwiftUI

/// Screen shown when a timer is actively counting down
struct ActiveTimerScreen: View {
    @EnvironmentObject var timerManager: TimerManager
    @Environment(\.verticalSizeClass) private var verticalSizeClass
    @ObservedObject private var trainingStats = TrainingStatsService.shared
    @ObservedObject private var coachService = AppleIntelligenceCoachService.shared
    @State private var showResetFeedback: Bool = false
    @State private var resetFeedbackTask: Task<Void, Never>?
    @State private var screenAppearedAt: Date?
    @State private var showShareSheet: Bool = false

    private var state: TimerState? {
        timerManager.timerState
    }

    private var isComplete: Bool {
        state?.status == .complete || state?.status == .alarm
    }

    private var isPaused: Bool {
        state?.status == .paused
    }

    private var rangeText: String {
        guard let config = state?.config else { return "" }
        return formatRangeText(minSeconds: config.minSeconds, maxSeconds: config.maxSeconds)
    }

    private var isLandscape: Bool {
        verticalSizeClass == .compact
    }

    private func formatRangeText(minSeconds: Int, maxSeconds: Int) -> String {
        func formatTime(_ seconds: Int) -> String {
            if seconds >= 3600 {
                let hrs = seconds / 3600
                let mins = (seconds % 3600) / 60
                return mins > 0 ? "\(hrs)h \(mins)m" : "\(hrs)h"
            } else if seconds >= 60 {
                let mins = seconds / 60
                let secs = seconds % 60
                // Drop seconds when range is wide (both sides have minutes)
                // to keep the text compact inside the circle
                return secs > 0 ? "\(mins):\(String(format: "%02d", secs))" : "\(mins)m"
            } else {
                return "\(seconds)s"
            }
        }
        return "\(formatTime(minSeconds)) - \(formatTime(maxSeconds))"
    }

    static func loopBadgeText(enabled: Bool, repeatRounds: Int, roundCount: Int) -> String {
        guard enabled else { return "Loop Off" }
        guard repeatRounds > 0 else { return "Infinite Loop" }

        let clampedRound = Swift.max(1, Swift.min(roundCount, repeatRounds))
        return "Loop On · Round \(clampedRound)/\(repeatRounds)"
    }

    static func loopBadgeAccessibilityLabel(enabled: Bool, repeatRounds: Int, roundCount: Int) -> String {
        guard enabled else { return "Loop disabled" }
        guard repeatRounds > 0 else { return "Infinite loop enabled" }

        let clampedRound = Swift.max(1, Swift.min(roundCount, repeatRounds))
        return "Loop on, round \(clampedRound) of \(repeatRounds)"
    }

    /// Shown during the rest after round `roundCount`.
    static func nextRoundText(roundCount: Int, repeatRounds: Int) -> String {
        repeatRounds == 0 ? "Round \(roundCount + 1) is next" : "Round \(roundCount + 1) of \(repeatRounds) is next"
    }

    static func voiceBadgeText(enabled: Bool) -> String {
        enabled ? "Voice Callouts On" : "Voice Callouts Off"
    }

    static func voiceBadgeText(enabled: Bool, isPro: Bool) -> String {
        guard isPro else { return "Voice Callouts Locked" }
        return voiceBadgeText(enabled: enabled)
    }

    static func shouldShowVoiceBadge(isPro: Bool) -> Bool {
        isPro
    }

    static func voiceBadgeAccessibilityLabel(enabled: Bool) -> String {
        enabled ? "Voice callouts enabled" : "Voice callouts disabled"
    }

    static func voiceBadgeAccessibilityLabel(enabled: Bool, isPro: Bool) -> String {
        guard isPro else { return "Voice callouts locked" }
        return voiceBadgeAccessibilityLabel(enabled: enabled)
    }

    nonisolated static func drillShareMessage(rangeText: String, totalSessions: Int, currentStreak: Int) -> String {
        let sessionPart = totalSessions > 0 ? " (\(totalSessions) drills logged" : ""
        let streakPart = totalSessions > 0 && currentStreak > 0 ? ", \(currentStreak)-day streak)" : (totalSessions > 0 ? ")" : "")
        let rangePart = rangeText.isEmpty ? "unpredictable" : "\(rangeText) unpredictable"
        return "Just completed a \(rangePart) tactical drill\(sessionPart)\(streakPart) on Random Tactical Timer. "
            + "https://apps.apple.com/us/app/random-tactical-timer/id6758355312"
    }

    var body: some View {
        ZStack {
            Color.backgroundDark.ignoresSafeArea()

            if let state = state {
                Group {
                    if isLandscape {
                        HStack(spacing: 24) {
                            VStack(spacing: 16) {
                                topControlBadges
                                .frame(height: 36)

                                statusText(for: state)
                                    .frame(height: 28)

                                timerCircle(for: state)

                                infoText(for: state)
                                    .frame(height: 20)

                                Group {
                                    if state.status == .alarm {
                                        loopBadge
                                    } else if state.status == .complete {
                                        postDrillDebriefStrip
                                    } else {
                                        Color.clear
                                    }
                                }
                                .frame(minHeight: 36)
                            }
                            .frame(maxWidth: .infinity)

                            VStack {
                                Spacer()
                                actionButtons(for: state)
                                    .padding(.bottom, 8)
                            }
                            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottom)
                        }
                        .padding(.horizontal, 24)
                        .padding(.vertical, 24)
                    } else {
                        VStack(spacing: 16) {
                            // Loop badge at top - use fixed height placeholder to prevent layout shift
                            topControlBadges
                            .frame(height: 36)

                            // Status text - fixed height to prevent layout shift
                            statusText(for: state)
                                .frame(height: 28)

                            // Circular Timer - shows the range, never the time left in a round
                            timerCircle(for: state)
                                // The ring is drawn 32 points inside its frame. Without this, the
                                // screen is taller than the phone and the buttons reach the home bar.
                                .padding(.vertical, -24)
                                .layoutPriority(1)

                            // Info message - fixed height placeholder to prevent layout shift
                            infoText(for: state)
                                .frame(height: 20)

                            // Alarm state: show loop toggle; Complete state: show post-drill debrief + share
                            Group {
                                if state.status == .alarm {
                                    loopBadge
                                } else if state.status == .complete {
                                    postDrillDebriefStrip
                                } else {
                                    Color.clear
                                }
                            }
                            .frame(minHeight: 36)

                            Spacer()

                            // Action buttons
                            actionButtons(for: state)
                                .padding(.horizontal, 24)
                                .padding(.bottom, 16)
                        }
                        .padding(.top, 24)
                    }
                }
            }
        }
        .navigationBarBackButtonHidden(true)
        .sheet(isPresented: $showShareSheet) {
            ShareSheet(items: [
                Self.drillShareMessage(
                    rangeText: rangeText,
                    totalSessions: trainingStats.totalSessions,
                    currentStreak: trainingStats.currentStreak
                ),
            ])
        }
        .onAppear {
            screenAppearedAt = Date()
            AnalyticsService.shared.screen(AnalyticsScreens.activeTimer)
        }
        .onChange(of: state?.keepsScreenOn ?? false, initial: true) { _, keepsScreenOn in
            UIApplication.shared.isIdleTimerDisabled = keepsScreenOn
        }
        .onDisappear {
            UIApplication.shared.isIdleTimerDisabled = false
            if let appearedAt = screenAppearedAt {
                let dwellSeconds = Date().timeIntervalSince(appearedAt)
                AnalyticsService.shared.track(AnalyticsEvents.screenDwellTime, properties: [
                    AnalyticsProperties.screen: "active_timer",
                    AnalyticsProperties.durationSeconds: round(dwellSeconds * 10) / 10,
                ])
            }
            screenAppearedAt = nil
            resetFeedbackTask?.cancel()
            resetFeedbackTask = nil
            showResetFeedback = false
        }
    }

    private func timerCircle(for state: TimerState) -> some View {
        let restText = state.isResting ? state.remainingDuration.formattedMMSS : nil
        return CircularTimerView(
            progress: isComplete ? 1.0 : (state.isResting ? state.progress : state.unpredictableProgress),
            status: state.status,
            rangeText: rangeText,
            restText: restText,
            shrinksToFit: !isLandscape
        )
        .accessibilityIdentifier("activeTimerCircle")
        .onTapGesture {
            if state.status == .alarm {
                timerManager.silenceAlarm()
            } else if state.status == .complete {
                Task {
                    await timerManager.dismissAlarm()
                }
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(
            isComplete ? "Timer complete"
                : restText.map { "Rest, next round in \($0)" } ?? "Timer running, range \(rangeText)"
        )
        .accessibilityValue(isPaused ? "Paused" : (isComplete ? "Complete" : "Active"))
    }

    @ViewBuilder
    private func infoText(for state: TimerState) -> some View {
        if showResetFeedback {
            Text("Timer restarted")
                .font(.subheadline)
                .foregroundColor(.accentText)
        } else if isComplete {
            Text("Went off after \(state.targetDuration.formattedDuration)")
                .font(.subheadline)
                .foregroundColor(.textSecondary)
        } else if state.isResting {
            Text(Self.nextRoundText(roundCount: state.roundCount, repeatRounds: state.config.repeatRounds))
                .font(.subheadline)
                .foregroundColor(.textSecondary)
        } else {
            Text("You don't know when it will go off...")
                .font(.subheadline)
                .foregroundColor(isPaused ? .textSecondary : .textMuted)
        }
    }

    private var postDrillDebriefStrip: some View {
        let sessions = trainingStats.totalSessions
        let streak = trainingStats.currentStreak
        return VStack(spacing: 8) {
            HStack(spacing: 10) {
                if sessions > 0 {
                    Label("\(streak)d streak · \(sessions) logged", systemImage: "flame.fill")
                        .font(.caption.weight(.semibold))
                        .foregroundColor(.accentText)
                }
                Button {
                    showShareSheet = true
                } label: {
                    Label("Share Drill", systemImage: "square.and.arrow.up")
                        .font(.caption.weight(.semibold))
                        .foregroundColor(.textPrimary)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 6)
                        .background(Capsule().fill(Color.glassBackground))
                        .overlay(Capsule().stroke(Color.glassBorder, lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("share_drill_button")
            }

            if let tip = coachService.lastTip {
                Text(tip.text)
                    .font(.caption)
                    .foregroundColor(.textSecondary)
                    .multilineTextAlignment(.center)
                    .lineLimit(2)
                    .padding(.horizontal, 24)
            }
        }
        .accessibilityIdentifier("post_drill_debrief")
    }

    private var loopBadge: some View {
        let isEnabled = timerManager.config.repeatEnabled
        let repeatRounds = state?.config.repeatRounds ?? timerManager.config.repeatRounds
        let roundCount = state?.roundCount ?? 1
        return controlBadge(
            text: Self.loopBadgeText(
                enabled: isEnabled,
                repeatRounds: repeatRounds,
                roundCount: roundCount
            ),
            systemImage: "repeat",
            enabled: isEnabled,
            accessibility: (
                Self.loopBadgeAccessibilityLabel(
                    enabled: isEnabled,
                    repeatRounds: repeatRounds,
                    roundCount: roundCount
                ),
                "Double-tap to toggle repeat timer"
            )
        ) {
            updateConfig(repeatEnabled: !isEnabled)
        }
    }

    private var voiceBadge: some View {
        let isPro = ProManager.shared.isPro
        let isEnabled = isPro && (state?.config.voiceEnabled ?? timerManager.config.voiceEnabled)
        return controlBadge(
            text: Self.voiceBadgeText(enabled: isEnabled, isPro: isPro),
            systemImage: "waveform",
            enabled: isEnabled,
            accessibility: (
                Self.voiceBadgeAccessibilityLabel(enabled: isEnabled, isPro: isPro),
                "Double-tap to toggle voice callouts"
            )
        ) {
            guard isPro else { return }
            updateConfig(voiceEnabled: !isEnabled)
        }
    }

    private func controlBadge(
        text: String,
        systemImage: String,
        enabled: Bool,
        accessibility: (label: String, hint: String),
        action: @escaping () -> Void
    ) -> some View {
        return Button {
            action()
        } label: {
            Label(text, systemImage: systemImage)
                .font(.caption)
                .fontWeight(.medium)
                .foregroundColor(enabled ? .accentText : .textMuted)
                .padding(.horizontal, 12)
                .padding(.vertical, 8)
                .background(
                    RoundedRectangle(cornerRadius: 8)
                        .fill(Color.glassBackground)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 8)
                        .stroke(enabled ? .accentText : Color.glassBorder, lineWidth: 1)
                )
        }
        .accessibilityLabel(accessibility.label)
        .accessibilityHint(accessibility.hint)
    }

    @ViewBuilder
    private var topControlBadges: some View {
        if isComplete || state?.isResting == true {
            Color.clear.frame(height: 36)
        } else {
            HStack(spacing: 12) {
                loopBadge
                if Self.shouldShowVoiceBadge(isPro: ProManager.shared.isPro) {
                    voiceBadge
                }
            }
        }
    }

    private func updateConfig(
        repeatEnabled: Bool? = nil,
        voiceEnabled: Bool? = nil
    ) {
        let current = timerManager.config
        let newConfig = TimerConfig(
            minSeconds: current.minSeconds,
            maxSeconds: current.maxSeconds,
            alarmDuration: current.alarmDuration,
            hiddenMode: current.hiddenMode,
            repeatEnabled: repeatEnabled ?? current.repeatEnabled,
            soundType: current.soundType,
            volume: current.volume,
            vibrationEnabled: current.vibrationEnabled,
            useExtendedRange: current.useExtendedRange,
            voiceEnabled: voiceEnabled ?? current.voiceEnabled,
            voiceGender: current.voiceGender,
            repeatRounds: current.repeatRounds,
            restSeconds: current.restSeconds
        )
        timerManager.updateConfig(newConfig)
    }

    @ViewBuilder
    private func statusText(for state: TimerState) -> some View {
        // Completion text is now shown inside the CircularTimerView
        // Only show status text for running/paused states
        Group {
            if state.status == .alarm || state.status == .complete {
                // Blank - the completion message is inside the circle. EmptyView would drop the
                // row, and the ring would jump up when the alarm goes off.
                Color.clear
            } else if isPaused {
                Text("Paused")
                    .font(.title2.weight(.semibold))
                    .foregroundColor(.textPrimary)
                    .minimumScaleFactor(0.7)
                    .transition(.opacity)
            } else {
                Text(state.isResting ? "Rest" : statusMessage(for: state.status))
                    .font(.title2.weight(.semibold))
                    .foregroundColor(.textPrimary)
                    .minimumScaleFactor(0.7)
                    .transition(.opacity)
            }
        }
        .animation(.easeInOut(duration: 0.5), value: state.status)
    }

    private func statusMessage(for status: TimerStatus) -> String {
        switch status {
        case .running, .warning, .danger:
            return "Timer running..."
        default:
            return ""
        }
    }

    @ViewBuilder
    private func actionButtons(for state: TimerState) -> some View {
        VStack(spacing: 12) {
            if isComplete {
                // Silence - only shown during active alarm when sound is still playing
                if state.status == .alarm && !timerManager.isAlarmSilenced {
                    SecondaryButton(title: "Silence") {
                        timerManager.silenceAlarm()
                    }
                }

                // Stop - stops alarm and goes home
                DangerButton(title: "Stop") {
                    Task {
                        await timerManager.dismissAlarm()
                    }
                }

                // Reset - restart with same duration
                SecondaryButton(title: "Reset") {
                    Task {
                        await timerManager.resetTimer()
                        await MainActor.run {
                            triggerResetFeedback()
                        }
                    }
                }
            } else {
                // Pause / Resume - one huge thumb target
                PrimaryButton(
                    title: isPaused ? "Resume" : "Pause",
                    action: {
                        if isPaused {
                            timerManager.resumeTimer()
                        } else {
                            timerManager.pauseTimer()
                        }
                    },
                    minHeight: 72,
                    labelFont: .title3.weight(.bold)
                )
                .animation(nil, value: isPaused)

                HStack(spacing: 12) {
                    if state.isResting {
                        SecondaryButton(title: "Skip rest") {
                            Task {
                                await timerManager.startNextRound()
                            }
                        }
                    } else {
                        // Reset (restart with same duration)
                        SecondaryButton(title: "Reset") {
                            Task {
                                await timerManager.resetTimer()
                                await MainActor.run {
                                    triggerResetFeedback()
                                }
                            }
                        }
                    }

                    // Stop (go back to home screen)
                    DangerButton(title: "Stop") {
                        Task {
                            await timerManager.cancelTimer()
                        }
                    }
                }
            }
        }
    }

    private func triggerResetFeedback() {
        resetFeedbackTask?.cancel()
        showResetFeedback = true
        resetFeedbackTask = Task { @MainActor in
            try? await Task.sleep(for: .seconds(1.2))
            showResetFeedback = false
        }
    }
}

#Preview("Running") {
    ActiveTimerScreen()
        .environmentObject(TimerManager())
}
