package com.iganapolsky.randomtimer.billing

import android.content.Context
import com.iganapolsky.randomtimer.domain.model.EntitlementLevel

/**
 * Lightweight persisted Pro flag so background workers can gate monthly content alerts
 * without initializing BillingClient, and so a paying user keeps Pro until Google Play answers.
 */
object ProEntitlementSnapshot {
    private const val PREFS_NAME = "pro_prefs"
    private const val KEY_IS_PRO = "is_pro_entitled"
    private const val KEY_LEVEL = "entitlement_level"

    fun persistLevel(
        context: Context,
        level: EntitlementLevel,
    ) {
        context
            .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .edit()
            .putBoolean(KEY_IS_PRO, level.isPro)
            .putString(KEY_LEVEL, level.name)
            .apply()
    }

    /** Versions before 1.3.64 saved only the Pro flag, so those users start at BASE until Google Play answers. */
    fun readLevel(context: Context): EntitlementLevel {
        val saved =
            context
                .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
                .getString(KEY_LEVEL, null)
        return EntitlementLevel.entries.firstOrNull { it.name == saved }
            ?: if (readIsPro(context)) EntitlementLevel.BASE else EntitlementLevel.NONE
    }

    fun readIsPro(context: Context): Boolean =
        context
            .getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE)
            .getBoolean(KEY_IS_PRO, false)
}
