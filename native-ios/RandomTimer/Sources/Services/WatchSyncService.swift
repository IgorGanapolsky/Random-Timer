import WatchConnectivity

/// Keeps the Apple Watch app on the same timer settings and Pro status as the iPhone.
@MainActor
final class WatchSyncService: NSObject {
    static let shared = WatchSyncService()

    private var latest: WatchSyncPayload?
    private var lastSubmitted: WatchSyncPayload?
    private var pending: Task<Void, Never>?

    /// Foregrounding retries activation or a previously failed submission.
    func activate() {
        guard WCSession.isSupported() else { return }
        let session = WCSession.default
        if session.delegate !== self { session.delegate = self }
        if session.activationState == .notActivated {
            session.activate()
        } else {
            flush()
        }
    }

    func send(config: TimerConfig, isPro: Bool) {
        guard WCSession.isSupported() else { return }
        let payload = WatchSyncPayload(config: config, isPro: isPro)
        guard payload != latest || pending == nil else { return }
        latest = payload
        pending?.cancel()
        pending = nil
        guard latest != lastSubmitted else { return }
        // Coalesce slider events. Never capture a selection in a delayed callback.
        pending = Task {
            try? await Task.sleep(for: .milliseconds(250))
            guard !Task.isCancelled else { return }
            self.pending = nil
            self.pushLatest()
        }
    }

    /// Submit the newest settings before suspension, or after a watch switch.
    func flush(reset: Bool = false) {
        pending?.cancel()
        pending = nil
        if reset { lastSubmitted = nil }
        pushLatest()
    }

    private func pushLatest() {
        guard WCSession.isSupported(), let latest, latest != lastSubmitted else { return }
        let session = WCSession.default
        guard session.activationState == .activated, session.isPaired, session.isWatchAppInstalled else { return }
        let context = latest.applicationContext
        guard !context.isEmpty else { return }
        do {
            try session.updateApplicationContext(context)
            lastSubmitted = latest
        } catch {
            // Keep the newest payload eligible for the next foreground or connection change.
            lastSubmitted = nil
        }
    }
}

extension WatchSyncService: WCSessionDelegate {
    nonisolated func session(
        _ session: WCSession,
        activationDidCompleteWith activationState: WCSessionActivationState,
        error: (any Error)?
    ) {
        guard activationState == .activated else { return }
        Task { @MainActor in flush(reset: true) }
    }

    nonisolated func sessionDidBecomeInactive(_ session: WCSession) {}

    nonisolated func sessionDidDeactivate(_ session: WCSession) {
        session.activate()
    }

    nonisolated func sessionWatchStateDidChange(_ session: WCSession) {
        Task { @MainActor in flush(reset: true) }
    }
}
