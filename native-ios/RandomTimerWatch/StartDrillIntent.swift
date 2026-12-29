import AppIntents

/// Starts a drill from Siri, Shortcuts or the Action button on Apple Watch Ultra.
struct StartDrillIntent: AppIntent {
    static let title: LocalizedStringResource = "Start a Drill"
    static let description = IntentDescription("Starts a random timer drill on your Apple Watch.")
    static let openAppWhenRun = true

    @Parameter(title: "Drill")
    var drill: DrillChoice

    init() {}

    @MainActor
    func perform() async throws -> some IntentResult & ProvidesDialog {
        let model = WatchTimerModel.shared
        model.launch()
        if let current = model.session, current.phase != .finished {
            return .result(dialog: "You already have a drill. Your timer is unchanged.")
        }
        if let preset = TimerPreset.defaults.first(where: { $0.id == drill.rawValue }) {
            model.start(preset: preset)
        } else {
            model.startOwnTimer()
        }
        return .result(dialog: "Drill started.")
    }
}

/// The same ids as `TimerPreset`, spelled out because Siri reads them when the app is built.
enum DrillChoice: String, AppEnum {
    case own
    case reaction
    case shadowboxing
    case grappling
    case boxing
    case mma

    static let typeDisplayRepresentation: TypeDisplayRepresentation = "Drill"
    static let caseDisplayRepresentations: [DrillChoice: DisplayRepresentation] = [
        .own: "My timer",
        .reaction: "Reaction",
        .shadowboxing: "Shadowboxing",
        .grappling: "Grappling",
        .boxing: "Boxing",
        .mma: "MMA",
    ]
}

struct WatchShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(
            intent: StartDrillIntent(),
            phrases: ["Start \(\.$drill) in \(.applicationName)", "Start a drill in \(.applicationName)"],
            shortTitle: "Start a Drill",
            systemImageName: "timer"
        )
    }
}
