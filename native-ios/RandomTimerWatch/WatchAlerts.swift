import UserNotifications

/// Gives the signals as notifications when no workout keeps the app running.
@MainActor
final class WatchAlerts: NSObject {
    /// watchOS keeps at most 64 waiting notifications per app.
    private static let limit = 60

    private var latest: Task<Void, Never>?

    override init() {
        super.init()
        UNUserNotificationCenter.current().delegate = self
    }

    func schedule(_ session: WatchTimerSession) {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--no-alerts") { return }
        #endif
        cancel()
        latest = Task {
            let allowed = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
            guard allowed == true else { return }
            for (index, item) in session.upcomingEvents(limit: Self.limit).enumerated() {
                guard !Task.isCancelled else { return }
                let delay = item.date.timeIntervalSinceNow
                guard delay > 0 else { continue }
                let content = UNMutableNotificationContent()
                content.title = Self.title(item.event, config: session.config)
                content.sound = .default
                let trigger = UNTimeIntervalNotificationTrigger(timeInterval: delay, repeats: false)
                try? await UNUserNotificationCenter.current().add(
                    UNNotificationRequest(identifier: "signal-\(index)", content: content, trigger: trigger)
                )
            }
            // Cancelled while the last one was being added.
            if Task.isCancelled { UNUserNotificationCenter.current().removeAllPendingNotificationRequests() }
        }
    }

    func cancel() {
        latest?.cancel()
        latest = nil
        let center = UNUserNotificationCenter.current()
        center.removeAllPendingNotificationRequests()
        center.removeAllDeliveredNotifications()
    }

    private static func title(_ event: WatchTimerSession.Event, config: TimerConfig) -> String {
        switch event {
        case .signal(let round): config.restSeconds > 0 ? "Round \(round) is over" : "Go!"
        case .restOver(let round): "Round \(round) starts"
        case .finished: "Done"
        }
    }
}

extension WatchAlerts: UNUserNotificationCenterDelegate {
    /// On screen the app taps the wrist itself.
    nonisolated func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification
    ) async -> UNNotificationPresentationOptions {
        []
    }
}
