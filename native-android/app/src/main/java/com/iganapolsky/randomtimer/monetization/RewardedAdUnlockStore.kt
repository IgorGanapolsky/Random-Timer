package com.iganapolsky.randomtimer.monetization

import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** Persists a single-session Pro sound trial unlocked via rewarded ad. */
class RewardedAdUnlockStore private constructor(
    private val prefs: SharedPreferences?,
    initialActive: Boolean,
) {
    constructor(context: Context) : this(
        prefs = context.applicationContext.getSharedPreferences(PREFS_NAME, Context.MODE_PRIVATE),
    )

    private constructor(prefs: SharedPreferences) : this(
        prefs = prefs,
        initialActive = prefs.getBoolean(KEY_ACTIVE, false),
    )

    internal constructor(initialActive: Boolean = false) : this(
        prefs = null,
        initialActive = initialActive,
    )

    private val _activeUnlock = MutableStateFlow(initialActive)
    val activeUnlock: StateFlow<Boolean> = _activeUnlock.asStateFlow()

    fun hasActiveUnlock(): Boolean = prefs?.getBoolean(KEY_ACTIVE, false) ?: _activeUnlock.value

    fun grantUnlock() {
        prefs?.edit()?.putBoolean(KEY_ACTIVE, true)?.apply()
        _activeUnlock.value = true
    }

    fun consumeUnlock() {
        prefs?.edit()?.putBoolean(KEY_ACTIVE, false)?.apply()
        _activeUnlock.value = false
    }

    companion object {
        private const val PREFS_NAME = "rewarded_ad_unlock"
        private const val KEY_ACTIVE = "pro_sound_trial_active"
    }
}
