package com.iganapolsky.randomtimer.service

import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import com.google.common.truth.Truth.assertThat
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import org.junit.After
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ServiceController
import java.time.Duration.ofSeconds
import kotlin.time.Duration.Companion.seconds

/** The rest between two rounds of a loop. */
@RunWith(RobolectricTestRunner::class)
class TimerServiceRestTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private lateinit var controller: ServiceController<TimerForegroundService>
    private lateinit var service: TimerForegroundService

    private val round =
        TimerState(
            config =
                TimerConfig.DEFAULT.copy(
                    minSeconds = 100,
                    maxSeconds = 200,
                    alarmDuration = 2,
                    volume = 0f,
                    repeatEnabled = true,
                    repeatRounds = 2,
                    restSeconds = 60,
                ),
            targetDuration = 100.seconds,
            remainingDuration = 3.seconds,
            status = TimerStatus.RUNNING,
        )

    private val state get() = service.timerState.value!!

    @Before
    fun setUp() {
        controller = Robolectric.buildService(TimerForegroundService::class.java).create()
        service = controller.get()
    }

    @After
    fun tearDown() {
        controller.destroy()
    }

    @Test
    fun `the rest follows the alarm and the next round follows the rest`() {
        start(round)

        idleUntil { state.isResting }
        assertThat(state.status).isEqualTo(TimerStatus.RUNNING)
        assertThat(state.targetDuration).isEqualTo(60.seconds)
        assertThat(state.roundCount).isEqualTo(1)
        assertThat(notification().getString(Notification.EXTRA_TITLE)).isEqualTo("Rest")

        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(30))
        assertThat(state.isResting).isTrue()

        idleUntil { !state.isResting }
        assertThat(state.status).isEqualTo(TimerStatus.RUNNING)
        assertThat(state.roundCount).isEqualTo(2)
        assertThat(state.targetDuration).isAtLeast(100.seconds)
        assertThat(state.targetDuration).isAtMost(200.seconds)
        assertThat(notification().getString(Notification.EXTRA_TITLE)).isEqualTo("Timer Running")
    }

    @Test
    fun `there is no rest after the last round`() {
        start(round.copy(roundCount = 2))

        idleUntil { state.status == TimerStatus.COMPLETE }

        assertThat(state.isResting).isFalse()
        assertThat(state.roundCount).isEqualTo(2)
    }

    @Test
    fun `the reset action skips the rest`() {
        start(round.afterRound())
        assertThat(state.isResting).isTrue()

        service.onStartCommand(
            android.content.Intent(app, TimerForegroundService::class.java).setAction(TimerForegroundService.ACTION_RESET),
            0,
            2,
        )

        assertThat(state.isResting).isFalse()
        assertThat(state.roundCount).isEqualTo(2)
    }

    @Test
    fun `a paused rest waits to be resumed`() {
        start(round.afterRound().copy(status = TimerStatus.PAUSED))

        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(120))

        assertThat(state.isResting).isTrue()
        assertThat(state.remainingDuration).isEqualTo(60.seconds)
    }

    private fun start(timer: TimerState) {
        TimerServiceControllerImpl(app).restoreTimer(timer)
        service.onStartCommand(shadowOf(app).nextStartedService, 0, 1)
    }

    private fun idleUntil(condition: () -> Boolean) {
        repeat(90) {
            if (condition()) return
            shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(1))
        }
        assertThat(condition()).isTrue()
    }

    private fun notification() =
        shadowOf(app.getSystemService(NotificationManager::class.java))
            .getNotification(shadowOf(service).lastForegroundNotificationId)
            .extras
}
