import UserNotifications

/// Gives the signals as notifications when no workout keeps the app running.
@MainActor
final class WatchAlerts: NSObject {
    private static let batchKey = "watch.pendingCueBatch"

    private var latest: Task<Void, Never>?

    override init() {
        super.init()
        UNUserNotificationCenter.current().delegate = self
    }

    /// Asks to send notifications if the user has not answered yet.
    func askPermission() async -> Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--no-alerts") { return false }
        #endif
        let allowed = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound])
        return allowed == true
    }

    func schedule(_ session: WatchTimerSession) {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--no-alerts") { return }
        #endif
        cancel()
        guard !session.isPaused, session.phase != .finished else { return }
        let batch = WatchCueBatch()
        UserDefaults.standard.set(batch.id.uuidString, forKey: Self.batchKey)
        latest = Task {
            guard !Task.isCancelled else { return }
            guard await askPermission(), !Task.isCancelled else { return }
            for (index, item) in session.upcomingEvents(limit: WatchCueBatch.limit).enumerated() {
                guard !Task.isCancelled else { return }
                let delay = item.date.timeIntervalSinceNow
                guard delay > 0 else { continue }
                let content = UNMutableNotificationContent()
                content.title = Self.title(item.event, config: session.config)
                content.sound = .default
                let trigger = UNTimeIntervalNotificationTrigger(timeInterval: delay, repeats: false)
                let identifier = batch.identifier(index)
                try? await UNUserNotificationCenter.current().add(
                    UNNotificationRequest(identifier: identifier, content: content, trigger: trigger)
                )
                // A late add can complete after Stop, Pause or a fresh schedule.
                // Remove only the old request, never its replacement.
                if Task.isCancelled {
                    remove([identifier])
                    return
                }
            }
        }
    }

    func cancel() {
        latest?.cancel()
        latest = nil
        let defaults = UserDefaults.standard
        guard let rawID = defaults.string(forKey: Self.batchKey),
              let id = UUID(uuidString: rawID) else { return }
        defaults.removeObject(forKey: Self.batchKey)
        remove(WatchCueBatch(id: id).identifiers)
    }

    private func remove(_ identifiers: [String]) {
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: identifiers)
        center.removeDeliveredNotifications(withIdentifiers: identifiers)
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
