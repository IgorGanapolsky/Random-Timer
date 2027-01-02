package com.iganapolsky.randomtimer.stats

/**
 * On-device tactical coaching copy and post-drill viral share formatter.
 * Mirrors iOS AppleIntelligenceCoach fallback tips and ActiveTimerScreen.drillShareMessage
 * with zero network or cloud dependencies.
 */
object TacticalCoach {
    const val PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.iganapolsky.randomtimer"

    fun tipFor(
        totalSessions: Int,
        currentStreak: Int,
    ): String? {
        if (totalSessions <= 0) {
            return null
        }
        return when {
            currentStreak <= 0 ->
                "Start a short focused rep now \u2014 three completions this week unlocks real training."
            currentStreak < 3 ->
                "Protect the streak: one more disciplined timer today keeps tomorrow easy."
            else ->
                "Streak strong \u2014 stack another clean rep before the day ends."
        }
    }

    fun drillShareMessage(
        rangeText: String,
        totalSessions: Int,
        currentStreak: Int,
    ): String {
        val sessionPart = if (totalSessions > 0) " ($totalSessions drills logged" else ""
        val streakPart =
            when {
                totalSessions > 0 && currentStreak > 0 -> ", $currentStreak-day streak)"
                totalSessions > 0 -> ")"
                else -> ""
            }
        val trimmedRange = rangeText.trim()
        val rangePart = if (trimmedRange.isEmpty()) "unpredictable" else "$trimmedRange unpredictable"
        return "Just completed a $rangePart tactical drill$sessionPart$streakPart on Random Tactical Timer. " +
            PLAY_STORE_URL
    }
}
