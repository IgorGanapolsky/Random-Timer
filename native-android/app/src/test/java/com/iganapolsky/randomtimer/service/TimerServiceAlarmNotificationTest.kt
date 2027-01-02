package com.iganapolsky.randomtimer.service

import android.app.Application
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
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

/** What the alarm notification opens, by itself on a locked phone and when it is tapped. */
@RunWith(RobolectricTestRunner::class)
class TimerServiceAlarmNotificationTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private lateinit var controller: ServiceController<TimerForegroundService>
    private lateinit var service: TimerForegroundService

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
    fun `Android opening the alarm screen on a locked phone does not count as a tap`() {
        val notification = soundAlarm()

        // Android launches this one itself. Counted as a tap, it would silence the alarm at once.
        assertThat(silencesAlarm(notification.fullScreenIntent)).isFalse()
    }

    @Test
    fun `tapping the alarm notification silences the alarm`() {
        val notification = soundAlarm()

        assertThat(silencesAlarm(notification.contentIntent)).isTrue()
    }

    private fun soundAlarm(): Notification {
        TimerServiceControllerImpl(app).restoreTimer(
            TimerState(
                config = TimerConfig.DEFAULT.copy(volume = 0f),
                targetDuration = 5.minutes,
                remainingDuration = Duration.ZERO,
                status = TimerStatus.RUNNING,
            ),
        )
        val start: Intent = shadowOf(app).nextStartedService
        service.onStartCommand(start, 0, 1)
        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(2))
        assertThat(service.timerState.value?.status).isEqualTo(TimerStatus.ALARM)

        val manager = app.getSystemService(NotificationManager::class.java)
        return shadowOf(manager).allNotifications.single { it.fullScreenIntent != null }
    }

    private fun silencesAlarm(pendingIntent: PendingIntent): Boolean =
        shadowOf(pendingIntent)
            .savedIntent
            .getBooleanExtra(TimerForegroundService.EXTRA_FROM_ALARM_NOTIFICATION, false)
}
