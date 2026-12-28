import SwiftUI

func primaryStartButtonTitle(hasFirstCompleted: Bool) -> String {
    hasFirstCompleted ? "Start Timer" : "Start First Drill"
}

/// Describes the default range, so it is left out once a drill with its own times is picked.
func primaryStartButtonCaption(hasFirstCompleted: Bool, isDrillSelected: Bool) -> String? {
    hasFirstCompleted || isDrillSelected ? nil : "Quick start: the default drill fires in 5-30 seconds."
}

/// What the alarm means in a drill, and how the drill repeats.
enum DrillKind {
    /// The alarm is a cue to move, so it is short and the next one follows at once.
    case signals
    /// The alarm ends a round of unknown length.
    case rounds

    var alarmDuration: Int { self == .signals ? 2 : 5 }
    var restSeconds: Int { self == .signals ? 0 : 60 }
    var summary: String {
        switch self {
        case .signals: return "The alarm is your signal to move. It repeats at random."
        case .rounds: return "The alarm ends each round by surprise."
        }
    }
}

/// A one-tap drill preset for the home screen, the same five as on Android. Ranges stay inside the free
/// 5-minute cap so presets work for every user; Pro ranges remain in Settings.
struct TimerPreset: Identifiable, Equatable {
    let id: String
    let name: String
    let minSeconds: Int
    let maxSeconds: Int
    let kind: DrillKind

    static let defaults: [TimerPreset] = [
        TimerPreset(id: "reaction", name: "Reaction", minSeconds: 5, maxSeconds: 10, kind: .signals),
        TimerPreset(id: "shadowboxing", name: "Shadowboxing", minSeconds: 5, maxSeconds: 15, kind: .signals),
        TimerPreset(id: "grappling", name: "Grappling", minSeconds: 15, maxSeconds: 40, kind: .signals),
        TimerPreset(id: "boxing", name: "Boxing", minSeconds: 150, maxSeconds: 210, kind: .rounds),
        TimerPreset(id: "mma", name: "MMA", minSeconds: 240, maxSeconds: 300, kind: .rounds),
    ]

    /// One line on how the drill works with the current settings.
    func summary(config: TimerConfig) -> String {
        guard config.repeatEnabled, config.restSeconds > 0 else { return kind.summary }
        return "\(kind.summary) Rest \(TimeInterval(config.restSeconds).formattedDuration), then go again."
    }
}

/// Initial screen: preset-first home with one huge Start control.
/// Advanced configuration (range sliders, alarm sound, loop, sound arsenal)
/// lives in the Settings sheet so the home screen stays glanceable.
struct TimerSetupScreen: View {
    @EnvironmentObject var timerManager: TimerManager
    @EnvironmentObject var proManager: ProManager
    @Environment(DeepLinkRouter.self) private var deepLinkRouter
    @ObservedObject private var trainingStats = TrainingStatsService.shared
    @ObservedObject private var coachService = AppleIntelligenceCoachService.shared
    @State private var showPaywall = false
    @State private var showSettings = false
    @State private var showCustomRange = false
    @State private var paywallDefaultToAnnual = false
    @State private var paywallValueFramingVariant = PaywallValueFraming.control
    @State private var paywallEntryPoint: PaywallEntryPoint = .unknown
    @State private var showArsenal = true
    @State private var screenAppearedAt: Date?
    @AppStorage("has_first_completed") private var hasFirstCompleted = false
    @AppStorage("dismissed_coach_tip_text") private var dismissedCoachTipText = ""
    @AppStorage("timer_range_free_min") private var storedFreeMinSeconds = TimerConfig.minimumFloorSeconds
    @AppStorage("timer_range_free_max") private var storedFreeMaxSeconds = TimerConfig.maxSecondsFree
    @AppStorage("timer_range_extended_min") private var storedExtendedMinSeconds = TimerConfig.minimumFloorSeconds
    @AppStorage("timer_range_extended_max") private var storedExtendedMaxSeconds = TimerConfig.maxSecondsPro

    // Read directly from timerManager.config to avoid animation issues
    private var config: TimerConfig { timerManager.config }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {

                // 0. Momentum & status strip (Wealthsimple pill + Live Nation member badge)
                momentumHeaderBar

                // 1. Preset strip - one tap sets the random window
                presetSection

                // 2. Current random window at a glance (mirrors Settings sliders)
                rangeSummaryCard

                // 2b. Dismissible on-device Tactical Coach insight card (appears after session 1+)
                if let coachTip = activeCoachTip {
                    coachInsightCard(tip: coachTip)
                }

                // 3. Pro upsell stays discoverable for free users
                if !proManager.isPro {
                    proUpsellCard
                }

                // 4. Everything else lives one tap away in Settings
                SecondaryButton(title: "Settings") {
                    showSettings = true
                }
                .accessibilityIdentifier("open_settings")

                Spacer(minLength: 140)
            }
            .padding(.horizontal, 24)
        }
        .safeAreaInset(edge: .bottom) {
            VStack(spacing: 8) {
                if let caption = primaryStartButtonCaption(
                    hasFirstCompleted: hasFirstCompleted,
                    isDrillSelected: TimerPreset.defaults.contains(where: isPresetSelected)
                ) {
                    Text(caption)
                        .font(.caption)
                        .foregroundColor(.textMuted)
                }
                PrimaryButton(title: primaryStartButtonTitle(hasFirstCompleted: hasFirstCompleted)) {
                    Task {
                        await timerManager.startTimer()
                    }
                }
            }
            .scaleEffect(1.02)
            .padding(.horizontal, 24)
            .padding(.vertical, 8)
            .background(Color.backgroundDark)
        }
        .background(Color.backgroundDark.ignoresSafeArea())
        .navigationTitle("Random Tactical Timer")
        .navigationBarTitleDisplayMode(.inline)
        .sheet(isPresented: $showSettings) {
            settingsSheet
        }
        .sheet(isPresented: $showCustomRange) {
            customRangeSheet
        }
        .sheet(isPresented: $showPaywall) {
            PaywallSheet(
                entryPoint: paywallEntryPoint,
                defaultToAnnualExperiment: paywallDefaultToAnnual,
                valueFramingVariant: paywallValueFramingVariant,
                onPreviewVoice: {
                    timerManager.previewCommandCue(gender: config.voiceGender)
                }
            )
                .environmentObject(proManager)
                .presentationDetents([.large])
                .presentationDragIndicator(.visible)
                .interactiveDismissDisabled(false)
        }
        .onAppear {
            timerManager.applyLegacyActivationRangePresetIfNeeded()
            screenAppearedAt = Date()
            AnalyticsService.shared.screen(AnalyticsScreens.timerSetup)
            showArsenal = true
            persistActiveRangeProfile(
                minSeconds: config.minSeconds,
                maxSeconds: config.maxSeconds,
                useExtendedRange: config.useExtendedRange
            )
            presentQualifiedTrainingPaywallIfNeeded()
        }
        .onDisappear {
            if let appearedAt = screenAppearedAt {
                let dwellSeconds = Date().timeIntervalSince(appearedAt)
                AnalyticsService.shared.track(AnalyticsEvents.screenDwellTime, properties: [
                    AnalyticsProperties.screen: "timer_setup",
                    AnalyticsProperties.durationSeconds: round(dwellSeconds * 10) / 10,
                ])
            }
            screenAppearedAt = nil
        }
        .onChange(of: proManager.isPro) { _, isPro in
            if isPro {
                withAnimation(.spring()) {
                    showArsenal = true
                }
            }
        }
        .onChange(of: deepLinkRouter.paywallRequest?.id) { _, _ in
            guard !proManager.isPro, let request = deepLinkRouter.paywallRequest else { return }
            presentPaywall(entryPoint: request.entryPoint)
        }
        .onChange(of: timerManager.qualifiedTrainingPaywallPending) { _, pending in
            guard pending else { return }
            presentQualifiedTrainingPaywallIfNeeded()
        }
    }

    // MARK: - Home sections

    private var activeCoachTip: AppleIntelligenceCoach.Tip? {
        guard let tip = coachService.lastTip,
              tip.text != dismissedCoachTipText else {
            return nil
        }
        return tip
    }

    private var momentumHeaderBar: some View {
        let totalSessions = trainingStats.totalSessions
        let currentStreak = trainingStats.currentStreak
        return HStack(spacing: 10) {
            HStack(spacing: 6) {
                Image(systemName: totalSessions > 0 ? "flame.fill" : "bolt.fill")
                    .font(.caption2.weight(.bold))
                    .foregroundColor(totalSessions > 0 ? .accentText : .timerActive)
                if totalSessions > 0 {
                    Text("\(currentStreak)d streak · \(totalSessions) \(totalSessions == 1 ? "drill" : "drills")")
                        .font(.caption.weight(.semibold))
                        .foregroundColor(.textPrimary)
                } else {
                    Text("READY · DRILL #1")
                        .font(.caption2.weight(.bold))
                        .foregroundColor(.textSecondary)
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 7)
            .background(Capsule().fill(Color.glassBackground))
            .overlay(Capsule().stroke(Color.glassBorder, lineWidth: 1))
            .accessibilityIdentifier("training_momentum_pill")

            Spacer()

            if proManager.isPro {
                HStack(spacing: 5) {
                    Image(systemName: "checkmark.seal.fill")
                        .font(.caption2)
                    Text("PRO ALL ACCESS")
                        .font(.caption2.weight(.heavy))
                }
                .foregroundColor(.accentText)
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(Capsule().fill(Color.accentPrimary.opacity(0.14)))
                .overlay(Capsule().stroke(Color.accentPrimary.opacity(0.45), lineWidth: 1))
                .accessibilityIdentifier("pro_all_access_badge")
            } else {
                Button {
                    presentPaywall(entryPoint: .setupUpgradeCTA)
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: "crown.fill")
                            .font(.caption2)
                        Text("PRO")
                            .font(.caption2.weight(.heavy))
                    }
                    .foregroundColor(.accentText)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 6)
                    .background(Capsule().fill(Color.accentPrimary.opacity(0.12)))
                    .overlay(Capsule().stroke(Color.accentPrimary.opacity(0.35), lineWidth: 1))
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Explore Pro features")
                .accessibilityIdentifier("header_pro_pill")
            }
        }
        .padding(.top, 4)
    }

    private func coachInsightCard(tip: AppleIntelligenceCoach.Tip) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Image(systemName: "sparkles")
                .font(.subheadline.weight(.semibold))
                .foregroundColor(.accentText)
                .padding(.top, 2)

            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 6) {
                    Text("TACTICAL COACH")
                        .font(.caption2.weight(.bold))
                        .foregroundColor(.accentText)
                    if tip.backend == .onDevice {
                        Text("On-Device AI")
                            .font(.caption2.weight(.semibold))
                            .foregroundColor(.textSecondary)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Capsule().fill(Color.white.opacity(0.08)))
                    }
                }
                Text(tip.text)
                    .font(.footnote)
                    .foregroundColor(.textPrimary)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Spacer(minLength: 4)

            Button {
                withAnimation(.easeOut(duration: 0.2)) {
                    dismissedCoachTipText = tip.text
                }
            } label: {
                Image(systemName: "xmark")
                    .font(.caption2.weight(.bold))
                    .foregroundColor(.textMuted)
                    .padding(6)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Dismiss tactical coach tip")
        }
        .padding(14)
        .background(
            RoundedRectangle(cornerRadius: 16)
                .fill(Color.glassBackground)
        )
        .overlay(
            RoundedRectangle(cornerRadius: 16)
                .stroke(Color.glassBorder, lineWidth: 1)
        )
        .accessibilityIdentifier("tactical_coach_card")
    }

    private var presetSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("PICK A DRILL")
                .font(.caption2)
                .fontWeight(.bold)
                .foregroundColor(.accentText)

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 12) {
                    ForEach(TimerPreset.defaults) { preset in
                        PresetChip(
                            preset: preset,
                            selected: isPresetSelected(preset),
                            onTap: { applyPreset(preset) }
                        )
                    }

                    Button {
                        showCustomRange = true
                    } label: {
                        VStack(spacing: 2) {
                            Text("Custom")
                                .font(.headline)
                                .foregroundColor(.textPrimary)
                            Text("Fine-tune")
                                .font(.caption2)
                                .foregroundColor(.textSecondary)
                        }
                        .padding(.horizontal, 18)
                        .padding(.vertical, 12)
                        .frame(minWidth: 96, minHeight: 64)
                        .background(
                            RoundedRectangle(cornerRadius: 14)
                                .fill(Color.glassBackground)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 14)
                                .stroke(Color.glassBorder, lineWidth: 1)
                        )
                    }
                    .accessibilityLabel("Custom range, fine-tune")
                    .accessibilityIdentifier("open_custom_range")
                }
                .padding(.vertical, 4)
            }

            if let preset = TimerPreset.defaults.first(where: isPresetSelected) {
                Text(preset.summary(config: config))
                    .font(.caption)
                    .foregroundColor(.textSecondary)
                    .accessibilityIdentifier("drill_summary")
            }
        }
    }

    private func isPresetSelected(_ preset: TimerPreset) -> Bool {
        !config.useExtendedRange
            && config.minSeconds == preset.minSeconds
            && config.maxSeconds == preset.maxSeconds
    }

    private func applyPreset(_ preset: TimerPreset) {
        // Presets live in the free 5-minute range: switch to the free profile so a
        // Pro user's saved 1H extended window is preserved instead of overwritten.
        updateConfig(
            minSeconds: preset.minSeconds,
            maxSeconds: preset.maxSeconds,
            alarmDuration: preset.kind.alarmDuration,
            repeatEnabled: true,
            useExtendedRange: false,
            restSeconds: preset.kind.restSeconds
        )
    }

    private var rangeSummaryCard: some View {
        GlassCard {
            VStack(alignment: .leading, spacing: 12) {
                HStack(alignment: .top) {
                    VStack(alignment: .leading, spacing: 4) {
                        Label("Timer Range", systemImage: "timer")
                            .font(.headline)
                            .fontWeight(.semibold)
                            .foregroundColor(.textPrimary)

                        Text(
                            "Each timer picks a random duration in your range \u{2014} stay ready for anything."
                        )
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }

                    Spacer()

                    if !proManager.isPro {
                        Text("PRO: 1H \u{1F512}")
                            .font(.caption2)
                            .foregroundColor(.accentText)
                            .onTapGesture {
                                presentPaywall(entryPoint: .rangeGate)
                            }
                    }
                }

                HStack(alignment: .firstTextBaseline, spacing: 8) {
                    Text(TimeInterval(config.minSeconds).formattedDuration)
                        .font(.system(.largeTitle, design: .rounded).weight(.bold))
                        .foregroundColor(.textPrimary)
                        .minimumScaleFactor(0.5)
                        .lineLimit(1)

                    Text("\u{2013}")
                        .font(.title2)
                        .foregroundColor(.textSecondary)

                    Text(TimeInterval(config.maxSeconds).formattedDuration)
                        .font(.system(.largeTitle, design: .rounded).weight(.bold))
                        .foregroundColor(.textPrimary)
                        .minimumScaleFactor(0.5)
                        .lineLimit(1)

                    Spacer()
                }
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(
                    "Random window from \(TimeInterval(config.minSeconds).formattedDuration)"
                        + " to \(TimeInterval(config.maxSeconds).formattedDuration)"
                )

                Button {
                    showCustomRange = true
                } label: {
                    Label("Adjust range", systemImage: "slider.horizontal.3")
                        .font(.subheadline.weight(.semibold))
                        .foregroundColor(.accentText)
                }
                .accessibilityLabel("Adjust timer range")
            }
        }
    }

    private var proUpsellCard: some View {
        GlassCard {
            VStack(alignment: .leading, spacing: 10) {
                Label("Train like a Pro", systemImage: "crown.fill")
                    .font(.headline)
                    .fontWeight(.semibold)
                    .foregroundColor(.textPrimary)

                Text(
                    "60-minute random windows, combat voice callouts, round caps, "
                        + "and the full sound arsenal."
                )
                    .font(.caption)
                    .foregroundColor(.textSecondary)
                    .fixedSize(horizontal: false, vertical: true)

                Button {
                    presentPaywall(entryPoint: .setupUpgradeCTA)
                } label: {
                    Text("Unlock Pro")
                        .font(.subheadline.weight(.bold))
                        .foregroundColor(.accentText)
                        .padding(.horizontal, 14)
                        .padding(.vertical, 8)
                        .background(
                            RoundedRectangle(cornerRadius: 10)
                                .fill(Color.accentPrimary.opacity(0.15))
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 10)
                                .stroke(Color.accentText, lineWidth: 1)
                        )
                }
                .accessibilityLabel("Unlock Pro")
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .accessibilityElement(children: .contain)
        .accessibilityIdentifier("pro_upsell_card")
    }

    // MARK: - Settings sheet

    private var settingsSheet: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    alarmSoundCard
                    repeatLoopCard
                    arsenalSection
                    LegalLinks()
                        .frame(maxWidth: .infinity)

                    Spacer(minLength: 24)
                }
                .padding(.horizontal, 24)
                .padding(.top, 8)
                .padding(.bottom, 24)
            }
            .background(Color.backgroundDark.ignoresSafeArea())
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { showSettings = false }
                }
            }
        }
        .presentationDetents([.large])
        .presentationDragIndicator(.visible)
    }

    // MARK: - Custom range sheet (range only; everything else is in Settings)

    private var customRangeSheet: some View {
        NavigationStack {
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    timerRangeCard

                    Spacer(minLength: 24)
                }
                .padding(.horizontal, 24)
                .padding(.top, 8)
                .padding(.bottom, 24)
            }
            .background(Color.backgroundDark.ignoresSafeArea())
            .navigationTitle("Custom Range")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { showCustomRange = false }
                }
            }
        }
        .presentationDetents([.large])
        .presentationDragIndicator(.visible)
    }

    // MARK: - Settings sections (moved from the old scrolling home)

    private var timerRangeCard: some View {
        // 1. Timer Range Card
                GlassCard {
                    VStack(alignment: .leading) {
                        HStack(alignment: .top) {
                            VStack(alignment: .leading, spacing: 4) {
                                Label("Timer Range", systemImage: "timer")
                                    .font(.headline)
                                    .fontWeight(.semibold)
                                    .foregroundColor(.textPrimary)

                                Text(
                                    "Each timer picks a random duration in your range \u{2014} stay ready for anything."
                                )
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }

                            Spacer()

                            if !proManager.isPro {
                                Text("PRO: 1H \u{1F512}")
                                    .font(.caption2)
                                    .foregroundColor(.accentText)
                                    .onTapGesture {
                                        presentPaywall(entryPoint: .rangeGate)
                                    }
                            } else {
                                Button {
                                    let result = toggleExtendedRange(
                                        current: config,
                                        profiles: currentRangeProfiles
                                    )
                                    applyRangeProfiles(result.profiles)
                                    timerManager.updateConfig(result.config.clamped(isPro: proManager.isPro))
                                } label: {
                                    Text(config.useExtendedRange ? "1H" : "5m")
                                        .font(.caption.weight(.bold))
                                        .padding(.horizontal, 10)
                                        .padding(.vertical, 5)
                                        .background(
                                            config.useExtendedRange
                                                ? Color.accentPrimary.opacity(0.3)
                                                : Color.glassBackground
                                        )
                                        .foregroundColor(
                                            config.useExtendedRange ? .accentText : .textSecondary
                                        )
                                        .cornerRadius(6)
                                        .overlay(
                                            RoundedRectangle(cornerRadius: 6)
                                                .stroke(
                                                    config.useExtendedRange
                                                        ? Color.accentPrimary
                                                        : Color.glassBorder,
                                                    lineWidth: 1
                                                )
                                        )
                                }
                            }
                        }

                        Spacer().frame(height: 16)

                        TimeRangeSliders(
                            minValue: config.minSeconds,
                            maxValue: config.maxSeconds,
                            maxSecondsLimit: config.useExtendedRange ? proManager.maxSecondsLimit : 300,
                            onRangeChange: { newMin, newMax in
                                updateConfig(minSeconds: newMin, maxSeconds: newMax)
                            }
                        )
                    }
                }
    }

    private var alarmSoundCard: some View {
        // 2. Alarm Sound (Unified: Duration, Sounds, Volume, Vibration)
                GlassCard {
                    VStack(alignment: .leading) {
                        Label("Alarm Sound", systemImage: "bell.fill")
                            .font(.headline)
                            .fontWeight(.semibold)
                            .foregroundColor(.textPrimary)

                        Spacer().frame(height: 12)

                        // Duration Chips
                        HStack(spacing: 8) {
                            ForEach(TimerConfig.alarmDurationOptions, id: \.self) { duration in
                                DurationChip(
                                    duration: duration,
                                    selected: config.alarmDuration == duration,
                                    onTap: {
                                        updateConfig(alarmDuration: duration)
                                    }
                                )
                            }
                        }

                        Spacer().frame(height: 20)

                        // Voice Callouts (Pro Feature)
                        HStack(alignment: .top) {
                            VStack(alignment: .leading, spacing: 4) {
                                Label("Voice Callouts", systemImage: "waveform")
                                    .font(.subheadline)
                                    .fontWeight(.semibold)
                                    .foregroundColor(proManager.isPro ? .textPrimary : .textMuted)

                                Text("Time checks and command cues that keep you sharp under pressure")
                                    .font(.caption2)
                                    .foregroundColor(.textMuted)
                            }

                            Spacer()

                            HStack(spacing: 8) {
                                if proManager.isPro {
                                    // Pro users see only the voice toggle
                                    Toggle("Voice Enabled", isOn: Binding(
                                        get: { config.voiceEnabled },
                                        set: { updateConfig(voiceEnabled: $0) }
                                    ))
                                    .tint(.accentPrimary)
                                    .labelsHidden()
                                } else {
                                    // Free users see PREVIEW to sell the feature, then PRO lock
                                    Button {
                                        timerManager.previewCommandCue()
                                    } label: {
                                        Text("PREVIEW")
                                            .font(.caption2.weight(.bold))
                                            .padding(.horizontal, 8)
                                            .padding(.vertical, 4)
                                            .background(Color.accentPrimary.opacity(0.1))
                                            .foregroundColor(.accentText)
                                            .cornerRadius(4)
                                    }
                                    .accessibilityLabel("Preview Voice Callouts")

                                    Button {
                                        presentPaywall(entryPoint: .voiceGate, feature: "voice_callouts")
                                    } label: {
                                        HStack(spacing: 4) {
                                            Text("PRO")
                                            Image(systemName: "lock.fill")
                                        }
                                        .font(.caption2.weight(.bold))
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 4)
                                        .background(Color.accentPrimary.opacity(0.1))
                                        .foregroundColor(.accentText)
                                        .cornerRadius(4)
                                    }
                                    .accessibilityLabel("Unlock Voice Callouts")
                                }
                            }
                        }
                        .padding(.vertical, 8)
                        .opacity(proManager.isPro ? 1.0 : 0.6)

                        if config.voiceEnabled || !proManager.isPro {
                            Picker("Voice", selection: Binding(
                                get: { config.voiceGender },
                                set: { newGender in
                                    updateConfig(voiceGender: newGender)
                                    timerManager.previewCommandCue(gender: newGender)
                                    AnalyticsService.shared.track(
                                        AnalyticsEvents.voiceGenderSelected,
                                        properties: [
                                            AnalyticsProperties.gender: newGender.rawValue,
                                        ]
                                    )
                                }
                            )) {
                                Text("Male").tag(VoiceGender.male)
                                Text("Female").tag(VoiceGender.female)
                            }
                            .pickerStyle(.segmented)
                            .padding(.horizontal)
                        }

                        Spacer().frame(height: 20)

                        // Core Sounds
                        HStack(spacing: 12) {
                            SoundTypeButton(
                                label: "Fire Alarm",
                                systemImage: "flame.fill",
                                selected: config.soundType == .intense,
                                onTap: {
                                    updateConfig(soundType: .intense)
                                    timerManager.previewSound()
                                }
                            )
                            SoundTypeButton(
                                label: "Gentle",
                                systemImage: "drop.fill",
                                selected: config.soundType == .gentle,
                                onTap: {
                                    updateConfig(soundType: .gentle)
                                    timerManager.previewSound()
                                }
                            )
                        }

                        Spacer().frame(height: 24)

                        // Volume Slider
                        VolumeSliderView(
                            value: config.volume,
                            onChanged: { newVolume in
                                updateConfig(volume: newVolume)
                            },
                            onSliding: { newVolume in
                                updateConfig(volume: newVolume)
                                timerManager.previewVolume()
                            },
                            systemImage: "speaker.wave.3.fill"
                        )

                        Spacer().frame(height: 12)

                        // Vibration Toggle
                        HStack {
                            Text("Vibration")
                                .font(.subheadline)
                                .foregroundColor(.textSecondary)

                            Spacer()

                            Toggle("Vibration", isOn: Binding(
                                get: { config.vibrationEnabled },
                                set: { updateConfig(vibrationEnabled: $0) }
                            ))
                            .tint(.accentPrimary)
                            .labelsHidden()
                        }
                        .transaction { $0.animation = nil }
                    }
                }
    }

    private var repeatLoopCard: some View {
        // 3. Loop & Rounds (Pro)
                GlassCard {
                    VStack(alignment: .leading, spacing: 16) {
                        HStack {
                            Label("Repeat Loop", systemImage: "repeat")
                                .font(.headline)
                                .fontWeight(.semibold)
                                .foregroundColor(.textPrimary)

                            Spacer()

                            Toggle("Loop Enabled", isOn: Binding(
                                get: { config.repeatEnabled },
                                set: { updateConfig(repeatEnabled: $0) }
                            ))
                            .tint(.accentPrimary)
                            .labelsHidden()
                        }

                        if config.repeatEnabled {
                            HStack {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text(repeatLoopDetailTitle(isPro: proManager.isPro))
                                        .font(.subheadline)
                                        .fontWeight(.semibold)
                                        .foregroundColor(proManager.isPro ? .textPrimary : .textMuted)

                                    Text(
                                        repeatLoopDetailSummary(
                                            isPro: proManager.isPro,
                                            repeatRounds: config.repeatRounds
                                        )
                                    )
                                        .font(.caption2)
                                        .foregroundColor(.accentText)
                                }

                                Spacer()

                                if proManager.isPro {
                                    Stepper("", value: Binding(
                                        get: { config.repeatRounds },
                                        set: { updateConfig(repeatRounds: $0) }
                                    ), in: 0...100)
                                    .labelsHidden()
                                } else {
                                    Button {
                                        presentPaywall(entryPoint: .repeatGate, feature: "repeat_loop")
                                    } label: {
                                        HStack(spacing: 4) {
                                            Text("PRO")
                                            Image(systemName: "lock.fill")
                                        }
                                        .font(.caption2.weight(.bold))
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 4)
                                        .background(Color.accentPrimary.opacity(0.1))
                                        .foregroundColor(.accentText)
                                        .cornerRadius(4)
                                    }
                                }
                            }
                            .padding(.top, 8)

                            HStack {
                                VStack(alignment: .leading, spacing: 4) {
                                    Text("Rest Between Rounds")
                                        .font(.subheadline)
                                        .fontWeight(.semibold)
                                        .foregroundColor(.textPrimary)

                                    Text(restText)
                                        .font(.caption2)
                                        .foregroundColor(.accentText)
                                        .accessibilityIdentifier("rest_value")
                                }

                                Spacer()

                                Stepper("Rest between rounds", onIncrement: {
                                    if let next = TimerConfig.restOptions.first(where: { $0 > config.restSeconds }) {
                                        updateConfig(restSeconds: next)
                                    }
                                }, onDecrement: {
                                    if let next = TimerConfig.restOptions.last(where: { $0 < config.restSeconds }) {
                                        updateConfig(restSeconds: next)
                                    }
                                })
                                .labelsHidden()
                                .accessibilityValue(restText)
                                .accessibilityIdentifier("rest_stepper")
                            }
                        }
                    }
                }
    }

    private var restText: String {
        config.restSeconds == 0 ? "No rest" : TimeInterval(config.restSeconds).formattedDuration
    }

    @ViewBuilder
    private var arsenalSection: some View {
        // 4. Sound Arsenal
                HStack {
                    Text("SOUND ARSENAL")
                        .font(.caption2)
                        .fontWeight(.bold)
                        .foregroundColor(proManager.isPro ? .textPrimary : .textMuted)

                    if !proManager.isPro {
                        Button {
                            presentPaywall(entryPoint: .soundArsenalGate, feature: "pro_sounds")
                        } label: {
                            HStack(spacing: 4) {
                                Text("PRO")
                                Image(systemName: "lock.fill")
                            }
                            .font(.caption2.weight(.bold))
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(Color.accentPrimary.opacity(0.1))
                            .foregroundColor(.accentText)
                            .cornerRadius(4)
                        }
                        .buttonStyle(.plain)
                        .accessibilityLabel("Unlock Sound Arsenal")
                    }

                    Spacer()

                    Button {
                        withAnimation(.spring()) {
                            showArsenal.toggle()
                        }
                    } label: {
                        let label = showArsenal ? "Hide Sound Arsenal"
                            : (proManager.isPro ? "View Sound Arsenal" : "Preview Sounds")
                        Text(label)
                            .font(.caption2)
                            .fontWeight(.bold)
                            .foregroundColor(.accentText)
                    }
                }
                .padding(.top, 8)
                .padding(.leading, 4)

                // Pro Sound Arsenal (Adaptive Visibility)
                if proManager.isPro || showArsenal {
                    GlassCard {
                        VStack(alignment: .leading) {
                            Label("Sound Arsenal", systemImage: "speaker.wave.3.fill")
                                .font(.headline)
                                .fontWeight(.semibold)
                                .foregroundColor(proManager.isPro ? .textPrimary : .textMuted)

                            Spacer().frame(height: 12)

                            let lockSuffix = proManager.isPro ? "" : " \u{1F512}"
                            let proSounds = SoundType.proSounds
                            ForEach(Array(stride(from: 0, to: proSounds.count, by: 2)), id: \.self) { i in
                                HStack(spacing: 12) {
                                    let sound = proSounds[i]
                                    SoundTypeButton(
                                        label: sound.rawValue.capitalized + lockSuffix,
                                        selected: config.soundType == sound,
                                        onTap: {
                                            if proManager.isPro {
                                                updateConfig(soundType: sound)
                                                timerManager.previewSound()
                                            } else {
                                                timerManager.previewSound(type: sound)
                                            }
                                        }
                                    )
                                    if i + 1 < proSounds.count {
                                        let sound2 = proSounds[i + 1]
                                        SoundTypeButton(
                                            label: sound2.rawValue.capitalized + lockSuffix,
                                            selected: config.soundType == sound2,
                                            onTap: {
                                                if proManager.isPro {
                                                    updateConfig(soundType: sound2)
                                                    timerManager.previewSound()
                                                } else {
                                                    timerManager.previewSound(type: sound2)
                                                }
                                            }
                                        )
                                    }
                                }
                            }

                            if !proManager.isPro {
                                VStack(alignment: .leading, spacing: 6) {
                                    Text("Tap a sound to preview. Unlock Pro to equip it.")
                                        .font(.caption2)
                                        .foregroundColor(.textMuted)

                                }
                                .padding(.top, 8)
                            }
                        }
                    }
                    .opacity(proManager.isPro ? 1.0 : 0.7)
                    .transition(.move(edge: .top).combined(with: .opacity))
                }
    }


    // Helper to update config with specific field changes
    private func updateConfig(
        minSeconds: Int? = nil,
        maxSeconds: Int? = nil,
        alarmDuration: Int? = nil,
        repeatEnabled: Bool? = nil,
        soundType: SoundType? = nil,
        volume: Float? = nil,
        vibrationEnabled: Bool? = nil,
        useExtendedRange: Bool? = nil,
        voiceEnabled: Bool? = nil,
        voiceGender: VoiceGender? = nil,
        repeatRounds: Int? = nil,
        restSeconds: Int? = nil
    ) {
        let newConfig = TimerConfig(
            minSeconds: minSeconds ?? config.minSeconds,
            maxSeconds: maxSeconds ?? config.maxSeconds,
            alarmDuration: alarmDuration ?? config.alarmDuration,
            hiddenMode: false,
            repeatEnabled: repeatEnabled ?? config.repeatEnabled,
            soundType: soundType ?? config.soundType,
            volume: volume ?? config.volume,
            vibrationEnabled: vibrationEnabled ?? config.vibrationEnabled,
            useExtendedRange: useExtendedRange ?? config.useExtendedRange,
            voiceEnabled: voiceEnabled ?? config.voiceEnabled,
            voiceGender: voiceGender ?? config.voiceGender,
            repeatRounds: repeatRounds ?? config.repeatRounds,
            restSeconds: restSeconds ?? config.restSeconds
        )
        let effectiveUseExtendedRange = useExtendedRange ?? config.useExtendedRange
        persistActiveRangeProfile(
            minSeconds: newConfig.minSeconds,
            maxSeconds: newConfig.maxSeconds,
            useExtendedRange: effectiveUseExtendedRange
        )
        timerManager.updateConfig(newConfig.clamped(isPro: proManager.isPro))
    }

    private func repeatLoopDetailTitle(isPro: Bool) -> String {
        return "Round Selection"
    }

    private func repeatLoopDetailSummary(isPro: Bool, repeatRounds: Int) -> String {
        if !isPro {
            return "Infinite Loop (Pro: set 1–100 rounds)"
        }

        return repeatRounds == 0 ? "Infinite Rounds" : "\(repeatRounds) Rounds"
    }

    private func presentQualifiedTrainingPaywallIfNeeded() {
        guard timerManager.qualifiedTrainingPaywallPending, !proManager.isPro else { return }
        let completedCount = TrainingStatsService.shared.totalSessions
        AnalyticsService.shared.track(
            QualifiedTrainingPaywallAnalytics.eligibleEvent,
            properties: QualifiedTrainingPaywallAnalytics.eligibleProperties(
                completedSessionCount: completedCount
            )
        )
        QualifiedTrainingPaywallStore.markPresented()
        timerManager.consumeQualifiedTrainingPaywallPending()
        presentPaywall(entryPoint: .qualifiedTrainingGate)
    }

    private func presentPaywall(entryPoint: PaywallEntryPoint, feature: String? = nil) {
        let featureName = feature ?? entryPoint.featureGateName
        AnalyticsService.shared.track(
            AnalyticsEvents.featureGateHit,
            properties: [
                AnalyticsProperties.feature: featureName,
            ]
        )
        paywallEntryPoint = entryPoint
        if showSettings || showCustomRange {
            // The paywall sheet is attached to the home view; close Settings
            // first or SwiftUI silently drops the second sheet presentation.
            showSettings = false
            showCustomRange = false
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) {
                showPaywall = true
            }
        } else {
            // Present on the next run loop so the sheet is built with the entry point set above
            // (paywall_viewed was logging entry_point "unknown" when both changed in one update).
            DispatchQueue.main.async {
                showPaywall = true
            }
        }
        Task { @MainActor in
            await AnalyticsService.shared.reloadPaywallExperimentFlagsIfNeeded()
            paywallDefaultToAnnual = AnalyticsService.shared.paywallDefaultAnnualExperimentEnabled()
            paywallValueFramingVariant = AnalyticsService.shared.paywallValueFramingVariant()
        }
    }

    private var currentRangeProfiles: RangeToggleProfiles {
        RangeToggleProfiles(
            freeMinSeconds: storedFreeMinSeconds,
            freeMaxSeconds: storedFreeMaxSeconds,
            extendedMinSeconds: storedExtendedMinSeconds,
            extendedMaxSeconds: storedExtendedMaxSeconds
        )
    }

    private func applyRangeProfiles(_ profiles: RangeToggleProfiles) {
        storedFreeMinSeconds = profiles.freeMinSeconds
        storedFreeMaxSeconds = profiles.freeMaxSeconds
        storedExtendedMinSeconds = profiles.extendedMinSeconds
        storedExtendedMaxSeconds = profiles.extendedMaxSeconds
    }

    private func persistActiveRangeProfile(
        minSeconds: Int,
        maxSeconds: Int,
        useExtendedRange: Bool
    ) {
        if useExtendedRange {
            let sanitized = sanitizedStoredRange(
                minSeconds: minSeconds,
                maxSeconds: maxSeconds,
                maxSecondsLimit: TimerConfig.maxSecondsPro
            )
            storedExtendedMinSeconds = sanitized.min
            storedExtendedMaxSeconds = sanitized.max
        } else {
            let sanitized = sanitizedStoredRange(
                minSeconds: minSeconds,
                maxSeconds: maxSeconds,
                maxSecondsLimit: TimerConfig.maxSecondsFree
            )
            storedFreeMinSeconds = sanitized.min
            storedFreeMaxSeconds = sanitized.max
        }
    }
}


// MARK: - Preset Chip

private struct PresetChip: View {
    let preset: TimerPreset
    let selected: Bool
    let onTap: () -> Void

    private var rangeText: String {
        "\(TimeInterval(preset.minSeconds).formattedDuration) - \(TimeInterval(preset.maxSeconds).formattedDuration)"
    }

    var body: some View {
        Button(action: onTap) {
            VStack(spacing: 2) {
                Text(preset.name)
                    .font(.headline)
                    .foregroundColor(selected ? .accentText : .textPrimary)
                Text(rangeText)
                    .font(.caption2)
                    .foregroundColor(.textSecondary)
            }
            .padding(.horizontal, 18)
            .padding(.vertical, 12)
            .frame(minWidth: 96, minHeight: 64)
            .background(
                RoundedRectangle(cornerRadius: 14)
                    .fill(selected ? Color.accentPrimary.opacity(0.15) : Color.glassBackground)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 14)
                    .stroke(selected ? Color.accentText : Color.glassBorder, lineWidth: selected ? 2 : 1)
            )
        }
        .accessibilityLabel("\(preset.name) preset, \(rangeText)")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

// MARK: - Time Range Sliders

private struct TimeRangeSliders: View {
    let minValue: Int
    let maxValue: Int
    var maxSecondsLimit: Int = TimerConfig.maxSecondsFree
    var enabled: Bool = true
    let onRangeChange: (Int, Int) -> Void

    // Precision nudge step (1 second for fine-tuning)
    private let fineStep = 1
    private let coarseStep = 5
    private let minGap = TimeRangeAdjuster.defaultMinGapSeconds

    private var minSliderUpperBound: Int {
        Swift.max(TimeRangeAdjuster.defaultMinSecondsLimit, maxValue - minGap)
    }

    private var maxSliderLowerBound: Int {
        Swift.min(maxSecondsLimit, minValue + minGap)
    }

    private var minSliderRange: ClosedRange<Double> {
        let lower = Double(TimeRangeAdjuster.defaultMinSecondsLimit)
        let upper = Double(minSliderUpperBound)
        return lower < upper ? lower...upper : lower...(lower + 1)
    }

    private var maxSliderRange: ClosedRange<Double> {
        let lower = Double(maxSliderLowerBound)
        let upper = Double(maxSecondsLimit)
        return lower < upper ? lower...upper : lower...(lower + 1)
    }

    var body: some View {
        VStack(spacing: 16) {
            // Display
            HStack {
                Spacer()
                Text(TimeInterval(minValue).formattedDuration)
                    .font(.title2)
                    .fontWeight(.bold)
                    .foregroundColor(enabled ? .textPrimary : .textMuted)

                Text(" - ")
                    .font(.title2)
                    .foregroundColor(.textSecondary)

                Text(TimeInterval(maxValue).formattedDuration)
                    .font(.title2)
                    .fontWeight(.bold)
                    .foregroundColor(enabled ? .textPrimary : .textMuted)
                Spacer()
            }

            // Min slider with Nudge buttons
            VStack(spacing: 4) {
                Text("Minimum: \(TimeInterval(minValue).formattedDuration)")
                    .font(.caption2)
                    .foregroundColor(.textMuted)

                HStack(spacing: 12) {
                    StepAdjustButton(
                        systemImage: "minus.circle.fill",
                        enabled: enabled && canAdjustMin(by: -coarseStep),
                        accessibilityLabel: "Decrease minimum"
                    ) {
                        adjustMin(by: -coarseStep)
                    }

                    Slider(
                        value: Binding(
                            get: {
                                Double(
                                    Swift.min(
                                        Swift.max(minValue, TimeRangeAdjuster.defaultMinSecondsLimit),
                                        minSliderUpperBound
                                    )
                                )
                            },
                            set: { newValue in
                                let snapped = Int((newValue / Double(coarseStep)).rounded()) * coarseStep
                                adjustMin(to: snapped)
                            }
                        ),
                        in: minSliderRange
                    )
                    .tint(enabled ? .accentPrimary : .textMuted)
                    .accessibilityLabel("Minimum time slider")
                    .accessibilityValue(TimeInterval(minValue).formattedDuration)

                    StepAdjustButton(
                        systemImage: "plus.circle.fill",
                        enabled: enabled && canAdjustMin(by: coarseStep),
                        accessibilityLabel: "Increase minimum"
                    ) {
                        adjustMin(by: coarseStep)
                    }
                }
            }

            // Max slider with Nudge buttons
            VStack(spacing: 4) {
                Text("Maximum: \(TimeInterval(maxValue).formattedDuration)")
                    .font(.caption2)
                    .foregroundColor(.textMuted)

                HStack(spacing: 12) {
                    StepAdjustButton(
                        systemImage: "minus.circle.fill",
                        enabled: enabled && canAdjustMax(by: -coarseStep),
                        accessibilityLabel: "Decrease maximum"
                    ) {
                        adjustMax(by: -coarseStep)
                    }

                    Slider(
                        value: Binding(
                            get: { Double(Swift.min(Swift.max(maxValue, maxSliderLowerBound), maxSecondsLimit)) },
                            set: { newValue in
                                let snapped = Int((newValue / Double(coarseStep)).rounded()) * coarseStep
                                adjustMax(to: snapped)
                            }
                        ),
                        in: maxSliderRange
                    )
                    .tint(enabled ? .accentPrimary : .textMuted)
                    .accessibilityLabel("Maximum time slider")
                    .accessibilityValue(TimeInterval(maxValue).formattedDuration)

                    StepAdjustButton(
                        systemImage: "plus.circle.fill",
                        enabled: enabled && canAdjustMax(by: coarseStep),
                        accessibilityLabel: "Increase maximum"
                    ) {
                        adjustMax(by: coarseStep)
                    }
                }
            }
        }
        .disabled(!enabled)
        .transaction { $0.animation = nil }
    }

    private func adjustMin(by delta: Int) {
        adjustMin(to: minValue + delta)
    }

    private func adjustMin(to newVal: Int) {
        let adjusted = adjustedRangeForMin(newValue: newVal)
        applyAdjustedRangeIfChanged(adjusted)
    }

    private func adjustMax(by delta: Int) {
        adjustMax(to: maxValue + delta)
    }

    private func adjustMax(to newVal: Int) {
        let adjusted = adjustedRangeForMax(newValue: newVal)
        applyAdjustedRangeIfChanged(adjusted)
    }

    private func canAdjustMin(by delta: Int) -> Bool {
        let adjusted = adjustedRangeForMin(newValue: minValue + delta)
        return adjusted.min != minValue || adjusted.max != maxValue
    }

    private func canAdjustMax(by delta: Int) -> Bool {
        let adjusted = adjustedRangeForMax(newValue: maxValue + delta)
        return adjusted.min != minValue || adjusted.max != maxValue
    }

    private func adjustedRangeForMin(newValue: Int) -> (min: Int, max: Int) {
        TimeRangeAdjuster.adjustForMinChange(
            currentMinSeconds: minValue,
            currentMaxSeconds: maxValue,
            newMinSeconds: Swift.max(TimeRangeAdjuster.defaultMinSecondsLimit, newValue),
            maxSecondsLimit: maxSecondsLimit
        )
    }

    private func adjustedRangeForMax(newValue: Int) -> (min: Int, max: Int) {
        TimeRangeAdjuster.adjustForMaxChange(
            currentMinSeconds: minValue,
            currentMaxSeconds: maxValue,
            newMaxSeconds: Swift.max(TimeRangeAdjuster.defaultMinSecondsLimit + minGap, newValue),
            maxSecondsLimit: maxSecondsLimit
        )
    }

    private func applyAdjustedRangeIfChanged(_ adjusted: (min: Int, max: Int)) {
        guard adjusted.min != minValue || adjusted.max != maxValue else { return }
        onRangeChange(adjusted.min, adjusted.max)
    }
}

private struct StepAdjustButton: View {
    let systemImage: String
    let enabled: Bool
    let accessibilityLabel: String
    let action: () -> Void

    var body: some View {
        Button(action: action) {
            Image(systemName: systemImage)
                .font(.title3)
                .fontWeight(.bold)
                .foregroundColor(enabled ? .accentPrimary : .textMuted)
                .padding(8)
                .background(
                    Circle()
                        .fill(enabled ? Color.accentPrimary.opacity(0.12) : Color.glassBackground)
                )
                .overlay(
                    Circle()
                        .stroke(enabled ? Color.accentPrimary.opacity(0.6) : Color.glassBorder, lineWidth: 1)
                )
        }
        .disabled(!enabled)
        .accessibilityLabel(accessibilityLabel)
    }
}

// MARK: - Duration Chip

private struct DurationChip: View {
    let duration: Int
    let selected: Bool
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            Text("\(duration)s")
                .font(.subheadline)
                .lineLimit(1)
                .minimumScaleFactor(0.6)
                .foregroundColor(selected ? .accentPrimary : .textSecondary)
                .frame(maxWidth: .infinity)
                .padding(.vertical, 8)
                .background(
                    RoundedRectangle(cornerRadius: 8)
                        .fill(selected ? Color.accentPrimary.opacity(0.2) : Color.glassBackground)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 8)
                        .stroke(selected ? Color.accentPrimary : Color.glassBorder, lineWidth: 1)
                )
        }
        .accessibilityLabel("\(duration) seconds")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

// MARK: - Sound Type Button

private struct SoundTypeButton: View {
    let label: String
    var systemImage: String = ""
    let selected: Bool
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            HStack(spacing: 8) {
                Image(systemName: "checkmark.circle.fill")
                    .font(.body.weight(.bold))
                    .foregroundColor(.accentText)
                    .opacity(selected ? 1 : 0)
                    .frame(width: 20)

                if systemImage.isEmpty {
                    Text(label)
                        .font(.body)
                } else {
                    Label(label, systemImage: systemImage)
                        .font(.body)
                }

                Spacer(minLength: 0)
            }
            .foregroundColor(selected ? .accentPrimary : .textPrimary)
            .padding(.horizontal, 14)
            .padding(.vertical, 12)
            .frame(maxWidth: .infinity)
            .background(
                RoundedRectangle(cornerRadius: 12)
                    .fill(selected ? Color.accentPrimary.opacity(0.15) : Color.glassBackground)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 12)
                    .stroke(selected ? Color.accentPrimary : Color.glassBorder, lineWidth: selected ? 2 : 1)
            )
        }
        .accessibilityLabel("\(label) sound")
        .accessibilityAddTraits(selected ? .isSelected : [])
    }
}

// MARK: - Volume Slider

private struct VolumeSliderView: View {
    let value: Float
    let onChanged: (Float) -> Void
    var onSliding: ((Float) -> Void)?
    var systemImage: String = "speaker.wave.3.fill"

    var body: some View {
        VStack {
            HStack {
                Label("Volume", systemImage: systemImage)
                    .font(.subheadline)
                    .foregroundColor(.textSecondary)

                Spacer()

                Text("\(Int(value * 100))%")
                    .font(.subheadline)
                    .foregroundColor(.textPrimary)
            }

            Slider(
                value: Binding(
                    get: { Double(value) },
                    set: { newValue in
                        onSliding?(Float(newValue))
                    }
                ),
                in: 0...1,
                onEditingChanged: { editing in
                    if !editing {
                        onChanged(value)
                    }
                }
            )
            .tint(.accentPrimary)
        }
        .transaction { $0.animation = nil } // Completely disable all animations
    }
}

#Preview {
    NavigationStack {
        TimerSetupScreen()
            .environmentObject(TimerManager())
            .environmentObject(ProManager.shared)
            .environment(DeepLinkRouter())
    }
}
