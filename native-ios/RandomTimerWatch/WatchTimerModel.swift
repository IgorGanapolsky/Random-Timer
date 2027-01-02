import Foundation
import Observation
import WatchKit

/// Runs the drills on the watch: starts and stops them, taps the wrist and keeps the last settings.
@MainActor
@Observable
final class WatchTimerModel {
    static let shared = WatchTimerModel()

    /// The user's own timer, from the iPhone or set on the watch.
    private(set) var config = TimerConfig(minSeconds: 5, maxSeconds: 30, repeatEnabled: true)
    private(set) var isPro = false
    private(set) var session: WatchTimerSession?
    /// nil until Health has answered.
    private(set) var savedToHealth: Bool?

    @ObservationIgnored private let workout = WatchWorkout()
    @ObservationIgnored private let alerts = WatchAlerts()
    @ObservationIgnored private let phone = WatchPhoneLink()
    @ObservationIgnored private let defaults = UserDefaults.standard
    @ObservationIgnored private var loop: Task<Void, Never>?
    @ObservationIgnored private var launched = false
    /// A Health or notification question is on the screen.
    @ObservationIgnored private var isAsking = false

    private enum Key {
        static let config = "watch.config"
        static let isPro = "watch.isPro"
        static let session = "watch.session"
        static let savedAt = "watch.session.savedAt"
        static let phonePayload = "watch.phonePayload"
    }

    /// A drill older than this isn't brought back when the app starts again.
    private static let restoreLimit: TimeInterval = 3600
    /// Shorter drills aren't worth an entry in Health.
    private static let shortestSavedWorkout: TimeInterval = 60

    // MARK: - Launch

    func launch() {
        guard !launched else { return }
        launched = true
        #if DEBUG
        if ProcessInfo.processInfo.arguments.contains("--reset") {
            defaults.removePersistentDomain(forName: Bundle.main.bundleIdentifier ?? "")
        }
        #endif
        isPro = defaults.bool(forKey: Key.isPro)
        if let stored: TimerConfig = load(Key.config) { config = stored.clamped(isPro: isPro) }

        workout.onLost = { [weak self] in self?.scheduleAlerts() }
        workout.onFinished = { [weak self] saved in self?.savedToHealth = saved }
        phone.onPayload = { [weak self] in self?.apply($0) }
        phone.onCompanionRemoved = { [weak self] in self?.forgetPhone() }
        phone.activate()
        restoreSession()
    }

    func appBecameActive() {
        if launched { phone.activate() }
        guard let session, session.phase != .finished, !session.isPaused else { return }
        run()
        // Only some coming signals fit in the notification queue, so top it up.
        if !workout.isRunning { scheduleAlerts() }
    }

    private func restoreSession() {
        let savedAt = defaults.object(forKey: Key.savedAt) as? Date ?? .distantPast
        guard var stored: WatchTimerSession = load(Key.session),
              stored.phase != .finished,
              (0..<Self.restoreLimit).contains(Date().timeIntervalSince(savedAt)) else {
            alerts.cancel()
            save(nil)
            Task { await workout.discardLeftover() }
            return
        }
        _ = stored.advance(to: Date())
        guard stored.phase != .finished else {
            alerts.cancel()
            save(nil)
            Task { await workout.discardLeftover() }
            return
        }
        if stored.isPaused { alerts.cancel() }
        session = stored
        run()
        startWorkout(recovering: true)
    }

    // MARK: - Settings

    func setRange(minSeconds: Int, maxSeconds: Int, repeatEnabled: Bool) {
        config = config.withRange(
            minSeconds: minSeconds,
            maxSeconds: maxSeconds,
            repeatEnabled: repeatEnabled,
            isPro: isPro
        )
        store(config, Key.config)
    }

    /// Takes over what the iPhone sent, once. Without the check, every launch would undo a change made on the watch.
    private func apply(_ payload: WatchSyncPayload) {
        if let last = defaults.dictionary(forKey: Key.phonePayload),
           WatchSyncPayload(applicationContext: last) == payload { return }
        defaults.set(payload.applicationContext, forKey: Key.phonePayload)
        isPro = payload.isPro
        defaults.set(isPro, forKey: Key.isPro)
        config = payload.config
        store(config, Key.config)
    }

    /// A confirmed uninstall is different from an unreachable phone. Keep local edits
    /// within the free bounds. A workout in progress has its own immutable config.
    private func forgetPhone() {
        defaults.removeObject(forKey: Key.phonePayload)
        guard isPro else { return }
        isPro = false
        defaults.set(false, forKey: Key.isPro)
        config = config.clamped(isPro: false)
        store(config, Key.config)
    }

    // MARK: - Drill controls

    func start(preset: TimerPreset) {
        start(config: TimerConfig(preset: preset), drillID: preset.id)
    }

    func startOwnTimer() {
        start(config: config, drillID: nil)
    }

    private func start(config: TimerConfig, drillID: String?) {
        // A duplicate tap or Shortcut must not discard a live or paused run.
        if isAsking { return }
        if let session, session.phase != .finished { return }
        isAsking = true
        Task {
            // The clock starts after the user has answered, so no signal goes off behind a question.
            if !(await workout.askPermission()) { _ = await alerts.askPermission() }
            isAsking = false
            begin(config: config, drillID: drillID)
        }
    }

    private func begin(config: TimerConfig, drillID: String?) {
        alerts.cancel()
        savedToHealth = nil
        let new = WatchTimerSession(config: config, drillID: drillID, startedAt: Date())
        session = new
        save(new)
        WKInterfaceDevice.current().play(.start)
        run()
        startWorkout()
    }

    func togglePause() {
        guard var current = session, current.phase != .finished else { return }
        if current.isPaused {
            current.resume(at: Date())
            workout.resume()
        } else {
            current.pause(at: Date())
            workout.pause()
        }
        session = current
        save(current)
        WKInterfaceDevice.current().play(.click)
        if current.isPaused {
            loop?.cancel()
            alerts.cancel()
        } else {
            run()
            if !workout.isRunning { scheduleAlerts() }
        }
    }

    func silence() {
        session?.silence()
        save(session)
    }

    func end() {
        guard let current = session else { return }
        loop?.cancel()
        alerts.cancel()
        if current.phase != .finished { workout.end(save: shouldSave(current)) }
        session = nil
        save(nil)
    }

    private func shouldSave(_ session: WatchTimerSession) -> Bool {
        session.activeTime(at: Date()) >= Self.shortestSavedWorkout
    }

    // MARK: - Running

    private func run() {
        loop?.cancel()
        loop = Task { [weak self] in
            while !Task.isCancelled {
                guard let wait = self?.tick() else { return }
                try? await Task.sleep(for: .seconds(wait))
            }
        }
    }

    /// Brings the drill up to now, taps the wrist if needed and returns how long nothing more will happen.
    private func tick() -> TimeInterval? {
        guard var current = session, !current.isPaused, current.phase != .finished else { return nil }
        let now = Date()
        let events = current.advance(to: now)
        if current != session {
            session = current
            save(current)
        }
        let untilNextPhase = max(current.phaseEndsAt.timeIntervalSince(now), 0.02)
        switch current.phase {
        case .finished:
            alerts.cancel()
            WKInterfaceDevice.current().play(.success)
            workout.end(save: shouldSave(current))
            return nil
        case .signal where !current.isSilenced:
            WKInterfaceDevice.current().play(.notification)
            return min(1, untilNextPhase)
        case .round:
            if case .restOver = events.last { WKInterfaceDevice.current().play(.start) }
            return untilNextPhase
        case .signal, .rest:
            return untilNextPhase
        }
    }

    /// A workout keeps the app running with the wrist down. Without one, notifications give the signals.
    private func startWorkout(recovering: Bool = false) {
        guard let seed = session?.seed else { return }
        Task {
            guard session?.seed == seed, session?.phase != .finished else { return }
            let running = await workout.start(recovering: recovering)
            // Stop and a new start may both occur during authorization.
            guard session?.seed == seed, session?.phase != .finished else { return }
            guard let session else { return }
            guard running else {
                scheduleAlerts()
                return
            }
            alerts.cancel()
            if session.isPaused { workout.pause() }
        }
    }

    private func scheduleAlerts() {
        guard let session else { return }
        alerts.schedule(session)
    }

    // MARK: - Storage

    private func save(_ session: WatchTimerSession?) {
        guard let session else {
            defaults.removeObject(forKey: Key.session)
            return
        }
        store(session, Key.session)
        defaults.set(Date(), forKey: Key.savedAt)
    }

    private func store(_ value: some Encodable, _ key: String) {
        defaults.set(try? JSONEncoder().encode(value), forKey: key)
    }

    private func load<Value: Decodable>(_ key: String) -> Value? {
        defaults.data(forKey: key).flatMap { try? JSONDecoder().decode(Value.self, from: $0) }
    }
}
