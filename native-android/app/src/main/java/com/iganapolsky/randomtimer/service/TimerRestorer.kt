package com.iganapolsky.randomtimer.service

import com.iganapolsky.randomtimer.domain.repository.TimerRepository
import javax.inject.Inject

/** Brings the saved timer back after the phone restarts. */
class TimerRestorer
    @Inject
    constructor(
        private val repository: TimerRepository,
        private val serviceController: TimerServiceController,
    ) {
        suspend fun restore(nowMillis: Long = System.currentTimeMillis()) {
            // TODO: start the service with the saved timer
        }
    }
