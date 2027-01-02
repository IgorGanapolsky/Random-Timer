package com.iganapolsky.randomtimer.data.repository

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.floatPreferencesKey
import androidx.datastore.preferences.core.intPreferencesKey
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import com.iganapolsky.randomtimer.billing.ProManager
import com.iganapolsky.randomtimer.domain.model.EntitlementLevel
import com.iganapolsky.randomtimer.domain.model.SavedTimer
import com.iganapolsky.randomtimer.domain.model.SoundType
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.domain.model.VoiceGender
import com.iganapolsky.randomtimer.domain.model.sanitizedStoredRange
import com.iganapolsky.randomtimer.domain.repository.TimerRepository
import com.iganapolsky.randomtimer.monetization.RewardedAdUnlockStore
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.map
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.time.Duration.Companion.milliseconds

@Singleton
class TimerRepositoryImpl
    @Inject
    constructor(
        private val dataStore: DataStore<Preferences>,
        private val proManager: ProManager,
        private val rewardedAdUnlockStore: RewardedAdUnlockStore,
    ) : TimerRepository {
        internal constructor(
            dataStore: DataStore<Preferences>,
            proManager: ProManager,
        ) : this(dataStore, proManager, RewardedAdUnlockStore(initialActive = false))

        /**
         * Clamps a deserialized config to the current Pro entitlement.
         * Applied on load only — save paths are unchanged so the original values remain persisted
         * and can be restored if the user re-subscribes.
         */
        private fun TimerConfig.clampedForPro(
            level: EntitlementLevel,
            hasRewardedSoundUnlock: Boolean = false,
        ): TimerConfig {
            val isPro = level.isPro
            val maxAllowed =
                if (isPro && useExtendedRange) {
                    TimerConfig.MAX_SECONDS_PRO
                } else {
                    TimerConfig.MAX_SECONDS_FREE
                }
            val allowedSounds =
                if (hasRewardedSoundUnlock) {
                    SoundType.entries
                } else {
                    proManager.availableSounds(level)
                }
            val clampedMax = maxSeconds.coerceAtMost(maxAllowed)
            val sanitizedRange =
                sanitizedStoredRange(
                    minSeconds = minSeconds,
                    maxSeconds = clampedMax,
                    maxSecondsLimit = maxAllowed,
                )
            val clampedSound = if (soundType in allowedSounds) soundType else SoundType.INTENSE
            return copy(
                minSeconds = sanitizedRange.first,
                maxSeconds = sanitizedRange.second,
                soundType = clampedSound,
                useExtendedRange = if (isPro) useExtendedRange else false,
                repeatRounds = if (isPro) repeatRounds else 0,
            )
        }

        private fun Preferences.toStoredConfig(): TimerConfig {
            val maxSeconds = this[KEY_MAX_SECONDS] ?: 30
            val clampedRawMax = maxSeconds.coerceIn(0, TimerConfig.MAX_SECONDS_PRO)
            // Legacy versions saved ranges up to 3600s without persisting use_extended_range.
            val useExtendedRange =
                this[KEY_USE_EXTENDED_RANGE] ?: (clampedRawMax > TimerConfig.MAX_SECONDS_FREE)
            val maxAllowed =
                if (useExtendedRange) {
                    TimerConfig.MAX_SECONDS_PRO
                } else {
                    TimerConfig.MAX_SECONDS_FREE
                }
            val safeMaxSeconds = clampedRawMax.coerceAtMost(maxAllowed)
            val safeMinSeconds = (this[KEY_MIN_SECONDS] ?: TimerConfig.DEFAULT.minSeconds).coerceIn(0, safeMaxSeconds)
            return TimerConfig(
                minSeconds = safeMinSeconds,
                maxSeconds = safeMaxSeconds,
                alarmDuration = (this[KEY_ALARM_DURATION] ?: 10).coerceAtLeast(1),
                hiddenMode = this[KEY_HIDDEN_MODE] ?: false,
                repeatEnabled = this[KEY_REPEAT_ENABLED] ?: false,
                soundType =
                    this[KEY_SOUND_TYPE]?.let {
                        try {
                            SoundType.valueOf(it)
                        } catch (_: Exception) {
                            SoundType.INTENSE
                        }
                    } ?: SoundType.INTENSE,
                volume = (this[KEY_VOLUME] ?: 0.5f).coerceIn(0f, 1f),
                vibrationEnabled = this[KEY_VIBRATION_ENABLED] ?: false,
                useExtendedRange = useExtendedRange,
                voiceEnabled = this[KEY_VOICE_ENABLED] ?: false,
                voiceGender =
                    this[KEY_VOICE_GENDER]?.let {
                        try {
                            VoiceGender.valueOf(it)
                        } catch (_: Exception) {
                            VoiceGender.MALE
                        }
                    } ?: VoiceGender.MALE,
                repeatRounds = (this[KEY_REPEAT_ROUNDS] ?: 0).coerceAtLeast(0),
                restSeconds = (this[KEY_REST_SECONDS] ?: 0).coerceAtLeast(0),
            )
        }

        override fun getTimerConfig(): Flow<TimerConfig> =
            combine(
                dataStore.data,
                proManager.entitlementLevel,
                rewardedAdUnlockStore.activeUnlock,
            ) { preferences, level, hasRewardedSoundUnlock ->
                preferences.toStoredConfig().clampedForPro(
                    level = level,
                    hasRewardedSoundUnlock = hasRewardedSoundUnlock,
                )
            }

        override suspend fun saveTimerConfig(config: TimerConfig) {
            dataStore.edit { preferences ->
                preferences[KEY_MIN_SECONDS] = config.minSeconds
                preferences[KEY_MAX_SECONDS] = config.maxSeconds
                preferences[KEY_ALARM_DURATION] = config.alarmDuration
                preferences[KEY_HIDDEN_MODE] = config.hiddenMode
                preferences[KEY_REPEAT_ENABLED] = config.repeatEnabled
                preferences[KEY_SOUND_TYPE] = config.soundType.name
                preferences[KEY_VOLUME] = config.volume
                preferences[KEY_VIBRATION_ENABLED] = config.vibrationEnabled
                preferences[KEY_USE_EXTENDED_RANGE] = config.useExtendedRange
                preferences[KEY_VOICE_ENABLED] = config.voiceEnabled
                preferences[KEY_VOICE_GENDER] = config.voiceGender.name
                preferences[KEY_REPEAT_ROUNDS] = config.repeatRounds
                preferences[KEY_REST_SECONDS] = config.restSeconds
            }
        }

        override fun getActiveTimer(): Flow<SavedTimer?> {
            return dataStore.data.map { preferences ->
                val targetMs = preferences[KEY_ACTIVE_TARGET] ?: return@map null
                val remainingMs = preferences[KEY_ACTIVE_REMAINING] ?: return@map null
                val statusStr = preferences[KEY_ACTIVE_STATUS] ?: return@map null
                val startedAt = preferences[KEY_ACTIVE_STARTED_AT] ?: return@map null
                val roundCount = preferences[KEY_ACTIVE_ROUND_COUNT] ?: 1
                // Missing in timers saved by older versions, which never removed finished ones.
                val savedAt = preferences[KEY_ACTIVE_SAVED_AT] ?: return@map null

                SavedTimer(
                    state =
                        TimerState(
                            // Not clamped: Pro status isn't known yet right after a restart, and
                            // this timer was already allowed when it started.
                            config = preferences.toStoredConfig(),
                            targetDuration = targetMs.milliseconds,
                            remainingDuration = remainingMs.milliseconds,
                            status = TimerStatus.valueOf(statusStr),
                            startedAt = startedAt,
                            roundCount = roundCount,
                            isResting = preferences[KEY_ACTIVE_RESTING] ?: false,
                        ),
                    savedAtMillis = savedAt,
                )
            }
        }

        override suspend fun saveActiveTimer(state: TimerState) {
            dataStore.edit { preferences ->
                preferences[KEY_ACTIVE_TARGET] = state.targetDuration.inWholeMilliseconds
                preferences[KEY_ACTIVE_REMAINING] = state.remainingDuration.inWholeMilliseconds
                preferences[KEY_ACTIVE_STATUS] = state.status.name
                preferences[KEY_ACTIVE_STARTED_AT] = state.startedAt
                preferences[KEY_ACTIVE_ROUND_COUNT] = state.roundCount
                preferences[KEY_ACTIVE_RESTING] = state.isResting
                preferences[KEY_ACTIVE_SAVED_AT] = System.currentTimeMillis()
            }
        }

        override suspend fun clearActiveTimer() {
            dataStore.edit { preferences ->
                preferences.remove(KEY_ACTIVE_TARGET)
                preferences.remove(KEY_ACTIVE_REMAINING)
                preferences.remove(KEY_ACTIVE_STATUS)
                preferences.remove(KEY_ACTIVE_STARTED_AT)
                preferences.remove(KEY_ACTIVE_ROUND_COUNT)
                preferences.remove(KEY_ACTIVE_RESTING)
                preferences.remove(KEY_ACTIVE_SAVED_AT)
            }
        }

        companion object {
            // Config keys
            private val KEY_MIN_SECONDS = intPreferencesKey("min_seconds")
            private val KEY_MAX_SECONDS = intPreferencesKey("max_seconds")
            private val KEY_ALARM_DURATION = intPreferencesKey("alarm_duration")
            private val KEY_HIDDEN_MODE = booleanPreferencesKey("hidden_mode")
            private val KEY_REPEAT_ENABLED = booleanPreferencesKey("repeat_enabled")
            private val KEY_SOUND_TYPE = stringPreferencesKey("sound_type")
            private val KEY_VOLUME = floatPreferencesKey("volume")
            private val KEY_VIBRATION_ENABLED = booleanPreferencesKey("vibration_enabled")
            private val KEY_USE_EXTENDED_RANGE = booleanPreferencesKey("use_extended_range")
            private val KEY_VOICE_ENABLED = booleanPreferencesKey("voice_enabled")
            private val KEY_VOICE_GENDER = stringPreferencesKey("voice_gender")
            private val KEY_REPEAT_ROUNDS = intPreferencesKey("repeat_rounds")
            private val KEY_REST_SECONDS = intPreferencesKey("rest_seconds")

            // Active timer keys
            private val KEY_ACTIVE_TARGET = longPreferencesKey("active_target_ms")
            private val KEY_ACTIVE_REMAINING = longPreferencesKey("active_remaining_ms")
            private val KEY_ACTIVE_STATUS = stringPreferencesKey("active_status")
            private val KEY_ACTIVE_STARTED_AT = longPreferencesKey("active_started_at")
            private val KEY_ACTIVE_ROUND_COUNT = intPreferencesKey("active_round_count")
            private val KEY_ACTIVE_RESTING = booleanPreferencesKey("active_resting")
            private val KEY_ACTIVE_SAVED_AT = longPreferencesKey("active_saved_at")
        }
    }
