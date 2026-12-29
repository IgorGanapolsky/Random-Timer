import WatchConnectivity

/// Keeps the Apple Watch app on the same timer settings and Pro status as the iPhone.
@MainActor
final class WatchSyncService: NSObject {
    static let shared = WatchSyncService()

    private var latest: WatchSyncPayload?

    func activate() {
        guard WCSession.isSupported() else { return }
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    func send(config: TimerConfig, isPro: Bool) {
        latest = WatchSyncPayload(config: config, isPro: isPro)
        pushLatest()
    }

    /// The watch gets the last value even if its app isn't open. watchOS drops values that didn't change.
    private func pushLatest() {
        guard WCSession.isSupported(), let latest else { return }
        let session = WCSession.default
        guard session.activationState == .activated, session.isPaired, session.isWatchAppInstalled else { return }
        try? session.updateApplicationContext(latest.applicationContext)
    }
}

extension WatchSyncService: WCSessionDelegate {
    nonisolated func session(
        _ session: WCSession,
        activationDidCompleteWith activationState: WCSessionActivationState,
        error: (any Error)?
    ) {
        Task { @MainActor in pushLatest() }
    }

    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}

    /// The user switched to another watch.
    nonisolated func sessionDidDeactivate(_ session: WCSession) {
        WCSession.default.activate()
    }

    /// The watch app was installed, or a watch was paired.
    nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
        Task { @MainActor in pushLatest() }
    }
}
