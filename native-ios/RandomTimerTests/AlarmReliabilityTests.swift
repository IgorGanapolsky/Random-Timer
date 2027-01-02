import XCTest
import Foundation
@testable import RandomTimer

/// Alarms must fire inside the chosen range and must not be lost, or fire early,
/// when the app spends time in the background.
@MainActor
final class AlarmReliabilityTests: XCTestCase {

    /// Wall-clock slack for a slow CI runner.
    private let tolerance: TimeInterval = 2

    // MARK: - Inside the chosen range

    func testEveryStartedTimerSchedulesItsAlarmInsideTheChosenRange() async {
        let (manager, notifications) = makeManager()
        manager.updateConfig(makeConfig(minSeconds: 5, maxSeconds: 30))

        for _ in 0..<200 {
            await manager.startTimer()

            guard let state = manager.timerState, let alarmDate = notifications.scheduledAlarmDates.last else {
                return XCTFail("startTimer must create a timer and schedule its alarm")
            }
            XCTAssertGreaterThanOrEqual(state.targetDuration, 5)
            XCTAssertLessThanOrEqual(state.targetDuration, 30)
            XCTAssertEqual(
                alarmDate.timeIntervalSince(state.startedAt),
                state.targetDuration,
                accuracy: 0.001,
                "the system alarm must be set for the same moment as the timer"
            )
        }

        XCTAssertEqual(notifications.scheduledAlarmDates.count, 200)
        await manager.cancelTimer()
    }

    // MARK: - The first timer asks for permission

    func testTheFirstTimerGoesOffWhileThePermissionQuestionIsOpen() async {
        let (manager, notifications) = makeManager()
        manager.updateConfig(makeConfig(minSeconds: 5, maxSeconds: 5, alarmDuration: 30))
        notifications.isPermissionQuestionOpen = true

        let start = Task { await manager.startTimer() }
        for _ in 0..<150 where notifications.playAlarmCount == 0 {
            try? await Task.sleep(for: .milliseconds(100))
        }
        XCTAssertEqual(notifications.playAlarmCount, 1)

        notifications.isPermissionQuestionOpen = false
        await start.value
        XCTAssertEqual(manager.timerState?.status, .alarm, "answering must not restart the countdown")
        XCTAssertEqual(notifications.scheduledAlarmDates, [], "the alarm already went off")
        await manager.cancelTimer()
    }

    func testStoppingBeforeTheAnswerSchedulesNoAlarm() async {
        let (manager, notifications) = makeManager()
        notifications.isPermissionQuestionOpen = true
        let start = Task { await manager.startTimer() }
        await waitUntil { manager.timerState != nil }

        await manager.cancelTimer()
        notifications.isPermissionQuestionOpen = false
        await start.value

        XCTAssertEqual(notifications.scheduledAlarmDates, [])
    }

    // MARK: - Background and return

    func testBackgroundingARunningTimerKeepsItsScheduledAlarm() async {
        let (manager, notifications) = makeManager()
        manager._setTimerStateForTesting(makeState(target: 60, startedSecondsAgo: 10, remaining: 50))

        manager.handleBackground()

        XCTAssertEqual(notifications.cancelPendingCount, 0)
        XCTAssertEqual(manager.timerState?.status, .running)
    }

    func testReturningBeforeTheAlarmUsesTheClockForTimeLeft() async {
        let (manager, notifications) = makeManager()
        // Ticks stop in the background, so the stored remaining time is stale.
        manager._setTimerStateForTesting(makeState(target: 60, startedSecondsAgo: 40, remaining: 55))

        manager.handleBackground()
        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .running)
        XCTAssertEqual(manager.timerState?.remainingDuration ?? -1, 20, accuracy: tolerance)
        XCTAssertEqual(notifications.playAlarmCount, 0)
        await manager.cancelTimer()
    }

    func testReturningDuringTheAlarmStillSoundsIt() async {
        let (manager, notifications) = makeManager()
        // Due 5 seconds ago, with a 30 second alarm.
        manager._setTimerStateForTesting(
            makeState(config: makeConfig(alarmDuration: 30), target: 10, startedSecondsAgo: 15, remaining: 8)
        )

        manager.handleBackground()
        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .alarm)
        XCTAssertEqual(manager.timerState?.alarmTimeRemaining ?? -1, 25, accuracy: tolerance)
        XCTAssertEqual(notifications.playAlarmCount, 1)
        await manager.cancelTimer()
    }

    func testReturningAfterTheAlarmEndedCompletesWithoutReplayingIt() async {
        let (manager, notifications) = makeManager()
        manager._setTimerStateForTesting(makeState(target: 10, startedSecondsAgo: 120, remaining: 8))

        manager.handleBackground()
        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .complete)
        XCTAssertEqual(notifications.playAlarmCount, 0)
    }

    func testRoundsThatEndInTheBackgroundAreCounted() async {
        let loop = makeConfig(repeatEnabled: true, repeatRounds: 2)
        // Round 1 of 2 with its alarm ended, round 2 of 2 the same, and round 2 left while its alarm sounded.
        var leftDuringAlarm = makeState(
            config: loop, target: 10, startedSecondsAgo: 120, remaining: 0, status: .alarm, roundCount: 2
        )
        leftDuringAlarm.alarmStartedAt = Date().addingTimeInterval(-110)
        let rounds = [
            makeState(config: loop, target: 10, startedSecondsAgo: 120, remaining: 8, roundCount: 1),
            makeState(config: loop, target: 10, startedSecondsAgo: 120, remaining: 8, roundCount: 2),
            leftDuringAlarm,
        ]
        for round in rounds {
            let (manager, _) = makeManager()
            manager._setTimerStateForTesting(round)
            let before = TrainingStatsService.shared.totalSessions

            await manager.handleForeground()

            XCTAssertEqual(TrainingStatsService.shared.totalSessions, before + 1)
            await manager.cancelTimer()
        }
    }

    // MARK: - Pro settings after a restart

    func testProSettingsComeBackOnceTheStoreConfirmsPro() async {
        let storage = makeRealStorage()
        let saved = RandomTimer.TimerConfig(
            minSeconds: 60, maxSeconds: 900, useExtendedRange: true, repeatRounds: 7
        )
        await storage.saveConfig(saved)
        let store = SlowStore()
        let pro = ProManager(readStoreLevel: { await store.answer() })
        let (manager, _) = makeManager(storage: storage, proManager: pro)
        XCTAssertEqual(manager.config.maxSeconds, 300)

        store.level = .elite
        await waitUntil { manager.config == saved }

        XCTAssertEqual(manager.config, saved)
    }

    func testAChoiceMadeBeforeTheStoreAnswersIsKept() async {
        let storage = makeRealStorage()
        await storage.saveConfig(
            RandomTimer.TimerConfig(minSeconds: 60, maxSeconds: 900, useExtendedRange: true)
        )
        let store = SlowStore()
        let pro = ProManager(readStoreLevel: { await store.answer() })
        let (manager, _) = makeManager(storage: storage, proManager: pro)
        let picked = makeConfig(minSeconds: 10, maxSeconds: 20)
        manager.updateConfig(picked)

        store.level = .elite
        await waitUntil { pro.isPro }

        XCTAssertTrue(pro.isPro)
        XCTAssertEqual(manager.config, picked)
    }

    // MARK: - Pause

    func testPausedTimeDoesNotMakeTheAlarmFireEarly() async {
        let (manager, notifications) = makeManager()
        // 10 seconds ran, then a long pause: 50 of 60 seconds are still to go.
        manager._setTimerStateForTesting(
            makeState(target: 60, startedSecondsAgo: 300, remaining: 50, status: .paused)
        )

        manager.resumeTimer()
        manager.handleBackground()
        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .running)
        XCTAssertEqual(manager.timerState?.remainingDuration ?? -1, 50, accuracy: tolerance)
        XCTAssertEqual(manager.timerState?.targetDuration, 60)
        XCTAssertEqual(notifications.playAlarmCount, 0)
        await manager.cancelTimer()
    }

    // MARK: - Quitting the app while paused

    func testAPausedTimerIsStillPausedAfterTheAppIsQuit() async {
        let storage = makeRealStorage()
        await pauseAndQuit(with: storage)

        let (reopened, notifications) = makeManager(storage: storage)
        await waitUntil { reopened.timerState != nil }

        XCTAssertEqual(reopened.timerState?.status, .paused)
        XCTAssertEqual(reopened.timerState?.remainingDuration ?? -1, 50, accuracy: 0.001)
        XCTAssertEqual(notifications.scheduledAlarmDates, [], "a paused timer must not get an alarm")
        await reopened.cancelTimer()
    }

    func testATimerPausedBeforeTheAppWasQuitResumesWithTheSameTimeLeft() async {
        let storage = makeRealStorage()
        await pauseAndQuit(with: storage)
        let (reopened, notifications) = makeManager(storage: storage)
        await waitUntil { reopened.timerState != nil }

        reopened.resumeTimer()
        await waitUntil { !notifications.scheduledAlarmDates.isEmpty }

        XCTAssertEqual(reopened.timerState?.status, .running)
        XCTAssertEqual(notifications.scheduledAlarmDates.first?.timeIntervalSinceNow ?? -1, 50, accuracy: tolerance)
        await reopened.cancelTimer()
    }

    func testATimerStoppedRightAfterAPauseDoesNotComeBack() async {
        let storage = makeRealStorage()
        let (manager, _) = makeManager(storage: storage)
        manager._setTimerStateForTesting(makeState(target: 60, startedSecondsAgo: 10, remaining: 50))

        manager.pauseTimer()
        await manager.cancelTimer()
        try? await Task.sleep(for: .milliseconds(500))

        let saved = await storage.loadTimerState()
        XCTAssertNil(saved)
    }

    // MARK: - Loop limit

    func testLoopStopsAtItsRoundLimitWhenTheLastRoundEndsInTheBackground() async {
        let (manager, _) = makeManager()
        let config = makeConfig(repeatEnabled: true, repeatRounds: 2)
        manager.updateConfig(config)
        manager._setTimerStateForTesting(
            makeState(config: config, target: 10, startedSecondsAgo: 120, remaining: 8, roundCount: 2)
        )

        manager.handleBackground()
        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .complete)
        XCTAssertEqual(manager.timerState?.roundCount, 2)
        await manager.cancelTimer()
    }

    func testLoopStartsItsNextRoundWhenARoundEndsInTheBackground() async {
        let (manager, notifications) = makeManager()
        let config = makeConfig(repeatEnabled: true, repeatRounds: 3)
        manager.updateConfig(config)
        manager._setTimerStateForTesting(
            makeState(config: config, target: 10, startedSecondsAgo: 120, remaining: 8, roundCount: 2)
        )

        manager.handleBackground()
        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .running)
        XCTAssertEqual(manager.timerState?.roundCount, 3)
        XCTAssertEqual(notifications.scheduledAlarmDates.count, 1)
        await manager.cancelTimer()
    }

    // MARK: - A timer started while the old one is still being restored

    func testAnExpiredTimerFromLastTimeDoesNotStopANewOne() async {
        await checkNewTimerSurvivesRestore(of: makeState(target: 10, startedSecondsAgo: 300, remaining: 8))
    }

    func testARunningTimerFromLastTimeDoesNotReplaceANewOne() async {
        await checkNewTimerSurvivesRestore(of: makeState(target: 600, startedSecondsAgo: 60, remaining: 540))
    }

    func testAnExpiredTimerFromLastTimeIsClearedWhenNothingNewWasStarted() async {
        let storage = makeRealStorage()
        await storage.saveTimerState(makeState(target: 10, startedSecondsAgo: 300, remaining: 8))
        let (manager, _) = makeManager(storage: storage)

        await waitUntil { storage.loadTimerStateSync() == nil }

        XCTAssertNil(storage.loadTimerStateSync())
        XCTAssertNil(manager.timerState)
    }

    private func checkNewTimerSurvivesRestore(
        of old: RandomTimer.TimerState,
        file: StaticString = #filePath,
        line: UInt = #line
    ) async {
        let storage = makeRealStorage()
        await storage.saveTimerState(old)
        let liveActivity = HeldLiveActivity()
        let (manager, _) = makeManager(storage: storage, liveActivity: liveActivity)

        // Started, but not saved yet, while the app is still ending old Live Activities.
        let new = makeState(target: 45, startedSecondsAgo: 0, remaining: 45)
        manager._setTimerStateForTesting(new)
        await waitUntil { liveActivity.waiting > 0 }
        liveActivity.isHeld = false
        try? await Task.sleep(for: .milliseconds(500))

        XCTAssertEqual(manager.timerState?.targetDuration, 45, file: file, line: line)
        await manager.cancelTimer()
    }

    // MARK: - The chosen range is kept

    /// Rounds is 30-120 s, which is also the old default that the app moves to 5-30 s once.
    func testTheRoundsDrillIsKeptWhenTheHomeScreenComesBack() throws {
        resetOldDefaultMove()
        let (manager, _) = makeManager()
        manager.applyLegacyActivationRangePresetIfNeeded()

        pickOldDefaultRange(in: manager)
        manager.applyLegacyActivationRangePresetIfNeeded()

        XCTAssertEqual(manager.config.minSeconds, 30)
        XCTAssertEqual(manager.config.maxSeconds, 120)
    }

    func testTheRoundsDrillIsKeptAfterTheAppIsRestarted() async throws {
        resetOldDefaultMove()
        let storage = makeRealStorage()
        let (beforeQuit, _) = makeManager(storage: storage)
        beforeQuit.applyLegacyActivationRangePresetIfNeeded()
        pickOldDefaultRange(in: beforeQuit)
        await waitUntil { storage.loadConfigSync()?.maxSeconds == 120 }

        let (afterRestart, _) = makeManager(storage: storage)
        XCTAssertEqual(afterRestart.config.maxSeconds, 120, "the drill must have been saved")
        afterRestart.applyLegacyActivationRangePresetIfNeeded()

        XCTAssertEqual(afterRestart.config.minSeconds, 30)
        XCTAssertEqual(afterRestart.config.maxSeconds, 120)
    }

    func testTheOldDefaultRangeStillMovesToTheNewOneOnce() async {
        resetOldDefaultMove()
        let storage = makeRealStorage()
        await storage.saveConfig(makeConfig(minSeconds: 30, maxSeconds: 120))
        let (manager, _) = makeManager(storage: storage)

        manager.applyLegacyActivationRangePresetIfNeeded()

        XCTAssertEqual(manager.config.minSeconds, 5)
        XCTAssertEqual(manager.config.maxSeconds, 30)
    }

    // MARK: - Rest between rounds

    func testTheRestFollowsTheAlarmAndTheNextRoundFollowsTheRest() async {
        let (manager, notifications) = makeManager()
        let config = makeConfig(minSeconds: 30, maxSeconds: 60, alarmDuration: 1, repeatEnabled: true, restSeconds: 2)
        manager.updateConfig(config)
        // Resuming a paused timer starts the real countdown.
        manager._setTimerStateForTesting(
            makeState(config: config, target: 30, startedSecondsAgo: 29, remaining: 1, status: .paused)
        )
        manager.resumeTimer()

        await waitUntil { manager.timerState?.isResting == true }
        XCTAssertEqual(manager.timerState?.status, .running)
        XCTAssertEqual(manager.timerState?.targetDuration, 2)
        XCTAssertEqual(manager.timerState?.roundCount, 1)
        await waitUntil { !notifications.restOverDates.isEmpty }
        XCTAssertEqual(notifications.restOverDates.count, 1)
        XCTAssertEqual(notifications.playAlarmCount, 1)

        await waitUntil { manager.timerState?.isResting == false }
        XCTAssertEqual(manager.timerState?.status, .running)
        XCTAssertEqual(manager.timerState?.roundCount, 2)
        XCTAssertGreaterThanOrEqual(manager.timerState?.targetDuration ?? 0, 30)
        XCTAssertEqual(notifications.playAlarmCount, 2, "the next round starts with a short signal")
        await manager.cancelTimer()
    }

    func testThereIsNoRestAfterTheLastRound() async {
        let (manager, _) = makeManager()
        let config = makeConfig(repeatEnabled: true, repeatRounds: 2, restSeconds: 60)
        // Went off 20 seconds ago, with a 10 second alarm.
        manager._setTimerStateForTesting(
            makeState(config: config, target: 10, startedSecondsAgo: 30, remaining: 8, roundCount: 2)
        )

        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.status, .complete)
        XCTAssertEqual(manager.timerState?.isResting, false)
    }

    func testReturningDuringTheRestShowsTheTimeLeft() async {
        let (manager, _) = makeManager()
        let config = makeConfig(repeatEnabled: true, restSeconds: 60)
        manager._setTimerStateForTesting(
            makeState(config: config, target: 10, startedSecondsAgo: 30, remaining: 8)
        )

        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.isResting, true)
        XCTAssertEqual(manager.timerState?.remainingDuration ?? -1, 50, accuracy: tolerance)
        XCTAssertEqual(manager.timerState?.roundCount, 1)
        await manager.cancelTimer()
    }

    func testReturningAfterTheRestStartsTheNextRound() async {
        let (manager, _) = makeManager()
        let config = makeConfig(repeatEnabled: true, restSeconds: 60)
        manager.updateConfig(config)
        manager._setTimerStateForTesting(
            makeState(config: config, target: 60, startedSecondsAgo: 90, remaining: 40, isResting: true)
        )

        await manager.handleForeground()

        XCTAssertEqual(manager.timerState?.isResting, false)
        XCTAssertEqual(manager.timerState?.roundCount, 2)
        await manager.cancelTimer()
    }

    func testSkippingTheRestStartsTheNextRound() async {
        let (manager, _) = makeManager()
        let config = makeConfig(repeatEnabled: true, restSeconds: 60)
        manager.updateConfig(config)
        manager._setTimerStateForTesting(
            makeState(config: config, target: 60, startedSecondsAgo: 5, remaining: 55, isResting: true)
        )

        await manager.startNextRound()

        XCTAssertEqual(manager.timerState?.isResting, false)
        XCTAssertEqual(manager.timerState?.roundCount, 2)
        await manager.cancelTimer()
    }

    func testTheScreenStaysOnOnlyWhileALoopRuns() {
        let loop = makeConfig(repeatEnabled: true)
        XCTAssertTrue(makeState(config: loop, target: 60, startedSecondsAgo: 0, remaining: 60).keepsScreenOn)
        XCTAssertFalse(
            makeState(config: loop, target: 60, startedSecondsAgo: 0, remaining: 60, status: .paused).keepsScreenOn
        )
        XCTAssertFalse(makeState(target: 60, startedSecondsAgo: 0, remaining: 60).keepsScreenOn)
    }

    func testAppActiveRefreshReconcilesForegroundBeforeSlowNetworkCalls() async {
        let (manager, _) = makeManager()
        manager._setTimerStateForTesting(makeState(target: 60, startedSecondsAgo: 40, remaining: 55))
        manager.handleBackground()

        var releaseNetworkGate = false
        var updateLookupStarted = false
        let refreshTask = Task {
            await RandomTimerApp.runAppActiveRefresh(
                handleForeground: { await manager.handleForeground() },
                checkForUpdates: {
                    updateLookupStarted = true
                    while !releaseNetworkGate {
                        try? await Task.sleep(for: .milliseconds(20))
                    }
                    return nil
                },
                onUpdateAvailable: { _ in },
                refreshProAudioPack: {},
                configureMonthlyReminder: {}
            )
        }

        await waitUntil { updateLookupStarted }
        XCTAssertEqual(manager.timerState?.remainingDuration ?? -1, 20, accuracy: tolerance)

        releaseNetworkGate = true
        await refreshTask.value
        await manager.cancelTimer()
    }

    func testTogglingVoiceOffAndBackOnMidTimerResyncsLockScreenCallouts() async {
        let pro = ProManager(readStoreLevel: { .elite })
        await waitUntil { pro.isPro }
        let (manager, notifications) = makeManager(proManager: pro)
        let voiceOn = RandomTimer.TimerConfig(
            minSeconds: 60,
            maxSeconds: 120,
            alarmDuration: 10,
            voiceEnabled: true,
            voiceGender: .male
        )
        manager.updateConfig(voiceOn)
        manager._setTimerStateForTesting(
            makeState(config: voiceOn, target: 120, startedSecondsAgo: 20, remaining: 100)
        )

        let voiceOff = RandomTimer.TimerConfig(
            minSeconds: 60,
            maxSeconds: 120,
            alarmDuration: 10,
            voiceEnabled: false,
            voiceGender: .male
        )
        manager.updateConfig(voiceOff)
        XCTAssertGreaterThanOrEqual(notifications.cancelVoiceCalloutCount, 1)
        XCTAssertEqual(notifications.scheduledVoiceCalloutCount, 0)

        manager.updateConfig(voiceOn)
        await waitUntil { notifications.scheduledVoiceCalloutCount >= 1 }
        XCTAssertGreaterThanOrEqual(notifications.scheduledVoiceCalloutCount, 1)
        await manager.cancelTimer()
    }

    // MARK: - Helpers

    private func pickOldDefaultRange(in manager: TimerManager) {
        manager.updateConfig(makeConfig(minSeconds: 30, maxSeconds: 120))
    }

    /// As on a new install. Puts the simulator's own value back after the test.
    private func resetOldDefaultMove() {
        let key = "activation_first_run_range_nudge_applied"
        let saved = UserDefaults.standard.bool(forKey: key)
        UserDefaults.standard.removeObject(forKey: key)
        addTeardownBlock { UserDefaults.standard.set(saved, forKey: key) }
    }

    /// The app's own storage, in a place that only this test uses.
    private func makeRealStorage() -> StorageService {
        let suite = "AlarmReliabilityTests.\(UUID().uuidString)"
        addTeardownBlock { UserDefaults.standard.removePersistentDomain(forName: suite) }
        return Self.storage(inSuite: suite)
    }

    private nonisolated static func storage(inSuite suite: String) -> StorageService {
        guard let defaults = UserDefaults(suiteName: suite) else {
            preconditionFailure("could not create test storage")
        }
        return StorageService(defaults: defaults)
    }

    /// 10 of 60 seconds ran, but the clock says the timer started long ago.
    private func pauseAndQuit(with storage: StorageService) async {
        let running = makeState(target: 60, startedSecondsAgo: 300, remaining: 50)
        await storage.saveTimerState(running)
        let (manager, _) = makeManager(storage: SavingOnly(storage: storage))
        manager._setTimerStateForTesting(running)

        manager.pauseTimer()
        try? await Task.sleep(for: .milliseconds(500))
    }

    private func waitUntil(_ condition: () -> Bool) async {
        for _ in 0..<50 where !condition() {
            try? await Task.sleep(for: .milliseconds(100))
        }
    }

    private func makeManager(
        storage: TimerStorage = EmptyStorage(),
        liveActivity: TimerLiveActivityHandling = NoLiveActivity(),
        proManager: ProManager = .shared
    ) -> (TimerManager, FakeNotifications) {
        let notifications = FakeNotifications()
        let manager = TimerManager(
            storageService: storage,
            notificationService: notifications,
            liveActivityService: liveActivity,
            backgroundVoiceKeepAliveService: NoKeepAlive(),
            proManager: proManager
        )
        return (manager, notifications)
    }

    private func makeConfig(
        minSeconds: Int = 5,
        maxSeconds: Int = 60,
        alarmDuration: Int = 10,
        repeatEnabled: Bool = false,
        repeatRounds: Int = 0,
        restSeconds: Int = 0
    ) -> RandomTimer.TimerConfig {
        RandomTimer.TimerConfig(
            minSeconds: minSeconds,
            maxSeconds: maxSeconds,
            alarmDuration: alarmDuration,
            repeatEnabled: repeatEnabled,
            repeatRounds: repeatRounds,
            restSeconds: restSeconds
        )
    }

    private func makeState(
        config: RandomTimer.TimerConfig? = nil,
        target: TimeInterval,
        startedSecondsAgo: TimeInterval,
        remaining: TimeInterval,
        status: RandomTimer.TimerStatus = .running,
        roundCount: Int = 1,
        isResting: Bool = false
    ) -> RandomTimer.TimerState {
        RandomTimer.TimerState(
            config: config ?? makeConfig(),
            targetDuration: target,
            startedAt: Date().addingTimeInterval(-startedSecondsAgo),
            remainingDuration: remaining,
            status: status,
            roundCount: roundCount,
            isResting: isResting
        )
    }
}

// MARK: - Fakes

@MainActor
private final class FakeNotifications: TimerNotificationHandling {
    private(set) var scheduledAlarmDates: [Date] = []
    private(set) var restOverDates: [Date] = []
    private(set) var cancelPendingCount = 0
    private(set) var playAlarmCount = 0
    private(set) var scheduledVoiceCalloutCount = 0
    private(set) var cancelVoiceCalloutCount = 0
    let didTapAlarmNotification = false

    func scheduleAlarmNotification(at date: Date, soundType: RandomTimer.SoundType) async {
        scheduledAlarmDates.append(date)
    }
    func scheduleRestOverNotification(at date: Date, nextRound: Int) async { restOverDates.append(date) }
    func cancelPendingNotifications() async { cancelPendingCount += 1 }
    func playAlarmSound(type: RandomTimer.SoundType, volume: Float) { playAlarmCount += 1 }

    var isPermissionQuestionOpen = false
    func requestNotificationPermission() async {
        while isPermissionQuestionOpen { try? await Task.sleep(for: .milliseconds(20)) }
    }
    func scheduleVoiceCalloutNotifications(
        totalDurationSeconds: Int,
        elapsedSeconds: Int,
        gender: RandomTimer.VoiceGender
    ) async {
        scheduledVoiceCalloutCount += 1
    }
    func cancelVoiceCalloutNotifications() {
        cancelVoiceCalloutCount += 1
    }
    func stopAlarmSound() {}
    func silenceAlarm() {}
    func startVibration() {}
    func stopVibration() {}
    func playPreviewSound(type: RandomTimer.SoundType, volume: Float) {}
    func updatePreviewVolume(_ volume: Float) {}
    func previewVolume(type: RandomTimer.SoundType, volume: Float) {}
    func stopPreview() {}
    func clearNotificationTapFlag() {}
    func scheduleReengagementReminder() {}
    func cancelReengagementReminders() {}
    func scheduleMonthlyContentReminder(releaseMonth: String, now: Date) {}
    func cancelMonthlyContentReminder() {}
}

/// The App Store, which answers when the test says so.
@MainActor
private final class SlowStore {
    var level: RandomTimer.EntitlementLevel?

    func answer() async -> RandomTimer.EntitlementLevel {
        while level == nil { try? await Task.sleep(for: .milliseconds(20)) }
        return level ?? .none
    }
}

private struct EmptyStorage: TimerStorage {
    func saveConfig(_ config: RandomTimer.TimerConfig) async {}
    func loadConfig() async -> RandomTimer.TimerConfig? { nil }
    func saveTimerState(_ state: RandomTimer.TimerState) async {}
    func loadTimerState() async -> RandomTimer.TimerState? { nil }
    func clearTimerState() async {}
    func loadConfigSync() -> RandomTimer.TimerConfig? { nil }
    func loadTimerStateSync() -> RandomTimer.TimerState? { nil }
    func clearTimerStateSync() {}
}

/// Writes for real, but starts empty, so the manager being tested doesn't restore anything itself.
private struct SavingOnly: TimerStorage {
    let storage: StorageService

    func saveConfig(_ config: RandomTimer.TimerConfig) async {}
    func loadConfig() async -> RandomTimer.TimerConfig? { nil }
    func saveTimerState(_ state: RandomTimer.TimerState) async { await storage.saveTimerState(state) }
    func loadTimerState() async -> RandomTimer.TimerState? { nil }
    func clearTimerState() async { await storage.clearTimerState() }
    func loadConfigSync() -> RandomTimer.TimerConfig? { nil }
    func loadTimerStateSync() -> RandomTimer.TimerState? { nil }
    func clearTimerStateSync() {}
}

@MainActor
private struct NoLiveActivity: TimerLiveActivityHandling {
    func start(state: RandomTimer.TimerState) async {}
    func update(state: RandomTimer.TimerState) async {}
    func end() async {}
    func endAll() async {}
}

/// Ending the old Live Activities takes as long as the test wants.
@MainActor
private final class HeldLiveActivity: TimerLiveActivityHandling {
    var isHeld = true
    private(set) var waiting = 0

    func start(state: RandomTimer.TimerState) async {}
    func update(state: RandomTimer.TimerState) async {}
    func end() async {}
    func endAll() async {
        waiting += 1
        while isHeld { try? await Task.sleep(for: .milliseconds(20)) }
    }
}

@MainActor
private struct NoKeepAlive: BackgroundVoiceKeepAliveHandling {
    let isActive = false
    func start() {}
    func stop() {}
}
