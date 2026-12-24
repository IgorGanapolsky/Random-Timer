import XCTest

@MainActor
final class RandomTimerUITests: XCTestCase {
    override func setUp() {
        super.setUp()
        continueAfterFailure = false
    }

    private func launchApp(withState state: String? = nil) -> XCUIApplication {
        let app = XCUIApplication()
        if let state {
            app.launchArguments += ["-ui-test-state", state]
        }
        app.launch()
        dismissSystemAlertsIfNeeded(app)
        return app
    }

    private func launchProApp() -> XCUIApplication {
        let app = XCUIApplication()
        app.launchArguments += ["-ui-test-pro", "true"]
        app.launch()
        dismissSystemAlertsIfNeeded(app)
        return app
    }

    private func dismissSystemAlertsIfNeeded(_ app: XCUIApplication) {
        let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")
        let allowButton = springboard.buttons["Allow"]
        if allowButton.waitForExistence(timeout: 1.5) {
            allowButton.tap()
        }
    }

    private func ensureSetupScreen(_ app: XCUIApplication, timeout: TimeInterval = 4.0) {
        let startButton = waitForPrimaryStartButton(in: app, timeout: timeout)
        if startButton != nil {
            return
        }

        let stopButton = app.buttons["Stop"]
        if stopButton.waitForExistence(timeout: 2.0) {
            stopButton.tap()
        }
        XCTAssertNotNil(waitForPrimaryStartButton(in: app, timeout: timeout))
    }

    /// Opens the Settings sheet that holds range, sound, loop and arsenal controls (1.3.62+).
    private func openSettingsSheet(_ app: XCUIApplication) {
        let settingsButton = app.buttons["Settings"]
        XCTAssertTrue(settingsButton.waitForExistence(timeout: 3.0))
        settingsButton.tap()
    }

    /// Opens the Custom range sheet (range only, 1.3.62+).
    private func openCustomRangeSheet(_ app: XCUIApplication) {
        let customButton = app.buttons["open_custom_range"]
        XCTAssertTrue(customButton.waitForExistence(timeout: 3.0))
        customButton.tap()
    }

    func testCustomAndSettingsAreDifferentScreens() {
        let app = launchApp()
        ensureSetupScreen(app)

        // The home screen behind both sheets also says "Timer Range", so look at the sheet titles.
        let customTitle = app.navigationBars["Custom Range"]
        openCustomRangeSheet(app)
        XCTAssertTrue(customTitle.waitForExistence(timeout: 3.0))
        XCTAssertFalse(app.staticTexts["Alarm Sound"].exists, "Custom must not show the Settings content")
        app.buttons["Done"].tap()
        XCTAssertTrue(customTitle.waitForNonExistence(timeout: 5.0))

        openSettingsSheet(app)
        XCTAssertTrue(app.staticTexts["Alarm Sound"].waitForExistence(timeout: 3.0))
        XCTAssertFalse(customTitle.exists, "Settings must not be the Custom range screen")
    }

    private func primaryStartButton(in app: XCUIApplication) -> XCUIElement {
        let firstDrillButton = app.buttons["Start First Drill"]
        if firstDrillButton.exists {
            return firstDrillButton
        }
        return app.buttons["Start Timer"]
    }

    private func waitForPrimaryStartButton(
        in app: XCUIApplication,
        timeout: TimeInterval = 4.0
    ) -> XCUIElement? {
        let firstDrillButton = app.buttons["Start First Drill"]
        if firstDrillButton.waitForExistence(timeout: timeout) {
            return firstDrillButton
        }

        let startTimerButton = app.buttons["Start Timer"]
        if startTimerButton.waitForExistence(timeout: 0.5) {
            return startTimerButton
        }

        return nil
    }

    private func scrollUntilVisible(
        _ element: XCUIElement,
        in app: XCUIApplication,
        maxSwipes: Int = 4
    ) {
        for _ in 0..<maxSwipes where !element.exists {
            app.swipeUp()
        }
    }

    func testSetupStateShowsStartTimer() {
        let app = launchApp()
        ensureSetupScreen(app)
    }

    func testSetupStateKeepsStartTimerHittable() {
        let app = launchApp()
        ensureSetupScreen(app)

        let startButton = primaryStartButton(in: app)
        XCTAssertTrue(startButton.waitForExistence(timeout: 3.0))
        XCTAssertTrue(startButton.isHittable)
    }

    func testPreviewVoiceCueDoesNotCrashSetupScreen() {
        let app = launchApp()
        ensureSetupScreen(app)
        openSettingsSheet(app)

        let previewButton = app.buttons["Preview Voice Callouts"]
        XCTAssertTrue(previewButton.waitForExistence(timeout: 3.0))
        previewButton.tap()

        XCTAssertTrue(
            previewButton.exists,
            "Preview must not crash the app or dismiss the settings sheet."
        )
    }

    func testFreeSetupShowsPreviewWithoutExtendedRangeToggle() {
        let app = launchApp()
        ensureSetupScreen(app)
        openSettingsSheet(app)

        XCTAssertTrue(app.buttons["Preview Voice Callouts"].waitForExistence(timeout: 3.0))
        XCTAssertFalse(app.buttons["5m"].exists)
    }

    func testProSetupShowsExtendedRangeToggleAndHidesPreview() {
        let app = launchProApp()
        ensureSetupScreen(app)
        openCustomRangeSheet(app)

        let rangeToggle = app.buttons["5m"]
        XCTAssertTrue(rangeToggle.waitForExistence(timeout: 3.0))
        XCTAssertFalse(app.buttons["Preview Voice Callouts"].exists)

        rangeToggle.tap()

        XCTAssertTrue(app.buttons["1H"].waitForExistence(timeout: 3.0))
    }

    func testFreeRepeatLoopDetailsMatchAndroidCopy() {
        let app = launchApp()
        ensureSetupScreen(app)
        openSettingsSheet(app)

        let loopToggle = app.switches["Loop Enabled"]
        scrollUntilVisible(loopToggle, in: app)
        XCTAssertTrue(loopToggle.waitForExistence(timeout: 3.0))

        if loopToggle.value as? String == "0" {
            loopToggle.tap()
        }

        XCTAssertTrue(app.staticTexts["Round Selection"].waitForExistence(timeout: 2.0))
        XCTAssertTrue(
            app.staticTexts["Infinite Loop (Pro: set 1–100 rounds)"].waitForExistence(timeout: 2.0)
        )
    }

    func testProRepeatLoopDetailsMatchAndroidCopy() {
        let app = XCUIApplication()
        app.launchArguments += ["-ui-test-pro", "true"]
        app.launch()
        ensureSetupScreen(app)
        openSettingsSheet(app)

        let loopToggle = app.switches["Loop Enabled"]
        scrollUntilVisible(loopToggle, in: app)
        XCTAssertTrue(loopToggle.waitForExistence(timeout: 3.0))

        if loopToggle.value as? String == "0" {
            loopToggle.tap()
        }

        let detailTitle = app.staticTexts["Round Selection"]
        let detailSummary = app.staticTexts["Infinite Rounds"]
        scrollUntilVisible(detailTitle, in: app)
        scrollUntilVisible(detailSummary, in: app)

        XCTAssertTrue(detailTitle.waitForExistence(timeout: 2.0))
        XCTAssertTrue(detailSummary.waitForExistence(timeout: 2.0))
    }

    func testProCardIsAsWideAsTheRestOfTheHomeScreen() {
        let app = launchApp()
        ensureSetupScreen(app)

        let card = app.descendants(matching: .any)["pro_upsell_card"].firstMatch
        XCTAssertTrue(card.waitForExistence(timeout: 3.0))
        let settings = app.buttons["Settings"].firstMatch
        XCTAssertTrue(settings.exists)

        XCTAssertEqual(card.frame.minX, settings.frame.minX, accuracy: 1.0)
        XCTAssertEqual(card.frame.width, settings.frame.width, accuracy: 1.0)
        XCTAssertTrue(app.buttons["Unlock Pro"].exists)
    }

    func testProOwnersFindPrivacyAndTermsInSettings() {
        let app = launchProApp()
        ensureSetupScreen(app)
        openSettingsSheet(app)

        for label in ["Privacy Policy", "Terms of Use (EULA)"] {
            let link = app.descendants(matching: .any)[label].firstMatch
            for _ in 0..<6 where !link.isHittable { app.swipeUp() }
            XCTAssertTrue(link.isHittable, label)
        }

        app.descendants(matching: .any)["Privacy Policy"].firstMatch.tap()
        let safari = XCUIApplication(bundleIdentifier: "com.apple.mobilesafari")
        XCTAssertTrue(safari.wait(for: .runningForeground, timeout: 15.0))
    }

    func testProSetupShowsVoiceCalloutsOffByDefault() {
        let app = launchProApp()
        ensureSetupScreen(app)
        openSettingsSheet(app)

        let voiceToggle = app.switches["Voice Enabled"]
        scrollUntilVisible(voiceToggle, in: app)
        XCTAssertTrue(voiceToggle.waitForExistence(timeout: 3.0))
        XCTAssertEqual(voiceToggle.value as? String, "0")
    }

    func testRunningStateShowsRunningLabelAndPauseAction() {
        let app = launchApp(withState: "running")
        XCTAssertTrue(app.staticTexts["Timer running..."].waitForExistence(timeout: 2.0))
        XCTAssertTrue(app.buttons["Pause"].waitForExistence(timeout: 2.0))
        XCTAssertFalse(app.buttons["Start First Drill"].exists)
        XCTAssertFalse(app.buttons["Start Timer"].exists)
    }

    func testPausedStateShowsPausedLabelAndResumeAction() {
        let app = launchApp(withState: "paused")
        XCTAssertTrue(app.staticTexts["Paused"].waitForExistence(timeout: 2.0))
        XCTAssertTrue(app.buttons["Resume"].waitForExistence(timeout: 2.0))
        XCTAssertTrue(app.staticTexts["You don't know when it will go off..."].waitForExistence(timeout: 2.0))
    }

    func testAlarmStateShowsStopAndResetActions() {
        var app = launchApp(withState: "alarm")
        if !app.buttons["Stop"].waitForExistence(timeout: 8.0) {
            app.terminate()
            app = launchApp(withState: "alarm")
        }
        XCTAssertTrue(app.buttons["Stop"].waitForExistence(timeout: 8.0))
        XCTAssertTrue(app.buttons["Reset"].waitForExistence(timeout: 8.0))
        XCTAssertFalse(app.buttons["Start First Drill"].exists)
        XCTAssertFalse(app.buttons["Start Timer"].exists)
    }

    func testResetShowsRestartedFeedback() {
        let app = launchApp()
        ensureSetupScreen(app)

        let startButton = primaryStartButton(in: app)
        XCTAssertTrue(startButton.waitForExistence(timeout: 3.0))
        startButton.tap()

        let runningLabel = app.staticTexts["Timer running..."]
        XCTAssertTrue(runningLabel.waitForExistence(timeout: 2.0))

        let resetButton = app.buttons["Reset"]
        XCTAssertTrue(resetButton.waitForExistence(timeout: 2.0))

        // The message shows for 1.2 seconds, which a busy test machine can miss.
        let restartedLabel = app.staticTexts["Timer restarted"]
        var seen = false
        for _ in 0..<4 where !seen {
            resetButton.tap()
            seen = restartedLabel.waitForExistence(timeout: 2.0)
        }
        XCTAssertTrue(seen)
    }

    func testTappingTimerCircleSilencesAlarmAndStaysOnScreen() {
        let app = XCUIApplication()
        app.launchArguments += ["-ui-test-state", "alarm"]
        app.launch()

        let stopButton = app.buttons["Stop"]
        XCTAssertTrue(stopButton.waitForExistence(timeout: 5.0), "Expected alarm seed to show active timer controls")

        // Tap center screen (same as user tapping timer circle area in alarm mode).
        app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()

        // After tap, alarm silenced — user stays on timer screen with Stop/Reset buttons.
        XCTAssertTrue(stopButton.waitForExistence(timeout: 2.0))
        XCTAssertTrue(app.buttons["Reset"].waitForExistence(timeout: 2.0))
        // Should NOT navigate back to setup.
        XCTAssertFalse(app.buttons["Start First Drill"].exists)
        XCTAssertFalse(app.buttons["Start Timer"].exists)
    }

    // MARK: - App Store Screenshot Capture

    func testCaptureAppStoreScreenshots() {
        let app = XCUIApplication()
        let outputDir = ProcessInfo.processInfo.environment["APPSTORE_SCREENSHOT_OUTPUT_DIR"]
            ?? (NSTemporaryDirectory() as NSString).appendingPathComponent("appstore_screenshots")
        let isPadCapture = UIDevice.current.userInterfaceIdiom == .pad
        try? FileManager.default.createDirectory(atPath: outputDir, withIntermediateDirectories: true)

        // Force Pro/Elite state for screenshots
        app.launchArguments += ["-ui-test-elite", "true"]

        addUIInterruptionMonitor(withDescription: "Notification Permission") { alert in
            let allowButton = alert.buttons["Allow"]
            if allowButton.exists { allowButton.tap(); return true }
            return false
        }

        app.launch()
        captureSetupStorefront(app, isPadCapture: isPadCapture, outputDir: outputDir)
        captureSoundStorefrontIfNeeded(app, isPadCapture: isPadCapture, outputDir: outputDir)
        let startButton = primaryStartButton(in: app)
        XCTAssertTrue(startButton.waitForExistence(timeout: 3.0))
        startButton.tap()
        captureRunningStorefront(app, isPadCapture: isPadCapture, outputDir: outputDir)
        capturePausedStorefront(app, isPadCapture: isPadCapture, outputDir: outputDir)
    }

    func testLandscapeShowsActionButtons() {
        let app = XCUIApplication()
        app.launchArguments += ["-ui-test-state", "alarm"]
        app.launch()

        let originalOrientation = XCUIDevice.shared.orientation
        defer { XCUIDevice.shared.orientation = originalOrientation }

        XCUIDevice.shared.orientation = .landscapeLeft

        let stopButton = app.buttons["Stop"]
        XCTAssertTrue(stopButton.waitForExistence(timeout: 2.0))
        XCTAssertTrue(stopButton.isHittable)
    }
}

@MainActor
private func saveScreenshot(_ screenshot: XCUIScreenshot, named name: String, outputDir: String) {
    let path = "\(outputDir)/\(name)"
    FileManager.default.createFile(atPath: path, contents: screenshot.pngRepresentation)
}

@MainActor
private func captureSetupStorefront(_ app: XCUIApplication, isPadCapture: Bool, outputDir: String) {
    let settingsButton = app.buttons["Settings"]
    if settingsButton.waitForExistence(timeout: 3.0) {
        settingsButton.tap()
    }
    let loopToggle = app.switches["Loop Enabled"]
    if loopToggle.waitForExistence(timeout: 3.0) && loopToggle.value as? String == "0" {
        loopToggle.tap()
    }
    let doneButton = app.buttons["Done"]
    if doneButton.waitForExistence(timeout: 2.0) {
        doneButton.tap()
    }
    sleep(2)
    saveScreenshot(
        app.windows.firstMatch.screenshot(),
        named: isPadCapture ? "5_ipad_setup.png" : "1_setup.png",
        outputDir: outputDir
    )
}

@MainActor
private func captureSoundStorefrontIfNeeded(_ app: XCUIApplication, isPadCapture: Bool, outputDir: String) {
    guard !isPadCapture else { return }

    let settingsButton = app.buttons["Settings"]
    if settingsButton.waitForExistence(timeout: 3.0) {
        settingsButton.tap()
    }
    sleep(1)
    app.swipeUp()
    sleep(1)
    saveScreenshot(
        app.windows.firstMatch.screenshot(),
        named: "3_alarm.png",
        outputDir: outputDir
    )
    let doneButton = app.buttons["Done"]
    if doneButton.waitForExistence(timeout: 2.0) {
        doneButton.tap()
    }
    sleep(1)
}

@MainActor
private func captureRunningStorefront(_ app: XCUIApplication, isPadCapture: Bool, outputDir: String) {
    sleep(1)
    app.coordinate(withNormalizedOffset: CGVector(dx: 0.5, dy: 0.5)).tap()
    sleep(2)
    saveScreenshot(
        app.windows.firstMatch.screenshot(),
        named: isPadCapture ? "6_ipad_running.png" : "2_active.png",
        outputDir: outputDir
    )
}

@MainActor
private func capturePausedStorefront(_ app: XCUIApplication, isPadCapture: Bool, outputDir: String) {
    let pauseButton = app.buttons["Pause"]
    if pauseButton.waitForExistence(timeout: 3.0) {
        pauseButton.tap()
    }
    sleep(2)
    saveScreenshot(
        app.windows.firstMatch.screenshot(),
        named: isPadCapture ? "7_ipad_stopped.png" : "4_running.png",
        outputDir: outputDir
    )
}

/// Scratch only: walks the real screens slowly while the simulator is recorded.
@MainActor
final class PreviewWalk: XCTestCase {
    func testWalk() {
        continueAfterFailure = true
        let app = XCUIApplication()
        app.launch()
        let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Allow"]
        if allow.waitForExistence(timeout: 5) { allow.tap() }
        func shot(_ n: String) {
            let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot()); a.name = n; a.lifetime = .keepAlways; add(a)
        }
        sleep(3); shot("home")
        for d in ["Sparring", "Rounds", "Shadow"] {
            app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", d)).firstMatch.tap(); sleep(2)
        }
        let start = app.buttons.matching(NSPredicate(format: "label IN {'Start First Drill', 'Start Timer'}")).firstMatch
        let silence = app.buttons["Silence"]
        // First timer ever: leave the notification question open; the timer must still go off.
        start.tap(); sleep(3); shot("question open")
        print("DIAG question open: \(allow.exists)")
        XCTAssertTrue(silence.waitForExistence(timeout: 45), "first timer must go off behind the question")
        print("DIAG alarm while question open: \(allow.exists)"); shot("alarm behind question")
        if allow.exists { allow.tap(); sleep(2) }
        XCTAssertTrue(silence.exists, "answering must not restart the timer"); shot("after allow")
        app.buttons["Stop"].tap(); sleep(3)
        if app.buttons["Not now"].exists { app.buttons["Not now"].tap(); sleep(1) }
        let go = FileManager.default.createFile(atPath: "/tmp/walk-go", contents: nil)
        print("DIAG recorder told to start: \(go)"); sleep(6)
        for d in ["Sparring", "Rounds", "Shadow"] {
            app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", d)).firstMatch.tap(); sleep(1)
        }
        start.tap(); sleep(3); shot("running")
        XCTAssertTrue(silence.waitForExistence(timeout: 45)); sleep(2); shot("alarm")
        app.buttons["Stop"].tap(); sleep(3); shot("after stop")
        if app.buttons["Not now"].exists { app.buttons["Not now"].tap(); sleep(1) }
        app.buttons["Settings"].tap(); sleep(3); shot("settings")
        app.swipeUp(velocity: .slow); sleep(2); shot("settings lower")
        app.buttons["Done"].tap(); sleep(2)
        app.buttons["open_custom_range"].tap(); sleep(3); shot("custom")
        app.buttons["Done"].tap(); sleep(1)
        app.buttons["Unlock Pro"].tap(); sleep(4); shot("pro")
        app.swipeUp(velocity: .slow); sleep(3); shot("pro lower")
        app.buttons["Not now"].tap(); sleep(1)
        FileManager.default.createFile(atPath: "/tmp/walk-end", contents: nil); sleep(5); shot("end")
    }
}

final class StoreHome: XCTestCase {
    func testHome() {
        let app = XCUIApplication()
        app.launch()
        let allow = XCUIApplication(bundleIdentifier: "com.apple.springboard").buttons["Allow"]
        if allow.waitForExistence(timeout: 5) { allow.tap() }
        sleep(4)
        let a = XCTAttachment(screenshot: XCUIScreen.main.screenshot()); a.name = "home"; a.lifetime = .keepAlways; add(a)
        XCTAssertTrue(app.buttons["Settings"].exists)
    }
}
