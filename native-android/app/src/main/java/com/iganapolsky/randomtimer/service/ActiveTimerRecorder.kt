package com.iganapolsky.randomtimer.service

import android.util.Log
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.domain.repository.TimerRepository
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChangedBy
import kotlinx.coroutines.flow.dropWhile
import kotlinx.coroutines.launch
import java.io.IOException
import javax.inject.Inject
import javax.inject.Singleton

/**
 * Keeps the saved timer in step with the running one, so a restart brings back the right timer
 * and never one that was already stopped or finished.
 *
 * Writes run in the app's scope, in order, so the last one survives the service being destroyed.
 */
@Singleton
class ActiveTimerRecorder
    @Inject
    constructor(
        private val repository: TimerRepository,
        scope: CoroutineScope,
    ) {
        private val changes = Channel<TimerState?>(Channel.UNLIMITED)

        init {
            scope.launch {
                for (state in changes) write(state)
            }
        }

        /** Records each start, pause, resume, extension, reset, new round and end, but not every tick. */
        suspend fun record(states: Flow<TimerState?>) {
            states
                // A new service has no timer yet. That must not erase one waiting to be restored.
                .dropWhile { it == null }
                .distinctUntilChangedBy { state ->
                    state?.let { listOf(it.status, it.targetDuration, it.startedAt, it.roundCount) }
                }.collect { changes.trySend(it) }
        }

        private suspend fun write(state: TimerState?) {
            try {
                when (state?.status) {
                    TimerStatus.RUNNING, TimerStatus.PAUSED, TimerStatus.WARNING, TimerStatus.DANGER,
                    // For loops, which go on after the alarm.
                    TimerStatus.ALARM,
                    ->
                        repository.saveActiveTimer(state)
                    TimerStatus.IDLE, TimerStatus.COMPLETE, null ->
                        repository.clearActiveTimer()
                }
            } catch (error: IOException) {
                Log.w("ActiveTimerRecorder", "Could not save the active timer", error)
            }
        }
    }
