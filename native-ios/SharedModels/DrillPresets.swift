import Foundation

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
        TimerPreset(id: "reaction", name: "Reaction", minSeconds: 5, maxSeconds: 15, kind: .signals),
        TimerPreset(id: "shadowboxing", name: "Shadowboxing", minSeconds: 10, maxSeconds: 30, kind: .signals),
        TimerPreset(id: "grappling", name: "Grappling", minSeconds: 15, maxSeconds: 45, kind: .signals),
        TimerPreset(id: "boxing", name: "Boxing", minSeconds: 120, maxSeconds: 180, kind: .rounds),
        TimerPreset(id: "mma", name: "MMA", minSeconds: 180, maxSeconds: 300, kind: .rounds),
    ]

    /// One line on how the drill works with the current settings.
    func summary(config: TimerConfig) -> String {
        guard config.repeatEnabled, config.restSeconds > 0 else { return kind.summary }
        return "\(kind.summary) Rest \(TimeInterval(config.restSeconds).formattedDuration), then go again."
    }
}
