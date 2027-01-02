package com.iganapolsky.randomtimer.receiver

import android.content.Context
import android.content.Intent
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The old alarm broadcast must reach nothing. Nothing in the app sends it, and its receiver could
 * only start the timer service from the background without a duration, which crashed the app.
 */
@RunWith(RobolectricTestRunner::class)
@Config(application = android.app.Application::class)
class AlarmTriggerReceiverTest {
    private fun receiversOf(action: String): List<String> {
        val context = ApplicationProvider.getApplicationContext<Context>()
        return context.packageManager
            .queryBroadcastReceivers(Intent(action).setPackage(context.packageName), 0)
            .map { it.activityInfo.name }
    }

    @Test
    fun `the old alarm broadcast has no receiver`() {
        assertEquals(emptyList<String>(), receiversOf("com.iganapolsky.randomtimer.ALARM_TRIGGER"))
    }

    @Test
    fun `restarting the phone still restores a timer`() {
        assertTrue(BootReceiver::class.java.name in receiversOf(Intent.ACTION_BOOT_COMPLETED))
    }
}
