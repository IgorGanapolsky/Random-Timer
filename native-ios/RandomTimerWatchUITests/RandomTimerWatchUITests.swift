import XCTest

/// Runs the watch app on a simulator the way a user would, and keeps a picture of each screen.
@MainActor
final class RandomTimerWatchUITests: XCTestCase {
    private let app = XCUIApplication()

    override func setUp() async throws {
        continueAfterFailure = false
        // Health and notification prompts would cover the app.
        app.launchArguments = ["--reset", "--no-health", "--no-alerts"]
    }

    func testReactionDrillSignalsPausesAndEnds() {
        app.launch()
        XCTAssertTrue(app.buttons["start_own_timer"].waitForExistence(timeout: 20))
        picture("1-home")

        tap(app.buttons["drill_reaction"])
        let phase = app.staticTexts["phase"]
        XCTAssertTrue(phase.waitForExistence(timeout: 5))
        XCTAssertEqual(phase.label, "Get ready")
        picture("2-round")

        app.buttons["pause"].tap()
        wait(for: phase, label: "Paused", timeout: 3)
        picture("3-paused")
        app.buttons["pause"].tap()

        // Reaction is 5 to 10 seconds.
        wait(for: phase, label: "Go!", timeout: 15)
        XCTAssertTrue(app.buttons["silence"].exists)
        picture("4-signal")

        let round = app.staticTexts["round"]
        wait(for: round, label: "Round 2", timeout: 15)
        app.buttons["end"].tap()
        XCTAssertTrue(app.buttons["start_own_timer"].waitForExistence(timeout: 5))
    }

    func testDrillGoesOnAfterTheAppWasClosed() {
        app.launch()
        tap(app.buttons["drill_boxing"])
        XCTAssertTrue(app.staticTexts["phase"].waitForExistence(timeout: 5))
        XCTAssertEqual(app.staticTexts["phase"].label, "Work")
        app.terminate()

        app.launchArguments.removeAll { $0 == "--reset" }
        app.launch()
        XCTAssertTrue(app.staticTexts["phase"].waitForExistence(timeout: 20))
        XCTAssertEqual(app.staticTexts["round"].label, "Round 1")
        picture("5-boxing")
        app.buttons["end"].tap()
        XCTAssertTrue(app.buttons["start_own_timer"].waitForExistence(timeout: 5))
    }

    /// The first signal must not go off behind the Health question.
    func testFirstDrillWaitsForTheHealthQuestion() {
        app.launchArguments = ["--reset"]
        app.launch()
        let start = app.buttons["start_own_timer"]
        XCTAssertTrue(start.waitForExistence(timeout: 20))
        start.tap()
        let system = XCUIApplication(bundleIdentifier: "com.apple.Carousel")
        let question = system.descendants(matching: .any)["Review"].firstMatch
        XCTAssertTrue(question.waitForExistence(timeout: 20))
        picture("7-health-question")
        XCTAssertFalse(app.staticTexts["phase"].exists)
    }

    func testRangeScreenOpens() {
        app.launch()
        XCTAssertTrue(app.buttons["change_range"].waitForExistence(timeout: 20))
        app.buttons["change_range"].tap()
        XCTAssertTrue(app.switches["Repeat"].waitForExistence(timeout: 5))
        picture("6-range")
    }

    private func tap(_ element: XCUIElement) {
        XCTAssertTrue(app.buttons["start_own_timer"].waitForExistence(timeout: 20))
        for _ in 0..<6 where !(element.exists && element.isHittable) { app.swipeUp(velocity: .slow) }
        element.tap()
    }

    private func wait(for element: XCUIElement, label: String, timeout: TimeInterval) {
        let matches = expectation(for: NSPredicate(format: "label == %@", label), evaluatedWith: element)
        wait(for: [matches], timeout: timeout)
    }

    private func picture(_ name: String) {
        let attachment = XCTAttachment(screenshot: app.screenshot())
        attachment.name = name
        attachment.lifetime = .keepAlways
        add(attachment)
    }
}
