import SwiftUI

/// What the user decided about sending usage data and crash reports. Nothing is sent until they agree.
enum UsageDataChoice: String {
    case notAsked
    case allowed
    case declined

    static let defaultsKey = "usage_data_choice"

    static func load(from defaults: UserDefaults = .standard) -> UsageDataChoice {
        defaults.string(forKey: defaultsKey).flatMap(UsageDataChoice.init(rawValue:)) ?? .notAsked
    }

    func save(to defaults: UserDefaults = .standard) {
        defaults.set(rawValue, forKey: Self.defaultsKey)
    }

    private static var isDebugBuild: Bool {
        #if DEBUG
        return true
        #else
        return false
        #endif
    }

    /// Debug builds skip the question so that UI tests start on the home screen;
    /// `-show-usage-data-question` brings it back.
    static func shouldAsk(
        choice: UsageDataChoice = .load(),
        isDebugBuild: Bool = isDebugBuild,
        arguments: [String] = ProcessInfo.processInfo.arguments
    ) -> Bool {
        guard choice == .notAsked else { return false }
        return !isDebugBuild || arguments.contains("-show-usage-data-question")
    }

    @MainActor
    static func apply(allowed: Bool) {
        (allowed ? UsageDataChoice.allowed : .declined).save()
        CrashReportingService.shared.setCollectionAllowed(allowed)
        AnalyticsService.shared.setCollectionAllowed(allowed)
    }
}

enum UsageDataCopy {
    static let title = "Share usage data?"
    static let message = """
    It helps us fix crashes and improve the timer. If you agree, the app sends how you use it, purchase steps, \
    crash reports, your phone model and an approximate location based on your internet address.
    """
    static let changeLater = "The timer works the same either way. You can change this in Settings."
    static let allow = "Share"
    static let decline = "Don't Share"
    static let settingTitle = "Share usage data"
    static let settingDetail = "Usage and crash reports that help us improve the timer."
    static let privacyPolicy = "https://igorganapolsky.github.io/Random-Timer/privacy-policy/"
}

struct UsageDataQuestionView: View {
    let onAnswer: (Bool) -> Void

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                Text(UsageDataCopy.title)
                    .font(.title2.bold())
                    .foregroundColor(.textPrimary)
                    .accessibilityAddTraits(.isHeader)
                Text(UsageDataCopy.message)
                    .foregroundColor(.textPrimary)
                Text(UsageDataCopy.changeLater)
                    .foregroundColor(.textSecondary)
                UsageDataPolicyLink()

                SecondaryButton(title: UsageDataCopy.allow) { onAnswer(true) }
                    .accessibilityIdentifier("usage_data_allow")
                SecondaryButton(title: UsageDataCopy.decline) { onAnswer(false) }
                    .accessibilityIdentifier("usage_data_decline")
            }
            .padding(24)
        }
        .background(Color.backgroundDark.ignoresSafeArea())
        .presentationDetents([.large])
        .interactiveDismissDisabled()
    }
}

struct UsageDataSettingCard: View {
    @AppStorage(UsageDataChoice.defaultsKey) private var stored = UsageDataChoice.notAsked.rawValue

    var body: some View {
        GlassCard {
            VStack(alignment: .leading, spacing: 8) {
                Toggle(isOn: Binding(
                    get: { stored == UsageDataChoice.allowed.rawValue },
                    set: { UsageDataChoice.apply(allowed: $0) }
                )) {
                    Text(UsageDataCopy.settingTitle)
                        .font(.headline)
                        .foregroundColor(.textPrimary)
                }
                .accessibilityIdentifier("usage_data_toggle")
                Text(UsageDataCopy.settingDetail)
                    .font(.caption)
                    .foregroundColor(.textSecondary)
                UsageDataPolicyLink()
            }
        }
    }
}

private struct UsageDataPolicyLink: View {
    var body: some View {
        if let url = URL(string: UsageDataCopy.privacyPolicy) {
            Link("Privacy Policy", destination: url)
                .font(.footnote)
        }
    }
}
