package com.iganapolsky.randomtimer.ui.screens

import android.content.Context
import android.content.SharedPreferences
import com.google.common.truth.Truth.assertThat
import com.iganapolsky.randomtimer.analytics.AnalyticsService
import io.mockk.every
import io.mockk.mockk
import org.junit.Test

class TimerSetupScreenTextTest {
    @Test
    fun repeatLoopDetailTitleShowsRoundSelectionForPro() {
        assertThat(repeatLoopDetailTitle(isPro = true)).isEqualTo("Round Selection")
    }

    @Test
    fun repeatLoopDetailTitleShowsLoopModeForFreeTier() {
        assertThat(repeatLoopDetailTitle(isPro = false)).isEqualTo("Round Selection")
    }

    @Test
    fun repeatLoopDetailSummaryShowsInfiniteRoundsForProWithoutCap() {
        assertThat(repeatLoopDetailSummary(isPro = true, repeatRounds = 0)).isEqualTo("Infinite Rounds")
    }

    @Test
    fun repeatLoopDetailSummaryExplainsFreeTierLockClearly() {
        assertThat(repeatLoopDetailSummary(isPro = false, repeatRounds = 0))
            .isEqualTo("Infinite Loop (Pro: set 1–100 rounds)")
    }

    @Test
    fun startButtonUsesFirstSessionCopyBeforeFirstCompletion() {
        assertThat(primaryStartButtonText(hasFirstCompleted = false)).isEqualTo("Start First Drill")
    }

    @Test
    fun startButtonUsesGenericCopyAfterFirstCompletion() {
        assertThat(primaryStartButtonText(hasFirstCompleted = true)).isEqualTo("Start Timer")
    }

    @Test
    fun readsFirstCompletionFlagFromAnalyticsPreferences() {
        val context = mockk<Context>()
        val prefs = mockk<SharedPreferences>()
        every {
            context.getSharedPreferences(AnalyticsService.PREFS_NAME, Context.MODE_PRIVATE)
        } returns prefs
        every {
            prefs.getBoolean(AnalyticsService.KEY_HAS_COMPLETED, false)
        } returns true

        assertThat(readHasFirstCompleted(context)).isTrue()
    }

    @Test
    fun soundArsenalFooterExplainsPreviewWhenTrialInactive() {
        assertThat(soundArsenalFreeFooterText(canEquipProSounds = false))
            .contains("preview")
    }

    @Test
    fun soundArsenalFooterExplainsTrialEquipWhenActive() {
        assertThat(soundArsenalFreeFooterText(canEquipProSounds = true))
            .contains("Trial active")
    }

    @Test
    fun momentumPillIsHiddenBeforeFirstDrillAndShowsStreakAfter() {
        assertThat(momentumPillText(totalSessions = 0, currentStreak = 0))
            .isNull()
        assertThat(momentumPillText(totalSessions = 1, currentStreak = 0))
            .isEqualTo("1 drill")
        assertThat(momentumPillText(totalSessions = 1, currentStreak = 1))
            .isEqualTo("1d streak · 1 drill")
        assertThat(momentumPillText(totalSessions = 5, currentStreak = 3))
            .isEqualTo("3d streak · 5 drills")
    }
}
