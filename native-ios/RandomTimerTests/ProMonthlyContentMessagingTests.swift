import XCTest
import UserNotifications
@testable import RandomTimer

final class ProMonthlyContentMessagingTests: XCTestCase {
    func testMonthLabelFormatsReleaseMonth() {
        XCTAssertEqual(ProMonthlyContentMessaging.monthLabel(releaseMonth: "2026-05"), "May 2026")
    }

    func testNotificationCopyUsesDynamicMonth() {
        let copy = ProMonthlyContentMessaging.notificationCopy(releaseMonth: "2026-05")
        XCTAssertEqual(copy.title, "New Audio Drops for May 2026")
        XCTAssertTrue(copy.body.contains("Sound Arsenal"))
    }

    func testReminderIsOnlyForAPackFromTheMonthItFiresIn() throws {
        let utc = try XCTUnwrap(TimeZone(identifier: "UTC"))
        func reminderMonth(_ pack: String, at now: String) throws -> Int? {
            let date = try XCTUnwrap(ISO8601DateFormatter().date(from: now))
            return ProMonthlyContentMessaging.reminderDate(releaseMonth: pack, now: date, timeZone: utc)?.month
        }

        XCTAssertNil(try reminderMonth("2026-07", at: "2026-12-23T21:00:00Z"), "months old")
        XCTAssertNil(try reminderMonth("2026-12", at: "2026-12-23T21:00:00Z"), "already out")
        XCTAssertNil(try reminderMonth("2026-01", at: "2026-12-23T21:00:00Z"), "right month, wrong year")
        XCTAssertEqual(try reminderMonth("2027-01", at: "2026-12-23T21:00:00Z"), 1)
        XCTAssertEqual(try reminderMonth("2027-01", at: "2027-01-01T09:00:00Z"), 1, "out early on the 1st")
        XCTAssertNil(try reminderMonth("2027-01", at: "2027-01-01T11:00:00Z"), "10 AM has passed")
        XCTAssertNil(try reminderMonth("fallback", at: "2026-12-23T21:00:00Z"))
    }
}

/// Checks what iOS itself holds as scheduled, so a reminder can't claim new audio that isn't there.
@MainActor
final class MonthlyContentReminderTests: XCTestCase {
    override func setUp() async throws {
        // Provisional permission is granted without a prompt. iOS refuses requests without permission.
        let granted = try await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .provisional])
        XCTAssertTrue(granted)
        UNUserNotificationCenter.current().removeAllPendingNotificationRequests()
    }

    override func tearDown() async throws {
        UNUserNotificationCenter.current().removeAllPendingNotificationRequests()
    }

    func testOpeningTheUpdatedAppCancelsTheRepeatingReminderFromOlderVersions() async throws {
        // What 1.3.62 scheduled.
        let content = UNMutableNotificationContent()
        content.title = "New Audio Drops for July 2026"
        let trigger = UNCalendarNotificationTrigger(dateMatching: DateComponents(day: 1, hour: 10), repeats: true)
        try await UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: "monthly_content", content: content, trigger: trigger))
        let before = await monthlyReminders()
        XCTAssertEqual(before.count, 1, "the old reminder must be scheduled for this test to mean anything")

        _ = NotificationService()

        let after = await monthlyReminders(settlingAt: 0)
        XCTAssertEqual(after.map(\.title), [])
    }

    func testNoReminderWhenThePackIsFromAnEarlierMonth() async {
        let service = NotificationService()

        service.scheduleMonthlyContentReminder(releaseMonth: "2026-07", now: Date())

        try? await Task.sleep(for: .seconds(1))
        let reminders = await monthlyReminders(settlingAt: 0)
        XCTAssertEqual(reminders.map(\.title), [])
    }

    func testNoReminderForAPackThatIsAlreadyOut() async throws {
        let service = NotificationService()
        // The next 1st is in another month, so this pack would be old news by then.
        let midMonth = try date(monthsFromNow: 0, day: 15)

        service.scheduleMonthlyContentReminder(releaseMonth: month(of: midMonth), now: midMonth)

        try? await Task.sleep(for: .seconds(1))
        let reminders = await monthlyReminders(settlingAt: 0)
        XCTAssertEqual(reminders.map(\.title), [])
    }

    func testAPackForTheComingMonthIsAnnouncedOnceOnThe1st() async throws {
        let service = NotificationService()
        let midMonth = try date(monthsFromNow: 0, day: 15)
        let nextFirst = try date(monthsFromNow: 1, day: 1)

        service.scheduleMonthlyContentReminder(releaseMonth: month(of: nextFirst), now: midMonth)

        let reminders = await monthlyReminders(settlingAt: 1)
        let reminder = try XCTUnwrap(reminders.first)
        XCTAssertFalse(reminder.repeats, "a repeating reminder would name the same month again and again")
        XCTAssertEqual(reminder.nextDate, nextFirst)
    }

    // MARK: - Helpers

    private var calendar: Calendar { Calendar(identifier: .gregorian) }

    /// 10 AM on `day`, counted from the current month so that iOS still has the 1st ahead of it.
    private func date(monthsFromNow months: Int, day: Int) throws -> Date {
        let thisMonth = calendar.dateComponents([.year, .month], from: Date())
        let parts = DateComponents(year: thisMonth.year, month: (thisMonth.month ?? 0) + months, day: day, hour: 10)
        return try XCTUnwrap(calendar.date(from: parts))
    }

    private func month(of date: Date) -> String {
        let parts = calendar.dateComponents([.year, .month], from: date)
        return String(format: "%04d-%02d", parts.year ?? 0, parts.month ?? 0)
    }

    /// What the tests need from a notification request, which itself can't leave the callback.
    private struct Reminder: Sendable {
        let title: String
        let repeats: Bool
        let nextDate: Date?
    }

    /// iOS applies changes a moment later, so wait up to 5 seconds for the expected count.
    private func monthlyReminders(settlingAt count: Int = 1) async -> [Reminder] {
        var found: [Reminder] = []
        for _ in 0..<50 {
            found = await scheduledMonthlyReminders()
            if found.count == count { break }
            try? await Task.sleep(for: .milliseconds(100))
        }
        return found
    }

    private func scheduledMonthlyReminders() async -> [Reminder] {
        await withCheckedContinuation { continuation in
            UNUserNotificationCenter.current().getPendingNotificationRequests { @Sendable requests in
                continuation.resume(returning: requests
                    .filter { $0.identifier.hasPrefix("monthly_content") }
                    .map {
                        Reminder(
                            title: $0.content.title,
                            repeats: $0.trigger?.repeats ?? false,
                            nextDate: ($0.trigger as? UNCalendarNotificationTrigger)?.nextTriggerDate()
                        )
                    })
            }
        }
    }
}
