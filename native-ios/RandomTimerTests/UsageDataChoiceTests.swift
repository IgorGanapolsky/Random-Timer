import XCTest
@testable import RandomTimer

@MainActor
final class UsageDataChoiceTests: XCTestCase {
    private var saved: String?

    override func setUp() async throws {
        saved = UserDefaults.standard.string(forKey: UsageDataChoice.defaultsKey)
        UserDefaults.standard.removeObject(forKey: UsageDataChoice.defaultsKey)
    }

    override func tearDown() async throws {
        UserDefaults.standard.set(saved, forKey: UsageDataChoice.defaultsKey)
    }

    func testNothingIsAllowedBeforeTheUserAnswers() {
        XCTAssertEqual(UsageDataChoice.load(), .notAsked)
        AnalyticsService.shared.initialize()
        XCTAssertFalse(AnalyticsService.shared.isCollecting)
    }

    func testStoreBuildsAskOnceUntilAnswered() {
        XCTAssertTrue(UsageDataChoice.shouldAsk(choice: .notAsked, isDebugBuild: false, arguments: []))
        XCTAssertFalse(UsageDataChoice.shouldAsk(choice: .allowed, isDebugBuild: false, arguments: []))
        XCTAssertFalse(UsageDataChoice.shouldAsk(choice: .declined, isDebugBuild: false, arguments: []))
    }

    func testDebugBuildsAskOnlyWithTheLaunchArgument() {
        XCTAssertFalse(UsageDataChoice.shouldAsk(choice: .notAsked, isDebugBuild: true, arguments: []))
        XCTAssertTrue(UsageDataChoice.shouldAsk(
            choice: .notAsked,
            isDebugBuild: true,
            arguments: ["-show-usage-data-question"]
        ))
    }

    func testDecliningIsRememberedAndStopsCollection() {
        UsageDataChoice.apply(allowed: false)
        XCTAssertEqual(UsageDataChoice.load(), .declined)
        XCTAssertFalse(AnalyticsService.shared.isCollecting)
    }

    func testFirstCompletedTimerIsRememberedWithoutSharing() {
        let key = "has_first_completed"
        let before = UserDefaults.standard.bool(forKey: key)
        defer { UserDefaults.standard.set(before, forKey: key) }
        UserDefaults.standard.set(false, forKey: key)

        UsageDataChoice.apply(allowed: false)
        AnalyticsService.shared.trackFirstTimerCompletedIfNeeded()

        XCTAssertTrue(UserDefaults.standard.bool(forKey: key))
    }

    func testScreenRecordingIsOff() {
        XCTAssertFalse(PostHogAnalyticsConfigFactory.make(apiKey: "phc_test", isInternalUser: false).sessionReplay)
    }
}
