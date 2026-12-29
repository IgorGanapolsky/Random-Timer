import WatchConnectivity

/// Receives the timer settings and Pro status that the iPhone app sends.
@MainActor
final class WatchPhoneLink: NSObject {
    var onPayload: ((WatchSyncPayload) -> Void)?

    func activate() {
        WCSession.default.delegate = self
        WCSession.default.activate()
    }

    private nonisolated func receive(_ context: [String: Any]) {
        guard let payload = WatchSyncPayload(applicationContext: context) else { return }
        Task { @MainActor in onPayload?(payload) }
    }
}

extension WatchPhoneLink: WCSessionDelegate {
    nonisolated func session(
        _ session: WCSession,
        activationDidCompleteWith activationState: WCSessionActivationState,
        error: (any Error)?
    ) {
        receive(session.receivedApplicationContext)
    }

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext applicationContext: [String: Any]) {
        receive(applicationContext)
    }
}
