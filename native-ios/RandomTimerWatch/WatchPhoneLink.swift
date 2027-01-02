import WatchConnectivity

/// Receives the timer settings and Pro status that the iPhone app sends.
@MainActor
final class WatchPhoneLink: NSObject {
    var onPayload: ((WatchSyncPayload) -> Void)?
    var onCompanionRemoved: (() -> Void)?

    /// The iPhone app sent something since the watch app was opened, so it is installed.
    private var delivered = false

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
        // Read after the actor hop so a delayed callback cannot overwrite newer settings.
        switch WatchPhoneUpdate(
            context: session.receivedApplicationContext,
            delivered: delivered,
            companionInstalled: session.isCompanionAppInstalled
        ) {
        case .apply(let payload): onPayload?(payload)
        case .forget: onCompanionRemoved?()
        case .nothing: break
        }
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
        let installed = session.isCompanionAppInstalled
        Task { @MainActor in
            if !installed { delivered = false }
            refresh()
        }
    }

    nonisolated func session(_ session: WCSession, didReceiveApplicationContext applicationContext: [String: Any]) {
        Task { @MainActor in
            delivered = true
            refresh()
        }
    }
}
