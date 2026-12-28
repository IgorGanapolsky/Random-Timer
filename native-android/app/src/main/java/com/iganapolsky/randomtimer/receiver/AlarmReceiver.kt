package com.iganapolsky.randomtimer.receiver

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.core.content.ContextCompat
import com.iganapolsky.randomtimer.service.TimerForegroundService
import dagger.hilt.android.AndroidEntryPoint

/**
 * Receives exact alarm broadcasts and triggers the alarm notification/sound.
 * Used with AlarmManager for precise timing even in Doze mode.
 */
@AndroidEntryPoint
class AlarmReceiver : BroadcastReceiver() {

    internal var serviceStarter: (Context, Intent) -> Unit = { ctx, svc ->
        ContextCompat.startForegroundService(ctx, svc)
    }

    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            ACTION_ALARM_TRIGGER -> {
                // The foreground service handles the actual alarm.
                // On Android 8+/12+, startForegroundService must be used from background receivers,
                // and restricted background starts throw IllegalStateException (including
                // BackgroundServiceStartNotAllowedException / ForegroundServiceStartNotAllowedException).
                val serviceIntent = Intent(context, TimerForegroundService::class.java).apply {
                    action = TimerForegroundService.ACTION_START
                }
                try {
                    serviceStarter(context, serviceIntent)
                } catch (e: IllegalStateException) {
                    Log.w(TAG, "Unable to start TimerForegroundService from background receiver", e)
                }
            }
        }
    }

    companion object {
        private const val TAG = "AlarmReceiver"
        const val ACTION_ALARM_TRIGGER = "com.iganapolsky.randomtimer.ALARM_TRIGGER"
    }
}
