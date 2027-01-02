package com.iganapolsky.randomtimer.service

import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.domain.repository.TimerRepository
import io.mockk.coVerify
import io.mockk.coVerifyOrder
import io.mockk.confirmVerified
import io.mockk.mockk
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.runTest
import org.junit.Test
import kotlin.time.Duration
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Duration.Companion.seconds

/** The saved timer must match the running one, because it is what comes back after a restart. */
class ActiveTimerRecorderTest {
    private val repository = mockk<TimerRepository>(relaxed = true)
    private val timer = MutableStateFlow<TimerState?>(null)

    private val running =
        TimerState(
            config = TimerConfig.DEFAULT,
            targetDuration = 5.minutes,
            remainingDuration = 5.minutes,
            status = TimerStatus.RUNNING,
            startedAt = 1L,
        )

    @Test
    fun `a timer is saved when it starts, not on every tick`() =
        runTest(UnconfinedTestDispatcher()) {
            record()

            timer.value = running
            timer.value = running.copy(remainingDuration = 299.seconds)
            timer.value = running.copy(remainingDuration = 298.seconds)

            coVerify(exactly = 1) { repository.saveActiveTimer(running) }
            confirmVerified(repository)
        }

    @Test
    fun `pausing, resuming, extending and resetting are saved with the time left`() =
        runTest(UnconfinedTestDispatcher()) {
            record()
            val paused = running.copy(status = TimerStatus.PAUSED, remainingDuration = 2.minutes)
            val resumed = paused.copy(status = TimerStatus.RUNNING)
            val extended = resumed.copy(targetDuration = 10.minutes, remainingDuration = 7.minutes)
            val reset = extended.restartedFromFullDuration(nowMillis = 2L)

            timer.value = running
            timer.value = paused
            timer.value = resumed
            timer.value = extended
            timer.value = reset

            coVerifyOrder {
                repository.saveActiveTimer(running)
                repository.saveActiveTimer(paused)
                repository.saveActiveTimer(resumed)
                repository.saveActiveTimer(extended)
                repository.saveActiveTimer(reset)
            }
        }

    @Test
    fun `a timer stopped from its notification is not kept`() =
        runTest(UnconfinedTestDispatcher()) {
            record()

            timer.value = running
            timer.value = null

            coVerifyOrder {
                repository.saveActiveTimer(running)
                repository.clearActiveTimer()
            }
        }

    @Test
    fun `a sounding alarm and the loop round after it are saved`() =
        runTest(UnconfinedTestDispatcher()) {
            record()
            val alarm = running.copy(status = TimerStatus.ALARM, remainingDuration = Duration.ZERO)
            val nextRound = running.copy(startedAt = 2L, roundCount = 2)

            timer.value = running
            timer.value = alarm
            timer.value = nextRound

            coVerifyOrder {
                repository.saveActiveTimer(running)
                repository.saveActiveTimer(alarm)
                repository.saveActiveTimer(nextRound)
            }
        }

    @Test
    fun `a timer is not kept once its alarm is dismissed or has finished`() =
        runTest(UnconfinedTestDispatcher()) {
            record()
            val alarm = running.copy(status = TimerStatus.ALARM, remainingDuration = Duration.ZERO)

            timer.value = alarm
            timer.value = null
            timer.value = alarm
            timer.value = alarm.copy(status = TimerStatus.COMPLETE)

            coVerifyOrder {
                repository.saveActiveTimer(alarm)
                repository.clearActiveTimer()
                repository.saveActiveTimer(alarm)
                repository.clearActiveTimer()
            }
        }

    @Test
    fun `a new service with no timer does not erase the saved one`() =
        runTest(UnconfinedTestDispatcher()) {
            record()

            coVerify(exactly = 0) { repository.clearActiveTimer() }
        }

    private fun TestScope.record() {
        val recorder = ActiveTimerRecorder(repository, backgroundScope)
        backgroundScope.launch { recorder.record(timer) }
    }
}
