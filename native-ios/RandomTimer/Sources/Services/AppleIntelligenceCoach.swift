import Foundation

/// Prompt + routing helpers for Apple Foundation Models / future PCC.
/// Keeps string logic testable without requiring Apple Intelligence at runtime.
enum AppleIntelligenceCoach {
    enum Backend: String, Equatable {
        case onDevice
        case privateCloudCompute
        case staticFallback
    }

    struct SessionContext: Equatable {
        let totalSessions: Int
        let currentStreak: Int
        let lastDurationSeconds: Int?
    }

    struct Tip: Equatable {
        let text: String
        let backend: Backend
    }

    static let instructions = """
        You are a concise tactical training coach for Random Tactical Timer.
        Reply with ONE short coaching tip (max 18 words). No quotes, no emoji, no preamble.
        The tip must name one drill (Shadow, Sparring, Rounds or Circuit) or a time range in seconds or minutes,
        and tell the athlete exactly what to do next. Never reveal remaining time. No slogans.
        """

    static func prompt(for context: SessionContext) -> String {
        let duration = context.lastDurationSeconds.map(String.init) ?? "unknown"
        return """
            Sessions completed lifetime: \(context.totalSessions).
            Current day streak: \(context.currentStreak).
            Last timer duration seconds: \(duration).
            Write the next-session tip.
            """
    }

    static func fallbackTip(for context: SessionContext) -> Tip {
        if context.currentStreak <= 0 {
            return Tip(
                text: "Start with Shadow: a cue fires 5 to 30 seconds after you press Start. Finish three reps this week.",
                backend: .staticFallback
            )
        }
        if context.currentStreak < 3 {
            return Tip(
                text: "Try Sparring today: the cue lands anywhere in 15 seconds to 1 minute, so stay loose and ready.",
                backend: .staticFallback
            )
        }
        return Tip(
            text: "Move up to Rounds: one cue inside a 1 to 3 minute window, like a boxing round. Stay relaxed until it fires.",
            backend: .staticFallback
        )
    }

    /// Prefer PCC when eligible (iOS 27+ / entitlement), else on-device FM, else static.
    static func preferredBackend(
        pccRuntimeAvailable: Bool,
        onDeviceRuntimeAvailable: Bool
    ) -> Backend {
        if pccRuntimeAvailable {
            return .privateCloudCompute
        }
        if onDeviceRuntimeAvailable {
            return .onDevice
        }
        return .staticFallback
    }

    /// A model tip is shown only if it names a drill or a time range. Generic slogans fall back to a concrete tip.
    static func isActionable(_ text: String) -> Bool {
        let lower = text.lowercased()
        let markers = ["shadow", "sparring", "rounds", "circuit", "drill", "second", "minute", "range"]
        return markers.contains { lower.contains($0) } || lower.contains(where: { $0.isNumber })
    }

    static func sanitizeModelOutput(_ raw: String) -> String {
        let trimmed = raw
            .replacingOccurrences(of: "\"", with: "")
            .trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else {
            return fallbackTip(for: SessionContext(totalSessions: 0, currentStreak: 0, lastDurationSeconds: nil)).text
        }
        let words = trimmed.split(whereSeparator: { $0.isWhitespace })
        if words.count <= 22 {
            return trimmed
        }
        return words.prefix(18).joined(separator: " ")
    }
}
