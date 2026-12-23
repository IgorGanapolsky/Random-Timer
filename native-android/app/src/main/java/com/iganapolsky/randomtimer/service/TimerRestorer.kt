package com.iganapolsky.randomtimer.service

import com.iganapolsky.randomtimer.domain.repository.TimerRepository
import kotlinx.coroutines.flow.first
import javax.inject.Inject

/** Brings the saved timer back after the phone restarts. */
class TimerRestorer
    @Inject
    constructor(
        private val repository: TimerRepository,
        private val serviceController: TimerServiceController,
    ) {
        suspend fun restore(nowMillis: Long = System.currentTimeMillis()) {
            val saved = repository.getActiveTimer().first() ?: return
            val state = saved.afterRestart(nowMillis)
            if (state == null) {
                repository.clearActiveTimer()
            } else {
                serviceController.restoreTimer(state)
            }
        }
    }
