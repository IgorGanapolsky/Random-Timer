package com.iganapolsky.randomtimer.stats

import com.google.common.truth.Truth.assertThat
import org.junit.Test

class TacticalCoachTest {
    @Test
    fun tipIsHiddenBeforeFirstCompletedSession() {
        assertThat(TacticalCoach.tipFor(totalSessions = 0, currentStreak = 0)).isNull()
    }

    @Test
    fun tipEncouragesProtectingShortStreak() {
        val tip = TacticalCoach.tipFor(totalSessions = 2, currentStreak = 2)
        assertThat(tip).isNotNull()
        assertThat(tip!!.lowercase()).contains("streak")
    }

    @Test
    fun tipReinforcesStrongStreakAtThreeDaysOrMore() {
        val tip = TacticalCoach.tipFor(totalSessions = 5, currentStreak = 3)
        assertThat(tip).isNotNull()
        assertThat(tip!!.lowercase()).contains("rep")
    }

    @Test
    fun drillShareMessageIncludesRangeStatsAndPlayStoreLink() {
        val message =
            TacticalCoach.drillShareMessage(
                rangeText = "5s - 15s",
                totalSessions = 7,
                currentStreak = 3,
            )
        assertThat(message).contains("5s - 15s")
        assertThat(message).contains("7 drills logged")
        assertThat(message).contains("3-day streak")
        assertThat(message).contains(TacticalCoach.PLAY_STORE_URL)
    }

    @Test
    fun drillShareMessageHandlesZeroSessionsCleanly() {
        val message =
            TacticalCoach.drillShareMessage(
                rangeText = "",
                totalSessions = 0,
                currentStreak = 0,
            )
        assertThat(message).contains("unpredictable tactical drill on Random Tactical Timer")
        assertThat(message).contains(TacticalCoach.PLAY_STORE_URL)
    }
}
