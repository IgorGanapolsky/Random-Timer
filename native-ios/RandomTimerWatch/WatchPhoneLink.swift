import WatchConnectivity

/// Receives the timer settings and Pro status that the iPhone app sends.
@MainActor
final class WatchPhoneLink: NSObject {
    var onPayload: ((WatchSyncPayload) -> Void)?
    var onCompanionRemoved: (() -> Void)?

    func activate() {
        guard WCSession.isSupported() else { return }
        let session = WCSession.default
        if session.delegate !== self { session.delegate = self }
        if session.activationState == .notActivated {
            session.activate()
        } else {
            refresh()
        }
    }

    private func refresh() {
        let session = WCSession.default
        guard session.activationState == .activated else { return }
        // Missing connectivity is not an uninstall. Use the cached context even offline.
        guard session.isCompanionAppInstalled else {
            onCompanionRemoved?()
            return
        }
        // Read after the actor hop so a delayed callback cannot overwrite newer settings.
        guard let payload = WatchSyncPayload(applicationContext: session.receivedApplicationContext) else { return }
        onPayload?(payload)
    }
}

extension WatchPhoneLink: WCSessionDelegate {
    nonisolated func session(
        _ session: WCSession,
        activationDidCompleteWith activationState: WCSessionActivationState,
        error: (any Error)?
    ) {
        guard activationState == .activated else { return }
        Task { @MainActor in refresh() }
    }

    nonisolated func sessionCompanionAppInstalledDidChange(_ session: WCSession) {
        Task { @MainActor in refresh() }
    }

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext applicationContext: [String: Any]) {
        Task { @MainActor in refresh() }
    }
}
