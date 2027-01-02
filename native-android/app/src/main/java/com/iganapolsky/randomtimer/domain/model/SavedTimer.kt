package com.iganapolsky.randomtimer.domain.model

import kotlin.time.Duration
import kotlin.time.Duration.Companion.milliseconds
import kotlin.time.Duration.Companion.minutes

/** A timer as it was last written to storage. */
data class SavedTimer(
    val state: TimerState,
    val savedAtMillis: Long,
) {
    /**
     * The timer to bring back after the phone restarts, or null if there is nothing to bring back.
     *
     * Time spent switched off counts. A timer that ended while the phone was off comes back with
     * no time left, so its alarm sounds late instead of never, unless it ended too long ago to matter.
     * A loop whose alarm was sounding goes on with its rest or next round. Any other alarm is over.
     */
    fun afterRestart(nowMillis: Long): TimerState? =
        when (state.status) {
            TimerStatus.PAUSED -> state
            TimerStatus.RUNNING, TimerStatus.WARNING, TimerStatus.DANGER -> {
                val elapsed = (nowMillis - savedAtMillis).coerceAtLeast(0).milliseconds
                val remaining = state.remainingDuration - elapsed
                if (remaining < -MISSED_ALARM_LIMIT) {
                    null
                } else {
                    state.copy(
                        remainingDuration = remaining.coerceAtLeast(Duration.ZERO),
                        status = TimerStatus.RUNNING,
                    )
                }
            }
            TimerStatus.ALARM -> {
                val alarmAge = (nowMillis - savedAtMillis).milliseconds
                if (state.hasNextRound && alarmAge <= MISSED_ALARM_LIMIT) state.afterRound(nowMillis) else null
            }
            TimerStatus.IDLE, TimerStatus.COMPLETE -> null
        }

    companion object {
        /** An alarm missed by more than this is dropped instead of sounding after a restart. */
        val MISSED_ALARM_LIMIT = 10.minutes
    }
}
