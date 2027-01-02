package com.iganapolsky.randomtimer.service

import android.app.Application
import android.app.Notification
import android.content.Intent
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
import kotlin.time.Duration
import kotlin.time.Duration.Companion.minutes

/** The timer service being started by the phone restarting, with the app closed. */
@RunWith(RobolectricTestRunner::class)
class TimerServiceRestoreTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private lateinit var controller: ServiceController<TimerForegroundService>
    private lateinit var service: TimerForegroundService

    private val running =
        TimerState(
            config = TimerConfig.DEFAULT.copy(volume = 0f),
            targetDuration = 5.minutes,
            remainingDuration = 2.minutes,
            status = TimerStatus.RUNNING,
            roundCount = 3,
        )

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
    fun `a running timer keeps counting down behind a notification`() {
        restore(running)

        assertThat(service.timerState.value).isEqualTo(running.copy(startedAt = service.timerState.value!!.startedAt))
        assertThat(notificationTitle()).isEqualTo("Timer Running")

        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(10))
        assertThat(service.timerState.value?.remainingDuration).isLessThan(2.minutes)
    }

    @Test
    fun `a paused timer waits to be resumed`() {
        restore(running.copy(status = TimerStatus.PAUSED))

        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(10))
        assertThat(service.timerState.value?.status).isEqualTo(TimerStatus.PAUSED)
        assertThat(service.timerState.value?.remainingDuration).isEqualTo(2.minutes)
        assertThat(notificationTitle()).isEqualTo("Timer Paused")
    }

    @Test
    fun `an alarm missed while the phone was off goes off`() {
        restore(running.copy(remainingDuration = Duration.ZERO))

        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(2))
        assertThat(service.timerState.value?.status).isEqualTo(TimerStatus.ALARM)
    }

    @Test
    fun `a timer already started in the app is left alone`() {
        TimerServiceControllerImpl(app).startTimer(running.copy(targetDuration = 1.minutes, remainingDuration = 1.minutes))
        service.onStartCommand(shadowOf(app).nextStartedService, 0, 1)
        assertThat(shadowOf(service).isForegroundStopped).isFalse()

        restore(running)

        assertThat(service.timerState.value?.targetDuration).isEqualTo(1.minutes)
        // Android closes the app if a service started this way never shows a notification,
        // so it is shown and then hidden again because the app is open.
        assertThat(shadowOf(service).isForegroundStopped).isTrue()
    }

    @Test
    fun `swiping the app away while it is open leaves the timer behind a notification`() {
        TimerServiceControllerImpl(app).startTimer(running)
        service.onStartCommand(shadowOf(app).nextStartedService, 0, 1)
        assertThat(shadowOf(service).lastForegroundNotification).isNull()

        service.onTaskRemoved(null)

        assertThat(notificationTitle()).isEqualTo("Timer Running")
    }

    private fun restore(state: TimerState) {
        TimerServiceControllerImpl(app).restoreTimer(state)
        val intent: Intent = shadowOf(app).nextStartedService
        service.onStartCommand(intent, 0, 2)
    }

    private fun notificationTitle(): String? =
        shadowOf(service).lastForegroundNotification.extras.getString(Notification.EXTRA_TITLE)
}
