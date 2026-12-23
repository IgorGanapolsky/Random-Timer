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
