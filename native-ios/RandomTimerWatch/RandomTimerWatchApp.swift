import SwiftUI
import WatchKit

@main
struct RandomTimerWatchApp: App {
    @WKApplicationDelegateAdaptor private var appDelegate: WatchAppDelegate
    @Environment(\.scenePhase) private var scenePhase
    private let model = WatchTimerModel.shared

    var body: some Scene {
        WindowGroup {
            Group {
                if let session = model.session {
                    WatchTimerScreen(model: model, session: session)
                } else {
                    WatchHomeScreen(model: model)
                }
            }
            .preferredColorScheme(.dark)
        }
        .onChange(of: scenePhase) { _, phase in
            if phase == .active { model.appBecameActive() }
        }
    }
}

final class WatchAppDelegate: NSObject, WKApplicationDelegate {
    func applicationDidFinishLaunching() {
        WatchTimerModel.shared.launch()
    }

    /// watchOS restarted the app after a crash while a drill was running.
    func handleActiveWorkoutRecovery() {
        WatchTimerModel.shared.launch()
    }
}
