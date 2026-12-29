import Foundation

/// One run of the timer on Apple Watch: rounds of secret length, their signals and the rests between them.
///
/// It works from the clock instead of counting seconds, so it stays right after watchOS suspends the app.
/// The seed fixes the length of every round in advance. That lets the watch schedule the coming signals as
/// notifications when it can't keep the app running.
struct WatchTimerSession: Codable, Equatable, Sendable {
    enum Phase: String, Codable, Sendable {
        case round
        case signal
        case rest
        case finished
    }

    enum Event: Equatable, Sendable {
        case signal(round: Int)
        case restOver(nextRound: Int)
        case finished
    }

    struct ScheduledEvent: Equatable, Sendable {
        let date: Date
        let event: Event
    }

    let config: TimerConfig
    let drillID: String?
    let seed: UInt64
    private(set) var round = 1
    private(set) var phase: Phase = .round
    private(set) var phaseStartedAt: Date
    private(set) var pausedAt: Date?
    private(set) var isSilenced = false
    /// Time spent in phases that are over, without pauses.
    private(set) var completedPhaseTime: TimeInterval = 0

    init(config: TimerConfig, drillID: String? = nil, seed: UInt64 = .random(in: .min ... .max), startedAt: Date) {
        self.config = config
        self.drillID = drillID
        self.seed = seed
        phaseStartedAt = startedAt
    }

    var isPaused: Bool { pausedAt != nil }

    var hasNextRound: Bool {
        config.repeatEnabled && (config.repeatRounds == 0 || round < config.repeatRounds)
    }

    var phaseEndsAt: Date { phaseStartedAt.addingTimeInterval(phaseDuration) }

    private var phaseDuration: TimeInterval {
        switch phase {
        case .round: roundDuration(round)
        case .signal: config.alarmDurationInterval
        case .rest: TimeInterval(config.restSeconds)
        case .finished: 0
        }
    }

    /// Never show this: the length of a round is the secret the app is about.
    func roundDuration(_ round: Int) -> TimeInterval {
        guard config.minDuration < config.maxDuration else { return config.minDuration }
        var generator = SeededGenerator(state: seed &+ UInt64(round) &* SeededGenerator.step)
        return .random(in: config.minDuration...config.maxDuration, using: &generator)
    }

    /// Time trained so far, without pauses.
    func activeTime(at now: Date) -> TimeInterval {
        guard phase != .finished else { return completedPhaseTime }
        return completedPhaseTime + min(max((pausedAt ?? now).timeIntervalSince(phaseStartedAt), 0), phaseDuration)
    }

    /// Moves on through every phase that is over at `now` and returns what happened on the way.
    mutating func advance(to now: Date) -> [Event] {
        guard !isPaused else { return [] }
        var events: [Event] = []
        while phase != .finished, now >= phaseEndsAt {
            let end = phaseEndsAt
            completedPhaseTime += phaseDuration
            switch phase {
            case .round:
                phase = .signal
                events.append(.signal(round: round))
            case .signal:
                isSilenced = false
                if !hasNextRound {
                    phase = .finished
                    events.append(.finished)
                } else if config.restSeconds > 0 {
                    phase = .rest
                } else {
                    phase = .round
                    round += 1
                }
            case .rest:
                phase = .round
                round += 1
                events.append(.restOver(nextRound: round))
            case .finished:
                break
            }
            phaseStartedAt = end
        }
        return events
    }

    mutating func pause(at now: Date) {
        guard !isPaused, phase != .finished else { return }
        pausedAt = now
    }

    mutating func resume(at now: Date) {
        guard let pausedAt else { return }
        phaseStartedAt += now.timeIntervalSince(pausedAt)
        self.pausedAt = nil
    }

    /// Stops the taps of the signal that is going off. The run goes on as planned.
    mutating func silence() {
        if phase == .signal { isSilenced = true }
    }

    /// The next signals and round starts, in order. Empty while paused.
    func upcomingEvents(limit: Int) -> [ScheduledEvent] {
        guard !isPaused else { return [] }
        var copy = self
        var result: [ScheduledEvent] = []
        while result.count < limit, copy.phase != .finished {
            let date = copy.phaseEndsAt
            result += copy.advance(to: date)
                .filter { $0 != .finished }
                .map { ScheduledEvent(date: date, event: $0) }
        }
        return result
    }
}

/// SplitMix64: the same seed always gives the same numbers.
private struct SeededGenerator: RandomNumberGenerator {
    static let step: UInt64 = 0x9E37_79B9_7F4A_7C15
    var state: UInt64

    mutating func next() -> UInt64 {
        state &+= Self.step
        var value = state
        value = (value ^ (value >> 30)) &* 0xBF58_476D_1CE4_E5B9
        value = (value ^ (value >> 27)) &* 0x94D0_49BB_1331_11EB
        return value ^ (value >> 31)
    }
}

/// Persist just the random batch ID so a relaunched Watch can cancel its own cues.
/// Distinct batches make concurrent cancellation and rescheduling safe.
struct WatchCueBatch: Sendable {
    static let limit = 60
    let id: UUID

    init(id: UUID = UUID()) { self.id = id }

    func identifier(_ index: Int) -> String { "drill-\(id.uuidString)-\(index)" }
    var identifiers: [String] { (0..<Self.limit).map(identifier) }
}
