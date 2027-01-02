import Foundation

/// User-facing copy for monthly Pro audio drop reminders.
enum ProMonthlyContentMessaging {
    struct Copy: Equatable {
        let title: String
        let body: String
    }

    static func monthLabel(releaseMonth: String) -> String {
        let trimmed = releaseMonth.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            return fallbackMonthLabel()
        }

        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US_POSIX")
        formatter.dateFormat = "yyyy-MM"
        guard let date = formatter.date(from: trimmed) else {
            return fallbackMonthLabel()
        }

        let display = DateFormatter()
        display.locale = Locale(identifier: "en_US")
        display.dateFormat = "MMMM yyyy"
        return display.string(from: date)
    }

    static func notificationCopy(releaseMonth: String) -> Copy {
        let label = monthLabel(releaseMonth: releaseMonth)
        return Copy(
            title: "New Audio Drops for \(label)",
            body: "Your Sound Arsenal has new tactical callouts. Open the app to train with the latest pack."
        )
    }

    /// 10 AM on the next 1st, if the pack is from the month that starts then. Otherwise nil: the pack
    /// is already out, so calling it new that day would be wrong.
    static func reminderDate(
        releaseMonth: String,
        now: Date,
        timeZone: TimeZone = .current
    ) -> DateComponents? {
        // Pack months are Gregorian, whatever calendar the phone uses.
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = timeZone
        guard let next = calendar.nextDate(
            after: now,
            matching: DateComponents(day: 1, hour: 10, minute: 0, second: 0),
            matchingPolicy: .nextTime
        ) else { return nil }

        var fireDate = calendar.dateComponents([.year, .month, .day, .hour, .minute], from: next)
        let fireMonth = String(format: "%04d-%02d", fireDate.year ?? 0, fireDate.month ?? 0)
        guard fireMonth == releaseMonth.trimmingCharacters(in: .whitespacesAndNewlines) else { return nil }
        fireDate.calendar = calendar
        return fireDate
    }

    private static func fallbackMonthLabel() -> String {
        let formatter = DateFormatter()
        formatter.locale = Locale(identifier: "en_US")
        formatter.dateFormat = "MMMM yyyy"
        return formatter.string(from: Date())
    }
}
