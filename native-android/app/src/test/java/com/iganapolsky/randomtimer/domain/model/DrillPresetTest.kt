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
    fun theDefaultConfigSelectsShadowOnly() {
        assertThat(DrillPreset.entries.filter { it.isSelected(TimerConfig.DEFAULT) })
            .containsExactly(DrillPreset.SHADOW)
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
                repeatEnabled = true,
                repeatRounds = 7,
            )

        val result = DrillPreset.ROUNDS.applyTo(config)

        assertThat(DrillPreset.ROUNDS.isSelected(result)).isTrue()
        assertThat(result)
            .isEqualTo(config.copy(minSeconds = 30, maxSeconds = 120, useExtendedRange = false, hiddenMode = false))
    }

    @Test
    fun anExtendedRangeWithTheSameNumbersIsNotAPreset() {
        val config = DrillPreset.SPARRING.applyTo(TimerConfig.DEFAULT).copy(useExtendedRange = true)

        assertThat(DrillPreset.SPARRING.isSelected(config)).isFalse()
    }
}
