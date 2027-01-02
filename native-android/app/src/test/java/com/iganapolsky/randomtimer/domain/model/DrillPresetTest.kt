package com.iganapolsky.randomtimer.domain.model

import com.google.common.truth.Truth.assertThat
import org.junit.Test

class DrillPresetTest {
    @Test
    fun everyPresetFitsTheFreeRange() {
        for (preset in DrillPreset.entries) {
            assertThat(preset.minSeconds).isLessThan(preset.maxSeconds)
            assertThat(preset.maxSeconds).isAtMost(TimerConfig.MAX_SECONDS_FREE)
        }
    }

    @Test
    fun signalDrillsLoopWithAShortAlarmAndNoRest() {
        val result = DrillPreset.REACTION.applyTo(TimerConfig.DEFAULT.copy(restSeconds = 60))

        assertThat(result.repeatEnabled).isTrue()
        assertThat(result.alarmDuration).isEqualTo(2)
        assertThat(result.restSeconds).isEqualTo(0)
        assertThat(DrillPreset.REACTION.summary(result) { "${it}s" })
            .isEqualTo("The alarm is your signal to move. It repeats at random.")
    }

    @Test
    fun roundDrillsSayHowLongTheRestIs() {
        val result = DrillPreset.MMA.applyTo(TimerConfig.DEFAULT)

        assertThat(DrillPreset.MMA.summary(result) { "${it}s" })
            .isEqualTo("The alarm ends each round by surprise. Rest 60s, then go again.")
        assertThat(DrillPreset.MMA.summary(result.copy(restSeconds = 0)) { "${it}s" })
            .isEqualTo("The alarm ends each round by surprise.")
    }

    @Test
    fun applyingAPresetSelectsItAndKeepsTheOtherSettings() {
        val config =
            TimerConfig.DEFAULT.copy(
                useExtendedRange = true,
                minSeconds = 600,
                maxSeconds = 1800,
                soundType = SoundType.GENTLE,
                volume = 0.3f,
                repeatRounds = 7,
            )

        val result = DrillPreset.BOXING.applyTo(config)

        assertThat(DrillPreset.BOXING.isSelected(result)).isTrue()
        assertThat(result)
            .isEqualTo(
                config.copy(
                    minSeconds = 150,
                    maxSeconds = 210,
                    useExtendedRange = false,
                    hiddenMode = false,
                    alarmDuration = 5,
                    repeatEnabled = true,
                    restSeconds = 60,
                ),
            )
    }

    @Test
    fun anExtendedRangeWithTheSameNumbersIsNotAPreset() {
        val config = DrillPreset.GRAPPLING.applyTo(TimerConfig.DEFAULT).copy(useExtendedRange = true)

        assertThat(DrillPreset.GRAPPLING.isSelected(config)).isFalse()
    }
}
