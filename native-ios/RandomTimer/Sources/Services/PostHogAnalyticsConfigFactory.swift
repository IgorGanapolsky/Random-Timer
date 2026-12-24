import Foundation
#if canImport(PostHog)
import PostHog
#endif

/// Builds PostHog iOS SDK config shared by `AnalyticsService` (parity with Android `PostHogAnalyticsConfigFactory`).
enum PostHogAnalyticsConfigFactory {
    private static let posthogHost = "https://us.i.posthog.com"

#if canImport(PostHog)
    static func make(apiKey: String, isInternalUser: Bool) -> PostHogConfig {
        let config = PostHogConfig(apiKey: apiKey, host: posthogHost)
        config.captureApplicationLifecycleEvents = false
        config.captureScreenViews = false
        config.errorTrackingConfig.autoCapture = !isInternalUser
        // The question the user answers doesn't mention screen recordings, so there are none.
        config.sessionReplay = false
        return config
    }
#endif
}
