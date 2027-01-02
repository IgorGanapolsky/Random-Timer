import StoreKitTest
import XCTest

/// Buys Pro by tapping the real screens, against Apple's local test store (no real store, no money).
@MainActor
final class PaywallPurchaseUITests: XCTestCase {
    private var session: SKTestSession!

    override func setUp() async throws {
        continueAfterFailure = false
        let config = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("RandomTimer/StoreKit/RandomTimer.storekit")
        session = try SKTestSession(contentsOf: config)
        session.resetToDefaultState()
        session.disableDialogs = true
        session.clearTransactions()
    }

    func testBuyingLifetimeOnThePaywallUnlocksProAfterRelaunchToo() {
        buy(plan: "Lifetime", cta: "Unlock Lifetime")
    }

    func testBuyingAnnualOnThePaywallUnlocksProAfterRelaunchToo() {
        buy(plan: "Annual", cta: "Start Annual")
    }

    func testBuyingMonthlyOnThePaywallUnlocksProAfterRelaunchToo() {
        buy(plan: "Monthly", cta: "Start Monthly")
    }

    func testFailedPurchaseShowsAMessageAndKeepsProLocked() {
        session.failTransactionsEnabled = true
        let app = launch()
        openPaywall(app)
        tapCTA(app, "Unlock Lifetime")
        XCTAssertTrue(app.alerts["Purchase Issue"].waitForExistence(timeout: 15))
        app.alerts.buttons["OK"].tap()
        app.buttons["Not now"].tap()
        XCTAssertTrue(proLock(app).waitForExistence(timeout: 5))
    }

    func testHoldingTheProLockDoesNotUnlockPro() {
        let app = launch()
        XCTAssertTrue(proLock(app).waitForExistence(timeout: 10))
        proLock(app).press(forDuration: 1.5)
        let notNow = app.buttons["Not now"]
        if notNow.waitForExistence(timeout: 5) { notNow.tap() }
        XCTAssertTrue(proLock(app).waitForExistence(timeout: 5), "Holding the lock must not give Pro away")
    }

    /// The hidden 8-second hold works in debug and TestFlight builds. Any other build must not have it.
    func testHiddenHoldUnlocksProInDebugBuildsOnly() {
        let app = launch()
        openPaywall(app)
        let headline = app.staticTexts.matching(NSPredicate(format: "label BEGINSWITH 'React Faster'")).firstMatch
        XCTAssertTrue(headline.waitForExistence(timeout: 5))
        headline.press(forDuration: 9)
#if DEBUG
        XCTAssertTrue(proLock(app).waitForNonExistence(timeout: 5))
#else
        app.buttons["Not now"].tap()
        XCTAssertTrue(proLock(app).waitForExistence(timeout: 5), "A store build must not give Pro away")
#endif
    }

    private func launch() -> XCUIApplication {
        let app = XCUIApplication()
        app.launch()
        let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Allow"]
        if allow.waitForExistence(timeout: 2) { allow.tap() }
        return app
    }

    private func proLock(_ app: XCUIApplication) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS 'PRO: 1H'")).firstMatch
    }

    private func openPaywall(_ app: XCUIApplication) {
        XCTAssertTrue(proLock(app).waitForExistence(timeout: 10), "A free user must see the Pro lock")
        proLock(app).tap()
        XCTAssertTrue(app.staticTexts["CHOOSE A PLAN"].waitForExistence(timeout: 15))
    }

    private func tapCTA(_ app: XCUIApplication, _ prefix: String) {
        let cta = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", prefix)).firstMatch
        XCTAssertTrue(cta.waitForExistence(timeout: 20), "\(prefix) button missing, buttons: \(app.buttons.allElementsBoundByIndex.map(\.label))")
        attach(prefix)
        cta.tap()
    }

    private func buy(plan: String, cta: String) {
        let app = launch()
        openPaywall(app)
        if plan != "Lifetime" {
            let row = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", plan)).firstMatch
            XCTAssertTrue(row.waitForExistence(timeout: 20), "\(plan) plan missing")
            let footer = app.buttons.matching(NSPredicate(format: "label BEGINSWITH 'Unlock Lifetime'")).firstMatch
            XCTAssertTrue(footer.waitForExistence(timeout: 20))
            for _ in 0..<4 where row.frame.maxY > footer.frame.minY - 60 {
                let middle = app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5))
                middle.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.3)))
            }
            row.tap()
        }
        tapCTA(app, cta)
        XCTAssertTrue(app.staticTexts["CHOOSE A PLAN"].waitForNonExistence(timeout: 20), "Buying must close the paywall")
        XCTAssertTrue(proLock(app).waitForNonExistence(timeout: 10), "Buying must remove the Pro lock")
        attach("\(plan) unlocked")

        app.terminate()
        app.launch()
        XCTAssertTrue(app.buttons["Settings"].waitForExistence(timeout: 10))
        XCTAssertTrue(proLock(app).waitForNonExistence(timeout: 15), "Pro must survive a restart")
        attach("\(plan) after relaunch")
    }

    private func attach(_ name: String) {
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = name
        shot.lifetime = .keepAlways
        add(shot)
    }
}
