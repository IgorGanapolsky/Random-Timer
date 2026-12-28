import SwiftUI
import XCTest
@testable import RandomTimer

/// Tests for CircularTimerView animation math functions.
/// Must match Android CircularTimerTest animation parity assertions.
@MainActor
final class CircularTimerViewTests: XCTestCase {

    // -- fastOutSlowIn easing curve tests --

    func testFastOutSlowInAtZero() {
        let result = CircularTimerView.fastOutSlowIn(0.0)
        XCTAssertEqual(result, 0.0, accuracy: 0.001)
    }

    func testFastOutSlowInAtOne() {
        let result = CircularTimerView.fastOutSlowIn(1.0)
        XCTAssertEqual(result, 1.0, accuracy: 0.001)
    }

    func testFastOutSlowInIsMonotonicallyIncreasing() {
        var previous = 0.0
        for i in 1...100 {
            let t = Double(i) / 100.0
            let result = CircularTimerView.fastOutSlowIn(t)
            XCTAssertGreaterThanOrEqual(result, previous, "fastOutSlowIn must be monotonically increasing at t=\(t)")
            previous = result
        }
    }

    func testFastOutSlowInMidpoint() {
        // CubicBezier(0.4, 0.0, 0.2, 1.0) at t=0.5 should be roughly 0.8
        // (it's a fast-out-slow-in curve, so it's past halfway by t=0.5)
        let result = CircularTimerView.fastOutSlowIn(0.5)
        XCTAssertGreaterThan(result, 0.5)
        XCTAssertLessThan(result, 1.0)
    }

    // -- computePulseT tests --

    func testComputePulseTAtZeroIsZero() {
        let result = CircularTimerView.computePulseT(0.0)
        XCTAssertEqual(result, 0.0, accuracy: 0.001)
    }

    func testComputePulseTAtHalfIsOne() {
        // At cycle=0.5, the pulse should be at its peak (1.0)
        // because first half goes 0→1 and second half goes 1→0
        let result = CircularTimerView.computePulseT(0.5)
        XCTAssertEqual(result, 1.0, accuracy: 0.01)
    }

    func testComputePulseTAtOneReturnsToZero() {
        // At cycle=0.999... (near 1.0), should be back near 0
        let result = CircularTimerView.computePulseT(0.999)
        XCTAssertEqual(result, 0.0, accuracy: 0.05)
    }

    func testComputePulseTMirrorsAroundHalf() {
        // computePulseT uses fastOutSlowIn in both halves.
        // First half: fastOutSlowIn(cycle * 2) going up
        // Second half: 1 - fastOutSlowIn((cycle - 0.5) * 2) going down
        // So computePulseT(0.25) = fastOutSlowIn(0.5)
        //    computePulseT(0.75) = 1 - fastOutSlowIn(0.5)
        // They sum to 1.0, not equal each other (since the easing is nonlinear)
        let firstQuarter = CircularTimerView.computePulseT(0.25)
        let thirdQuarter = CircularTimerView.computePulseT(0.75)
        XCTAssertEqual(firstQuarter + thirdQuarter, 1.0, accuracy: 0.01)
    }

    func testComputePulseTFirstHalfIncreases() {
        var previous = 0.0
        for i in 1...49 {
            let cycle = Double(i) / 100.0
            let result = CircularTimerView.computePulseT(cycle)
            XCTAssertGreaterThanOrEqual(result, previous, "Pulse must increase in first half at cycle=\(cycle)")
            previous = result
        }
    }

    func testComputePulseTSecondHalfDecreases() {
        var previous = 1.0
        for i in 51...99 {
            let cycle = Double(i) / 100.0
            let result = CircularTimerView.computePulseT(cycle)
            XCTAssertLessThanOrEqual(result, previous, "Pulse must decrease in second half at cycle=\(cycle)")
            previous = result
        }
    }

    func testComputePulseTRangeIsBounded() {
        // Pulse should always be in [0, 1]
        for i in 0...100 {
            let cycle = Double(i) / 100.0
            let result = CircularTimerView.computePulseT(cycle)
            XCTAssertGreaterThanOrEqual(result, 0.0, "Pulse out of range at cycle=\(cycle)")
            XCTAssertLessThanOrEqual(result, 1.0, "Pulse out of range at cycle=\(cycle)")
        }
    }

    func testPausedStatusDoesNotBreatheText() {
        XCTAssertFalse(CircularTimerView.shouldBreatheText(for: .paused))
        XCTAssertTrue(CircularTimerView.shouldResetTextBreathing(for: .paused))
    }

    func testRunningStatusBreathesText() {
        XCTAssertTrue(CircularTimerView.shouldBreatheText(for: .running))
        XCTAssertFalse(CircularTimerView.shouldResetTextBreathing(for: .running))
    }

    // MARK: - Ring by phase (must match Android CircularTimerTest)

    func testRingColorNamesThePhase() {
        XCTAssertEqual(CircularTimerView.ringColor(for: .running, isResting: false), .timerActive)
        XCTAssertEqual(CircularTimerView.ringColor(for: .running, isResting: true), .timerWarning)
        XCTAssertEqual(CircularTimerView.ringColor(for: .paused, isResting: false), .textSecondary)
        XCTAssertEqual(CircularTimerView.ringColor(for: .paused, isResting: true), .textSecondary)
        XCTAssertEqual(CircularTimerView.ringColor(for: .alarm, isResting: false), .timerComplete)
        XCTAssertEqual(CircularTimerView.ringColor(for: .complete, isResting: false), .timerComplete)
    }

    func testRingNeverHintsThatTheAlarmIsClose() {
        for closeToAlarm: RandomTimer.TimerStatus in [.warning, .danger] {
            XCTAssertEqual(
                CircularTimerView.ringColor(for: closeToAlarm, isResting: false),
                CircularTimerView.ringColor(for: .running, isResting: false)
            )
            XCTAssertEqual(
                CircularTimerView.ringAlpha(for: closeToAlarm, pulseT: 0.5),
                CircularTimerView.ringAlpha(for: .running, pulseT: 0.5)
            )
        }
        XCTAssertEqual(CircularTimerView.ringSweep(progress: 0.9, isResting: false), 1)
    }

    func testRingEmptiesDuringARest() {
        XCTAssertEqual(CircularTimerView.ringSweep(progress: 0, isResting: true), 1)
        XCTAssertEqual(CircularTimerView.ringSweep(progress: 0.75, isResting: true), 0.25)
        XCTAssertEqual(CircularTimerView.ringSweep(progress: 2, isResting: true), 0)
    }

    func testRingStaysBrightEnoughToSeeAcrossAGym() {
        XCTAssertEqual(CircularTimerView.ringAlpha(for: .running, pulseT: 0), 0.6, accuracy: 0.001)
        XCTAssertEqual(CircularTimerView.ringAlpha(for: .running, pulseT: 1), 1, accuracy: 0.001)
        XCTAssertEqual(CircularTimerView.ringAlpha(for: .paused, pulseT: 0), 0.75, accuracy: 0.001)
        XCTAssertEqual(CircularTimerView.ringAlpha(for: .alarm, pulseT: 0), 1)
    }

    func testRingShrinksOnAShortPhoneSoTheButtonsStayOnScreen() {
        func height(shrinks: Bool, room: CGFloat) -> CGFloat {
            let ring = CircularTimerView(progress: 0, status: .running, rangeText: "5s - 10s", shrinksToFit: shrinks)
            return UIHostingController(rootView: ring).sizeThatFits(in: CGSize(width: 375, height: room)).height
        }
        XCTAssertEqual(height(shrinks: true, room: 280), 280, accuracy: 1)
        XCTAssertEqual(height(shrinks: true, room: 700), height(shrinks: false, room: 700), accuracy: 1)
        XCTAssertGreaterThan(height(shrinks: false, room: 280), 300)
    }

    func testTextStaysInsideTheRing() {
        let insideEdge = CircularTimerView.glowInset + CircularTimerView.strokeWidth / 2
        XCTAssertGreaterThan(CircularTimerView.textInset, insideEdge)
    }

    func testLoopBadgeTextShowsOffStateWhenDisabled() {
        let result = ActiveTimerScreen.loopBadgeText(enabled: false, repeatRounds: 4, roundCount: 2)
        XCTAssertEqual(result, "Loop Off")
    }

    func testLoopBadgeTextShowsInfiniteLoopWhenNoRoundCapIsSet() {
        let result = ActiveTimerScreen.loopBadgeText(enabled: true, repeatRounds: 0, roundCount: 3)
        XCTAssertEqual(result, "Infinite Loop")
    }

    func testLoopBadgeTextShowsFiniteRoundProgress() {
        let result = ActiveTimerScreen.loopBadgeText(enabled: true, repeatRounds: 5, roundCount: 2)
        XCTAssertEqual(result, "Loop On · Round 2/5")
    }

    func testLoopBadgeTextClampsVisibleRoundToConfiguredLimit() {
        let result = ActiveTimerScreen.loopBadgeText(enabled: true, repeatRounds: 3, roundCount: 8)
        XCTAssertEqual(result, "Loop On · Round 3/3")
    }

    func testVoiceBadgeTextShowsOnStateWhenEnabled() {
        XCTAssertEqual(ActiveTimerScreen.voiceBadgeText(enabled: true, isPro: true), "Voice Callouts On")
    }

    func testVoiceBadgeTextShowsOffStateWhenDisabled() {
        XCTAssertEqual(ActiveTimerScreen.voiceBadgeText(enabled: false, isPro: true), "Voice Callouts Off")
    }

    func testVoiceBadgeTextShowsLockedStateForFreeUsersEvenWhenConfigIsStaleOn() {
        XCTAssertEqual(ActiveTimerScreen.voiceBadgeText(enabled: true, isPro: false), "Voice Callouts Locked")
    }

    func testVoiceBadgeIsHiddenForFreeUsers() {
        XCTAssertFalse(ActiveTimerScreen.shouldShowVoiceBadge(isPro: false))
        XCTAssertTrue(ActiveTimerScreen.shouldShowVoiceBadge(isPro: true))
    }
}
