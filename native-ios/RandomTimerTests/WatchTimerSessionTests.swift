import XCTest
@testable import RandomTimer

final class WatchTimerSessionTests: XCTestCase {
    /// The test target compiles its own copy of this type too; these tests need the app's.
    private typealias TimerConfig = RandomTimer.TimerConfig

    private let start = Date(timeIntervalSinceReferenceDate: 0)
    private let rounds = TimerConfig(minSeconds: 150, maxSeconds: 210, alarmDuration: 5, repeatEnabled: true, restSeconds: 60)
    private let signals = TimerConfig(minSeconds: 5, maxSeconds: 10, alarmDuration: 2, repeatEnabled: true)

    private func session(_ config: TimerConfig, seed: UInt64 = 7) -> WatchTimerSession {
        WatchTimerSession(config: config, seed: seed, startedAt: start)
    }

    func testReschedulingCannotCancelTheNewBatch() {
        let old = WatchCueBatch()
        let replacement = WatchCueBatch()
        let pending = Set(replacement.identifiers)
        XCTAssertEqual(pending.count, WatchCueBatch.limit)
        XCTAssertTrue(pending.isDisjoint(with: old.identifiers))
        XCTAssertFalse(pending.contains(old.identifier(0)))
    }

    func testWatchCanRecoverIdentifiersAfterRelaunch() throws {
        let original = WatchCueBatch()
        let restored = WatchCueBatch(id: try XCTUnwrap(UUID(uuidString: original.id.uuidString)))
        let events = session(signals).upcomingEvents(limit: WatchCueBatch.limit)
        XCTAssertEqual(events.count, WatchCueBatch.limit)
        XCTAssertEqual(events.indices.map(original.identifier), restored.identifiers)
    }

    func testPausedRunKeepsItsOriginalCueAfterRelaunch() throws {
        var timer = session(rounds)
        let original = timer.phaseEndsAt
        timer.pause(at: start + 4)
        let data = try JSONEncoder().encode(timer)
        var restored = try JSONDecoder().decode(WatchTimerSession.self, from: data)
        XCTAssertTrue(restored.upcomingEvents(limit: WatchCueBatch.limit).isEmpty)
        restored.resume(at: start + 20)
        XCTAssertEqual(restored.phaseEndsAt, original + 16)
        XCTAssertEqual(restored.upcomingEvents(limit: 1).first?.date, original + 16)
    }

    func testRoundsStayInRangeAndDiffer() {
        let session = session(rounds)
        let durations = (1...200).map(session.roundDuration)
        XCTAssertTrue(durations.allSatisfy { (150...210).contains($0) })
        XCTAssertGreaterThan(Set(durations).count, 190)
        XCTAssertLessThan(durations.min()!, 160)
        XCTAssertGreaterThan(durations.max()!, 200)
    }

    func testSameSeedGivesSameRoundsAndAnotherSeedDoesNot() {
        XCTAssertEqual(session(rounds).roundDuration(3), session(rounds).roundDuration(3))
        XCTAssertNotEqual(session(rounds).roundDuration(3), session(rounds, seed: 8).roundDuration(3))
    }

    func testRoundThenSignalThenRestThenNextRound() {
        var session = session(rounds)
        let first = session.roundDuration(1)
        XCTAssertEqual(session.advance(to: start + first - 0.1), [])
        XCTAssertEqual(session.phase, .round)
        XCTAssertEqual(session.advance(to: start + first), [.signal(round: 1)])
        XCTAssertEqual(session.phase, .signal)
        XCTAssertEqual(session.advance(to: start + first + 5), [])
        XCTAssertEqual(session.phase, .rest)
        XCTAssertEqual(session.advance(to: start + first + 65), [.restOver(nextRound: 2)])
        XCTAssertEqual(session.phase, .round)
        XCTAssertEqual(session.round, 2)
    }

    func testSignalsDrillGoesOnWithoutRest() {
        var session = session(signals)
        _ = session.advance(to: start + session.roundDuration(1) + 2)
        XCTAssertEqual(session.phase, .round)
        XCTAssertEqual(session.round, 2)
    }

    func testCatchesUpAfterTheAppWasSuspended() {
        var stepped = session(rounds)
        var jumped = session(rounds)
        for second in stride(from: 0.0, through: 1800, by: 1) { _ = stepped.advance(to: start + second) }
        let events = jumped.advance(to: start + 1800)
        XCTAssertEqual(stepped, jumped)
        XCTAssertGreaterThan(events.count, 6)
    }

    func testSingleRunFinishes() {
        var session = session(TimerConfig(minSeconds: 5, maxSeconds: 10, alarmDuration: 2, repeatEnabled: false, restSeconds: 60))
        XCTAssertEqual(session.advance(to: start + 60), [.signal(round: 1), .finished])
        XCTAssertEqual(session.phase, .finished)
        XCTAssertEqual(session.activeTime(at: start + 900), session.roundDuration(1) + 2, accuracy: 0.001)
    }

    func testStopsAfterTheLastRound() {
        var session = session(TimerConfig(minSeconds: 5, maxSeconds: 10, alarmDuration: 2, repeatEnabled: true, repeatRounds: 3))
        XCTAssertEqual(session.advance(to: start + 600).last, .finished)
        XCTAssertEqual(session.round, 3)
    }

    func testPauseMovesTheSignalAndDoesNotCountAsTraining() {
        var session = session(rounds)
        let end = session.phaseEndsAt
        session.pause(at: start + 10)
        XCTAssertEqual(session.advance(to: start + 1000), [])
        XCTAssertEqual(session.upcomingEvents(limit: 5), [])
        XCTAssertEqual(session.activeTime(at: start + 1000), 10, accuracy: 0.001)
        session.resume(at: start + 40)
        XCTAssertEqual(session.phaseEndsAt.timeIntervalSince(end), 30, accuracy: 0.001)
        XCTAssertFalse(session.isPaused)
    }

    func testSilenceLastsForOneSignalOnly() {
        var session = session(signals)
        session.silence()
        XCTAssertFalse(session.isSilenced)
        let first = session.roundDuration(1)
        _ = session.advance(to: start + first)
        session.silence()
        XCTAssertTrue(session.isSilenced)
        _ = session.advance(to: start + first + 2)
        XCTAssertFalse(session.isSilenced)
    }

    func testUpcomingEventsMatchWhatHappensLater() {
        var session = session(rounds)
        let upcoming = session.upcomingEvents(limit: 6)
        XCTAssertEqual(upcoming.count, 6)
        XCTAssertEqual(upcoming.map(\.date), upcoming.map(\.date).sorted())
        for item in upcoming { XCTAssertEqual(session.advance(to: item.date), [item.event]) }
    }

    func testUpcomingEventsStopWithTheRun() {
        let once = TimerConfig(minSeconds: 5, maxSeconds: 10, alarmDuration: 2, repeatEnabled: false)
        XCTAssertEqual(session(once).upcomingEvents(limit: 60).map(\.event), [.signal(round: 1)])
    }

    func testSurvivesARestartOfTheApp() throws {
        var original = session(rounds)
        _ = original.advance(to: start + 400)
        original.pause(at: start + 401)
        let copy = try JSONDecoder().decode(WatchTimerSession.self, from: JSONEncoder().encode(original))
        XCTAssertEqual(copy, original)
    }
}

final class WatchSyncPayloadTests: XCTestCase {
    private typealias TimerConfig = RandomTimer.TimerConfig

    func testRoundTrip() {
        let payload = WatchSyncPayload(config: TimerConfig(minSeconds: 12, maxSeconds: 48, repeatEnabled: true), isPro: false)
        XCTAssertEqual(WatchSyncPayload(applicationContext: payload.applicationContext), payload)
    }

    /// WatchConnectivity only takes property list values.
    func testContextIsAPropertyList() {
        let payload = WatchSyncPayload(config: .default, isPro: true)
        XCTAssertTrue(PropertyListSerialization.propertyList(payload.applicationContext, isValidFor: .binary))
    }

    func testFreeUserGetsAtMostFiveMinutes() {
        let long = TimerConfig(minSeconds: 60, maxSeconds: 1800, useExtendedRange: true)
        XCTAssertEqual(WatchSyncPayload(config: long, isPro: false).config.maxSeconds, 300)
        XCTAssertEqual(WatchSyncPayload(config: long, isPro: true).config.maxSeconds, 1800)
    }

    /// Right after installing, watchOS says the iPhone app is missing while it already delivers settings from it.
    func testDeliveredSettingsCountEvenIfTheIPhoneAppIsReportedMissing() {
        let payload = WatchSyncPayload(config: TimerConfig(minSeconds: 10, maxSeconds: 20), isPro: true)
        let update = WatchPhoneUpdate(context: payload.applicationContext, delivered: true, companionInstalled: false)
        XCTAssertEqual(update, .apply(payload))
    }

    func testOldSettingsAreForgottenOnceTheIPhoneAppIsGone() {
        let context = WatchSyncPayload(config: .default, isPro: true).applicationContext
        XCTAssertEqual(WatchPhoneUpdate(context: context, delivered: false, companionInstalled: false), .forget)
    }

    func testNothingHappensBeforeTheIPhoneHasSentAnything() {
        XCTAssertEqual(WatchPhoneUpdate(context: [:], delivered: false, companionInstalled: true), .nothing)
    }

    func testUnknownContentIsIgnored() {
        XCTAssertNil(WatchSyncPayload(applicationContext: [:]))
        XCTAssertNil(WatchSyncPayload(applicationContext: ["config": Data([1]), "isPro": true]))
    }

    func testRangeSetOnTheWatchKeepsTheOtherSettingsAndTheLimit() {
        let base = TimerConfig(minSeconds: 5, maxSeconds: 30, repeatEnabled: true, restSeconds: 30)
        let free = base.withRange(minSeconds: 60, maxSeconds: 900, repeatEnabled: false, isPro: false)
        XCTAssertEqual([free.minSeconds, free.maxSeconds, free.restSeconds], [60, 300, 30])
        XCTAssertFalse(free.repeatEnabled)
        XCTAssertEqual(base.withRange(minSeconds: 60, maxSeconds: 900, repeatEnabled: true, isPro: true).maxSeconds, 900)
    }

    func testDrillsWorkTheSameAsOnTheIPhone() {
        for preset in TimerPreset.defaults {
            let config = TimerConfig(preset: preset)
            XCTAssertEqual(config.minSeconds, preset.minSeconds)
            XCTAssertEqual(config.maxSeconds, preset.maxSeconds)
            XCTAssertEqual(config.alarmDuration, preset.kind.alarmDuration)
            XCTAssertEqual(config.restSeconds, preset.kind.restSeconds)
            XCTAssertTrue(config.repeatEnabled)
            XCTAssertEqual(config, config.clamped(isPro: false))
        }
    }
}
