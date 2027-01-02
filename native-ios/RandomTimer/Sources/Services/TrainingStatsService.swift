import Combine
import Foundation

func effectiveTrainingStreak(
    storedStreak: Int,
    lastTrainingDate: Date?,
    now: Date = Date(),
    calendar: Calendar = .current
) -> Int {
    guard storedStreak > 0, let lastTrainingDate else { return 0 }
    let today = calendar.startOfDay(for: now)
    let lastDay = calendar.startOfDay(for: lastTrainingDate)
    let daysBetween = calendar.dateComponents([.day], from: lastDay, to: today).day ?? 0
    return daysBetween > 1 ? 0 : storedStreak
}

/// Tracks training session count and consecutive-day streaks using UserDefaults.
@MainActor
final class TrainingStatsService: ObservableObject { // swiftlint:disable:this no_observable_object
    static let shared = TrainingStatsService()

    private let defaults = UserDefaults.standard
    private let totalSessionsKey = "training_total_sessions"
    private let lastTrainingDateKey = "training_last_date"
    private let streakKey = "training_streak"

    @Published private(set) var totalSessions: Int = 0
    @Published private(set) var currentStreak: Int = 0

    private init() {
        totalSessions = defaults.integer(forKey: totalSessionsKey)
        refreshStreak()
    }

    func refreshStreak(now: Date = Date(), calendar: Calendar = .current) {
        let storedStreak = defaults.integer(forKey: streakKey)
        let lastDate = defaults.object(forKey: lastTrainingDateKey) as? Date
        let normalized = effectiveTrainingStreak(
            storedStreak: storedStreak,
            lastTrainingDate: lastDate,
            now: now,
            calendar: calendar
        )
        if normalized != storedStreak {
            defaults.set(normalized, forKey: streakKey)
        }
        currentStreak = normalized
    }

    func recordSession() {
        // Increment total
        let total = defaults.integer(forKey: totalSessionsKey) + 1
        defaults.set(total, forKey: totalSessionsKey)

        // Update streak
        let today = Calendar.current.startOfDay(for: Date())
        let lastDate = defaults.object(forKey: lastTrainingDateKey) as? Date
        let lastDay = lastDate.map { Calendar.current.startOfDay(for: $0) }
        let existingStreak = defaults.integer(forKey: streakKey)
        let updatedStreak: Int

        if let lastDay = lastDay {
            let daysBetween = Calendar.current.dateComponents([.day], from: lastDay, to: today).day ?? 0
            if daysBetween == 1 {
                // Consecutive day -- increment streak
                updatedStreak = existingStreak + 1
            } else if daysBetween > 1 {
                // Streak broken -- reset to 1
                updatedStreak = 1
            } else {
                // daysBetween == 0 means same day, streak stays
                updatedStreak = max(1, existingStreak)
            }
        } else {
            // First ever session
            updatedStreak = 1
        }

        defaults.set(updatedStreak, forKey: streakKey)
        defaults.set(today, forKey: lastTrainingDateKey)
        totalSessions = total
        currentStreak = updatedStreak
    }
}
