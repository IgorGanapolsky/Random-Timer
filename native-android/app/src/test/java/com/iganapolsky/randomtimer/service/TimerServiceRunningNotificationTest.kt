package com.iganapolsky.randomtimer.service

import android.app.Application
import android.app.Notification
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
import kotlin.time.Duration.Companion.minutes

/** The app says "You don't know when it will go off", so its notification must not tell. */
@RunWith(RobolectricTestRunner::class)
class TimerServiceRunningNotificationTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private lateinit var controller: ServiceController<TimerForegroundService>

    @Before
    fun setUp() {
        controller = Robolectric.buildService(TimerForegroundService::class.java).create()
    }

    @After
    fun tearDown() {
        controller.destroy()
    }

    @Test
    fun `the running notification shows the range but not when the alarm goes off`() {
        val notification = runningNotification()

        assertThat(notification.extras.getString(Notification.EXTRA_TITLE)).isEqualTo("Timer Running")
        assertThat(notification.extras.getString(Notification.EXTRA_TEXT)).isEqualTo("Goes off between 2m - 9m")
        assertThat(notification.extras.getBoolean(Notification.EXTRA_SHOW_CHRONOMETER)).isFalse()
        assertThat(notification.extras.getBoolean(Notification.EXTRA_SHOW_WHEN)).isFalse()
    }

    private fun runningNotification(): Notification {
        TimerServiceControllerImpl(app).restoreTimer(
            TimerState(
                config = TimerConfig.DEFAULT.copy(minSeconds = 120, maxSeconds = 540),
                targetDuration = 5.minutes,
                remainingDuration = 5.minutes,
                status = TimerStatus.RUNNING,
            ),
        )
        controller.get().onStartCommand(shadowOf(app).nextStartedService, 0, 1)
        return shadowOf(controller.get()).lastForegroundNotification
    }
}
