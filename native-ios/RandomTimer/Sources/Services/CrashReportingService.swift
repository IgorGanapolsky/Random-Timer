import Foundation
import FirebaseCore
import FirebaseCrashlytics

/// Crash reporting service using Firebase Crashlytics
@MainActor
final class CrashReportingService {
    static let shared = CrashReportingService()

    private init() {}

    /// Info.plist turns automatic collection off; this turns it on only when the user agreed.
    func initialize() {
        setCollectionAllowed(UsageDataChoice.load() == .allowed)
    }

    func setCollectionAllowed(_ allowed: Bool) {
        guard FirebaseApp.app() != nil else { return }
        Crashlytics.crashlytics().setCrashlyticsCollectionEnabled(allowed)
        if !allowed {
            Crashlytics.crashlytics().deleteUnsentReports()
        }
    }

    func setUserId(_ userId: String) {
        Crashlytics.crashlytics().setUserID(userId)
    }

    func log(_ message: String) {
        Crashlytics.crashlytics().log(message)
    }

    func setCustomValue(_ value: Any?, forKey key: String) {
        Crashlytics.crashlytics().setCustomValue(value, forKey: key)
    }

    func record(error: Error) {
        Crashlytics.crashlytics().record(error: error)
    }

    func sendUnsentReports() {
        Crashlytics.crashlytics().sendUnsentReports()
    }
}
