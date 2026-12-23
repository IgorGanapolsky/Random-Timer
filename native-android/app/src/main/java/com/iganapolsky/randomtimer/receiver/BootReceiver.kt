package com.iganapolsky.randomtimer.receiver

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import com.iganapolsky.randomtimer.service.TimerRestorer
import dagger.hilt.android.AndroidEntryPoint
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch
import javax.inject.Inject

/**
 * Restores active timer after device reboot.
 */
@AndroidEntryPoint
class BootReceiver : BroadcastReceiver() {

    @Inject
    lateinit var timerRestorer: TimerRestorer

    private val scope = CoroutineScope(Dispatchers.IO + SupervisorJob())

    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return

        val pendingResult = goAsync()

        scope.launch {
            try {
                timerRestorer.restore()
            } finally {
                pendingResult.finish()
            }
        }
    }
}
