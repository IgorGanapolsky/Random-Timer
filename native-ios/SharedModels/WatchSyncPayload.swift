import Foundation

/// What the iPhone tells the watch: the timer you set up and whether Pro is unlocked.
struct WatchSyncPayload: Equatable, Sendable {
    let config: TimerConfig
    let isPro: Bool

    private static let configKey = "config"
    private static let isProKey = "isPro"

    init(config: TimerConfig, isPro: Bool) {
        self.config = config.clamped(isPro: isPro)
        self.isPro = isPro
    }

    init?(applicationContext: [String: Any]) {
        guard let data = applicationContext[Self.configKey] as? Data,
              let config = try? JSONDecoder().decode(TimerConfig.self, from: data),
              let isPro = applicationContext[Self.isProKey] as? Bool else { return nil }
        self.init(config: config, isPro: isPro)
    }

    var applicationContext: [String: Any] {
        guard let data = try? JSONEncoder().encode(config) else { return [:] }
        return [Self.configKey: data, Self.isProKey: isPro]
    }
}

/// What the watch does with what it knows about the iPhone app.
enum WatchPhoneUpdate: Equatable {
    case apply(WatchSyncPayload)
    /// The iPhone app is gone.
    case forget
    case nothing

    /// `delivered`: this context came from the iPhone while the watch app was running.
    init(context: [String: Any], delivered: Bool, companionInstalled: Bool) {
        guard companionInstalled || delivered else {
            self = .forget
            return
        }
        self = WatchSyncPayload(applicationContext: context).map(Self.apply) ?? .nothing
    }
}

extension TimerConfig {
    /// A copy with another range, kept valid and inside what the user may use.
    func withRange(minSeconds: Int, maxSeconds: Int, repeatEnabled: Bool, isPro: Bool) -> TimerConfig {
        TimerConfig(
            minSeconds: minSeconds,
            maxSeconds: maxSeconds,
            alarmDuration: alarmDuration,
            hiddenMode: hiddenMode,
            repeatEnabled: repeatEnabled,
            soundType: soundType,
            volume: volume,
            vibrationEnabled: vibrationEnabled,
            useExtendedRange: maxSeconds > Self.maxSecondsFree,
            voiceEnabled: voiceEnabled,
            voiceGender: voiceGender,
            repeatRounds: repeatRounds,
            restSeconds: restSeconds
        ).clamped(isPro: isPro)
    }

    /// The timer a drill stands for, the same as on the iPhone home screen.
    init(preset: TimerPreset) {
        self.init(
            minSeconds: preset.minSeconds,
            maxSeconds: preset.maxSeconds,
            alarmDuration: preset.kind.alarmDuration,
            repeatEnabled: true,
            restSeconds: preset.kind.restSeconds
        )
    }

    var rangeText: String { "\(minDuration.formattedDuration) - \(maxDuration.formattedDuration)" }
}
