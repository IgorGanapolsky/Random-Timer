package com.iganapolsky.randomtimer.service

import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import com.google.common.truth.Truth.assertThat
import com.iganapolsky.randomtimer.billing.ProManager
import com.iganapolsky.randomtimer.data.repository.TimerRepositoryImpl
import com.iganapolsky.randomtimer.domain.model.EntitlementLevel
import com.iganapolsky.randomtimer.domain.model.SavedTimer
import com.iganapolsky.randomtimer.domain.model.SoundType
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.domain.repository.TimerRepository
import io.mockk.every
import io.mockk.mockk
import io.mockk.slot
import io.mockk.verify
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.runTest
import org.junit.Test
import java.nio.file.Files
import kotlin.time.Duration
import kotlin.time.Duration.Companion.minutes
import kotlin.time.Duration.Companion.seconds

/** What happens to the saved timer when the phone restarts. */
class TimerRestorerTest {
    private val serviceController = mockk<TimerServiceController>(relaxed = true)

    private val running =
        TimerState(
            config = TimerConfig.DEFAULT,
            targetDuration = 5.minutes,
            remainingDuration = 4.minutes,
            status = TimerStatus.RUNNING,
            startedAt = 1L,
            roundCount = 3,
        )

    @Test
    fun `a running timer carries on, with the time the phone was off taken away`() =
        runTest {
            restartAfter(90.seconds, running)

            verify(exactly = 1) { serviceController.restoreTimer(running.copy(remainingDuration = 150.seconds)) }
        }

    @Test
    fun `a paused timer stays paused with the same time left`() =
        runTest {
            val paused = running.copy(status = TimerStatus.PAUSED)

            restartAfter(60.minutes, paused)

            verify(exactly = 1) { serviceController.restoreTimer(paused) }
        }

    @Test
    fun `an alarm missed while the phone was off sounds after the restart`() =
        runTest {
            restartAfter(6.minutes, running)

            verify(exactly = 1) { serviceController.restoreTimer(running.copy(remainingDuration = Duration.ZERO)) }
        }

    @Test
    fun `an alarm missed long ago is forgotten`() =
        runTest {
            val repository = restartAfter(4.minutes + SavedTimer.MISSED_ALARM_LIMIT + 1.seconds, running)

            verify(exactly = 0) { serviceController.restoreTimer(any()) }
            assertThat(repository.getActiveTimer().first()).isNull()
        }

    @Test
    fun `a timer that already finished does not come back`() =
        runTest {
            restartAfter(1.seconds, running.copy(remainingDuration = Duration.ZERO, status = TimerStatus.COMPLETE))

            verify(exactly = 0) { serviceController.restoreTimer(any()) }
        }

    @Test
    fun `a loop goes on with its next round if the phone restarted during an alarm`() =
        runTest {
            restartAfter(1.minutes, loopAlarm(rounds = 0))

            val restored = slot<TimerState>()
            verify(exactly = 1) { serviceController.restoreTimer(capture(restored)) }
            val next = restored.captured
            assertThat(next.status).isEqualTo(TimerStatus.RUNNING)
            assertThat(next.roundCount).isEqualTo(4)
            assertThat(next.targetDuration).isAtLeast(next.config.minSeconds.seconds)
            assertThat(next.targetDuration).isAtMost(next.config.maxSeconds.seconds)
            assertThat(next.remainingDuration).isEqualTo(next.targetDuration)
        }

    @Test
    fun `a loop with a rest goes on with the rest if the phone restarted during an alarm`() =
        runTest {
            val alarm = loopAlarm(rounds = 0)
            restartAfter(1.minutes, alarm.copy(config = alarm.config.copy(restSeconds = 60)))

            val restored = slot<TimerState>()
            verify(exactly = 1) { serviceController.restoreTimer(capture(restored)) }
            assertThat(restored.captured.isResting).isTrue()
            assertThat(restored.captured.roundCount).isEqualTo(3)
            assertThat(restored.captured.remainingDuration).isEqualTo(60.seconds)
        }

    @Test
    fun `a rest is still a rest after a restart`() =
        runTest {
            val resting =
                running.copy(
                    config = TimerConfig.DEFAULT.copy(repeatEnabled = true, restSeconds = 60),
                    targetDuration = 60.seconds,
                    remainingDuration = 50.seconds,
                    isResting = true,
                )

            restartAfter(20.seconds, resting)

            verify(exactly = 1) { serviceController.restoreTimer(resting.copy(remainingDuration = 30.seconds)) }
        }

    @Test
    fun `a loop on its last round does not start another after a restart`() =
        runTest {
            val repository = restartAfter(1.minutes, loopAlarm(rounds = 3))

            verify(exactly = 0) { serviceController.restoreTimer(any()) }
            assertThat(repository.getActiveTimer().first()).isNull()
        }

    @Test
    fun `an alarm that is not a loop does not come back after a restart`() =
        runTest {
            val alarm = loopAlarm(rounds = 0)
            restartAfter(1.minutes, alarm.copy(config = alarm.config.copy(repeatEnabled = false)))

            verify(exactly = 0) { serviceController.restoreTimer(any()) }
        }

    @Test
    fun `a loop left off for a long time does not start by itself`() =
        runTest {
            restartAfter(SavedTimer.MISSED_ALARM_LIMIT + 1.seconds, loopAlarm(rounds = 0))

            verify(exactly = 0) { serviceController.restoreTimer(any()) }
        }

    @Test
    fun `nothing happens when no timer was active`() =
        runTest {
            TimerRestorer(createRepository(), serviceController).restore()

            verify(exactly = 0) { serviceController.restoreTimer(any()) }
        }

    @Test
    fun `a clock set back during the restart does not add time`() =
        runTest {
            restartAfter(-60.minutes, running)

            verify(exactly = 1) { serviceController.restoreTimer(running) }
        }

    @Test
    fun `a Pro timer keeps its sound and range before Pro status has loaded`() =
        runTest {
            val pro =
                running.copy(
                    config =
                        TimerConfig.DEFAULT.copy(
                            maxSeconds = 2400,
                            useExtendedRange = true,
                            soundType = SoundType.GONG,
                        ),
                )

            restartAfter(Duration.ZERO, pro)

            verify(exactly = 1) { serviceController.restoreTimer(pro) }
        }

    /** Round 3 of a loop, with its alarm sounding. No limit if [rounds] is 0. */
    private fun loopAlarm(rounds: Int) =
        running.copy(
            config = TimerConfig.DEFAULT.copy(repeatEnabled = true, repeatRounds = rounds),
            remainingDuration = Duration.ZERO,
            status = TimerStatus.ALARM,
        )

    /** Saves [state], then restores it as if the phone came back [off] later. */
    private suspend fun TestScope.restartAfter(
        off: Duration,
        state: TimerState,
    ): TimerRepository {
        val repository = createRepository()
        repository.saveTimerConfig(state.config)
        repository.saveActiveTimer(state)
        val savedAt = requireNotNull(repository.getActiveTimer().first()).savedAtMillis

        TimerRestorer(repository, serviceController).restore(nowMillis = savedAt + off.inWholeMilliseconds)

        return repository
    }

    private fun TestScope.createRepository(): TimerRepository {
        val proManager = mockk<ProManager>(relaxed = true)
        every { proManager.entitlementLevel } returns MutableStateFlow(EntitlementLevel.NONE)
        every { proManager.availableSounds(any()) } returns SoundType.FREE

        return TimerRepositoryImpl(
            PreferenceDataStoreFactory.create(
                scope = backgroundScope,
                produceFile = { Files.createTempFile("timer-restorer-test", ".preferences_pb").toFile() },
            ),
            proManager,
        )
    }
}
