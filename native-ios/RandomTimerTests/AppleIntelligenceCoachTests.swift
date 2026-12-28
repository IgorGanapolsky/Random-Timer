import XCTest
@testable import RandomTimer

final class AppleIntelligenceCoachTests: XCTestCase {
    func testPreferredBackendPrefersPCCThenOnDevice() {
        XCTAssertEqual(
            AppleIntelligenceCoach.preferredBackend(
                pccRuntimeAvailable: true,
                onDeviceRuntimeAvailable: true
            ),
            .privateCloudCompute
        )
        XCTAssertEqual(
            AppleIntelligenceCoach.preferredBackend(
                pccRuntimeAvailable: false,
                onDeviceRuntimeAvailable: true
            ),
            .onDevice
        )
        XCTAssertEqual(
            AppleIntelligenceCoach.preferredBackend(
                pccRuntimeAvailable: false,
                onDeviceRuntimeAvailable: false
            ),
            .staticFallback
        )
    }

    func testPromptIncludesSessionStats() {
        let prompt = AppleIntelligenceCoach.prompt(
            for: .init(totalSessions: 4, currentStreak: 2, lastDurationSeconds: 90)
        )
        XCTAssertTrue(prompt.contains("4"))
        XCTAssertTrue(prompt.contains("2"))
        XCTAssertTrue(prompt.contains("90"))
    }

    func testSanitizeTrimsQuotesAndCapsLength() {
        let long = (0..<40).map { "word\($0)" }.joined(separator: " ")
        let sanitized = AppleIntelligenceCoach.sanitizeModelOutput("\"\(long)\"")
        XCTAssertFalse(sanitized.contains("\""))
        XCTAssertLessThanOrEqual(sanitized.split(separator: " ").count, 18)
    }

    func testFallbackEncouragesQualifiedTraining() {
        let tip = AppleIntelligenceCoach.fallbackTip(
            for: .init(totalSessions: 0, currentStreak: 0, lastDurationSeconds: nil)
        )
        XCTAssertEqual(tip.backend, .staticFallback)
        XCTAssertTrue(tip.text.lowercased().contains("three") || tip.text.lowercased().contains("rep"))
    }

    func testPaywallAnnualSavingsAndMonthlyEquivalent() {
        XCTAssertEqual(
            paywallAnnualSavingsPercent(
                annualPrice: Decimal(string: "29.99")!,
                monthlyPrice: Decimal(string: "3.99")!
            ),
            37
        )
        XCTAssertNil(
            paywallAnnualSavingsPercent(
                annualPrice: Decimal(string: "60.00")!,
                monthlyPrice: Decimal(string: "3.99")!
            )
        )
        let equivalent = paywallAnnualMonthlyEquivalent(
            annualPrice: Decimal(string: "29.99")!,
            style: .currency(code: "USD").locale(Locale(identifier: "en_US"))
        )
        XCTAssertEqual(equivalent, "About $2.50/month")
    }

    @MainActor
    func testDrillShareMessageIncludesStatsAndStoreLink() {
        let message = ActiveTimerScreen.drillShareMessage(
            rangeText: "5s - 15s",
            totalSessions: 7,
            currentStreak: 3
        )
        XCTAssertTrue(message.contains("5s - 15s"))
        XCTAssertTrue(message.contains("7 drills logged"))
        XCTAssertTrue(message.contains("3-day streak"))
        XCTAssertTrue(message.contains("https://apps.apple.com/us/app/random-tactical-timer/id6758355312"))
    }
}
