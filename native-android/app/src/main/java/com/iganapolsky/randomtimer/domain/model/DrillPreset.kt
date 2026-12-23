package com.iganapolsky.randomtimer.domain.model

/**
 * A one-tap drill on the home screen, the same four as on iOS. Ranges stay inside the free
 * 5-minute cap so they work for every user.
 */
enum class DrillPreset(
    val title: String,
    val minSeconds: Int,
    val maxSeconds: Int,
) {
    SHADOW("Shadow", minSeconds = 5, maxSeconds = 30),
    SPARRING("Sparring", minSeconds = 15, maxSeconds = 60),
    ROUNDS("Rounds", minSeconds = 30, maxSeconds = 120),
    CIRCUIT("Circuit", minSeconds = 60, maxSeconds = 180),
    ;

    fun isSelected(config: TimerConfig): Boolean =
        !config.useExtendedRange &&
            config.minSeconds == minSeconds &&
            config.maxSeconds == maxSeconds

    /** Switches to the free range, so a Pro user's saved 1H window is kept instead of overwritten. */
    fun applyTo(config: TimerConfig): TimerConfig =
        config.copy(
            minSeconds = minSeconds,
            maxSeconds = maxSeconds,
            hiddenMode = false,
            useExtendedRange = false,
        )
}
