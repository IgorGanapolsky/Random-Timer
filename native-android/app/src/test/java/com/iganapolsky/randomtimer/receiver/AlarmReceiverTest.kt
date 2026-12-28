package com.iganapolsky.randomtimer.receiver

import android.content.Context
import android.content.Intent
import com.google.common.truth.Truth.assertThat
import io.mockk.every
import io.mockk.mockk
import org.junit.Test

class AlarmReceiverTest {

    @Test
    fun `ACTION_ALARM_TRIGGER invokes foreground service starter`() {
        var started = false
        val receiver = AlarmReceiver().apply {
            serviceStarter = { _, _ -> started = true }
        }
        val context = mockk<Context>(relaxed = true)
        val intent = mockk<Intent> {
            every { action } returns AlarmReceiver.ACTION_ALARM_TRIGGER
        }

        receiver.onReceive(context, intent)

        assertThat(started).isTrue()
    }

    @Test
    fun `IllegalStateException from background service restriction does not crash receiver`() {
        val receiver = AlarmReceiver().apply {
            serviceStarter = { _, _ ->
                throw IllegalStateException("Not allowed to start service: app is in background")
            }
        }
        val context = mockk<Context>(relaxed = true)
        val intent = mockk<Intent> {
            every { action } returns AlarmReceiver.ACTION_ALARM_TRIGGER
        }

        // Should catch cleanly instead of crashing the BroadcastReceiver process
        receiver.onReceive(context, intent)
    }

    @Test
    fun `unrelated action does not start service`() {
        var started = false
        val receiver = AlarmReceiver().apply {
            serviceStarter = { _, _ -> started = true }
        }
        val context = mockk<Context>(relaxed = true)
        val intent = mockk<Intent> {
            every { action } returns "com.iganapolsky.randomtimer.OTHER"
        }

        receiver.onReceive(context, intent)

        assertThat(started).isFalse()
    }
}
