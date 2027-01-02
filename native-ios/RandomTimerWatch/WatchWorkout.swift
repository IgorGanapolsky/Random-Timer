@preconcurrency import HealthKit

/// The workout that keeps the app running, and tapping, while the wrist is down.
@MainActor
final class WatchWorkout: NSObject {
    /// Another app took over, or the workout failed.
    var onLost: (() -> Void)?
    /// The workout is over; true if it is in Health now.
    var onFinished: ((Bool) -> Void)?

    private let store = HKHealthStore()
    private var session: HKWorkoutSession?
    /// Workouts that are stopping, and whether to save each.
    private var ending: [ObjectIdentifier: (save: Bool, generation: Int)] = [:]
    private var startCount = 0

    var isRunning: Bool { session != nil }

    /// Asks for Health access if the user has not answered yet. False if Health can't be used.
    func askPermission() async -> Bool {
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--no-health") { return false }
        #endif
        guard HKHealthStore.isHealthDataAvailable() else { return false }
        try? await store.requestAuthorization(toShare: [HKObjectType.workoutType()], read: [])
        return store.authorizationStatus(for: .workoutType()) == .sharingAuthorized
    }

    /// Starts a workout. `recovering` takes back the one that was running before the app was restarted.
    func start(recovering: Bool) async -> Bool {
        startCount += 1
        let thisStart = startCount
        guard await askPermission() else { return false }
        let recovered = recovering ? await activeWorkout() : nil
        await waitForEnding()
        // A newer drill, or the end of this one, came in the meantime.
        guard thisStart == startCount else { return isRunning }
        if let recovered {
            adopt(recovered)
            return true
        }
        let configuration = HKWorkoutConfiguration()
        configuration.activityType = .martialArts
        configuration.locationType = .indoor
        guard let new = try? HKWorkoutSession(healthStore: store, configuration: configuration) else { return false }
        adopt(new)
        let start = Date()
        new.startActivity(with: start)
        do {
            try await new.associatedWorkoutBuilder().beginCollection(at: start)
            return isRunning
        } catch {
            if session === new { session = nil }
            new.end()
            return false
        }
    }

    func pause() { session?.pause() }
    func resume() { session?.resume() }

    func end(save: Bool) {
        startCount += 1
        guard let stopping = session else { return }
        session = nil
        ending[ObjectIdentifier(stopping)] = (save, startCount)
        stopping.stopActivity(with: Date())
    }

    /// Ends a workout that has no drill any more, after a crash for example.
    func discardLeftover() async {
        guard HKHealthStore.isHealthDataAvailable(),
              store.authorizationStatus(for: .workoutType()) == .sharingAuthorized,
              let leftover = await activeWorkout(),
              session == nil else { return }
        adopt(leftover)
        end(save: false)
    }

    private func adopt(_ new: HKWorkoutSession) {
        new.delegate = self
        session = new
    }

    /// watchOS allows one workout at a time, so the last one has to be over first.
    private func waitForEnding() async {
        for _ in 0..<60 where !ending.isEmpty {
            try? await Task.sleep(for: .milliseconds(50))
        }
    }

    /// The completion handler version, because "no workout and no error" is a normal answer.
    private func activeWorkout() async -> HKWorkoutSession? {
        await withCheckedContinuation { continuation in
            store.recoverActiveWorkoutSession { session, _ in continuation.resume(returning: session) }
        }
    }

    private func finish(_ stopped: HKWorkoutSession, at date: Date, save: Bool, generation: Int) async {
        let builder = stopped.associatedWorkoutBuilder()
        var saved = false
        do {
            try await builder.endCollection(at: date)
            if save {
                // The saved workout can be nil without an error while the watch is locked.
                saved = await withCheckedContinuation { continuation in
                    builder.finishWorkout { workout, error in
                        continuation.resume(returning: workout != nil && error == nil)
                    }
                }
            } else {
                builder.discardWorkout()
            }
        } catch {
            builder.discardWorkout()
        }
        stopped.end()
        ending[ObjectIdentifier(stopped)] = nil
        // An old workout can finish after another drill has started.
        if generation == startCount { onFinished?(saved) }
    }

    private func changed(_ changed: HKWorkoutSession, to state: HKWorkoutSessionState, at date: Date) {
        switch state {
        case .stopped:
            if let pending = ending[ObjectIdentifier(changed)] {
                Task { await finish(changed, at: date, save: pending.save, generation: pending.generation) }
            } else {
                lose(changed)
            }
        case .ended:
            lose(changed)
        default:
            break
        }
    }

    private func lose(_ lost: HKWorkoutSession) {
        ending[ObjectIdentifier(lost)] = nil
        guard lost === session else { return }
        session = nil
        onLost?()
    }
}

extension WatchWorkout: HKWorkoutSessionDelegate {
    nonisolated func workoutSession(
        _ workoutSession: HKWorkoutSession,
        didChangeTo toState: HKWorkoutSessionState,
        from fromState: HKWorkoutSessionState,
        date: Date
    ) {
        Task { @MainActor in changed(workoutSession, to: toState, at: date) }
    }

    nonisolated func workoutSession(_ workoutSession: HKWorkoutSession, didFailWithError error: any Error) {
        Task { @MainActor in lose(workoutSession) }
    }
}
