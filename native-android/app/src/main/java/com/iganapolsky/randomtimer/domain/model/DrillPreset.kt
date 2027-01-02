package com.iganapolsky.randomtimer.domain.model

/** What the alarm means in a drill, and how the drill repeats. */
enum class DrillKind(
    val summary: String,
    val alarmDuration: Int,
    val restSeconds: Int,
) {
    /** The alarm is a cue to move, so it is short and the next one follows at once. */
    SIGNALS("The alarm is your signal to move. It repeats at random.", alarmDuration = 2, restSeconds = 0),

    /** The alarm ends a round of unknown length. */
    ROUNDS("The alarm ends each round by surprise.", alarmDuration = 5, restSeconds = 60),
}

/**
 * A one-tap drill on the home screen, the same five as on iOS. Ranges stay inside the free
 * 5-minute cap so they work for every user.
 */
enum class DrillPreset(
    val title: String,
    val minSeconds: Int,
    val maxSeconds: Int,
    val kind: DrillKind,
) {
    REACTION("Reaction", minSeconds = 5, maxSeconds = 15, DrillKind.SIGNALS),
    SHADOWBOXING("Shadowboxing", minSeconds = 10, maxSeconds = 30, DrillKind.SIGNALS),
    GRAPPLING("Grappling", minSeconds = 15, maxSeconds = 45, DrillKind.SIGNALS),
    BOXING("Boxing", minSeconds = 120, maxSeconds = 180, DrillKind.ROUNDS),
    MMA("MMA", minSeconds = 180, maxSeconds = 300, DrillKind.ROUNDS),
    ;

    fun isSelected(config: TimerConfig): Boolean =
        !config.useExtendedRange &&
            config.minSeconds == minSeconds &&
            config.maxSeconds == maxSeconds

    /** One line on how the drill works with the current settings. */
    fun summary(
        config: TimerConfig,
        formatSeconds: (Int) -> String,
    ): String =
        if (config.repeatEnabled && config.restSeconds > 0) {
            "${kind.summary} Rest ${formatSeconds(config.restSeconds)}, then go again."
        } else {
            kind.summary
        }

    /** Switches to the free range, so a Pro user's saved 1H window is kept instead of overwritten. */
    fun applyTo(config: TimerConfig): TimerConfig =
        config.copy(
            minSeconds = minSeconds,
            maxSeconds = maxSeconds,
            hiddenMode = false,
            useExtendedRange = false,
            alarmDuration = kind.alarmDuration,
            repeatEnabled = true,
            restSeconds = kind.restSeconds,
        )
}
