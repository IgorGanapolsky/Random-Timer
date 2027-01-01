package com.iganapolsky.randomtimer.ui.viewmodel

import android.content.Context
import android.content.SharedPreferences
import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.PreferenceDataStoreFactory
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.stringPreferencesKey
import com.google.common.truth.Truth.assertThat
import com.iganapolsky.randomtimer.analytics.AnalyticsService
import com.iganapolsky.randomtimer.billing.ProManager
import com.iganapolsky.randomtimer.data.repository.TimerRepositoryImpl
import com.iganapolsky.randomtimer.domain.SoundPreviewManager
import com.iganapolsky.randomtimer.domain.model.EntitlementLevel
import com.iganapolsky.randomtimer.domain.model.SoundType
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.usecase.StartTimerUseCase
import com.iganapolsky.randomtimer.monetization.RewardedAdCoordinator
import com.iganapolsky.randomtimer.monetization.RewardedAdPort
import com.iganapolsky.randomtimer.monetization.RewardedAdUnlockStore
import com.iganapolsky.randomtimer.review.StoreReviewManager
import com.iganapolsky.randomtimer.service.TimerServiceController
import com.iganapolsky.randomtimer.stats.TrainingStatsService
import io.mockk.every
import io.mockk.just
import io.mockk.mockk
import io.mockk.runs
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.TestScope
import kotlinx.coroutines.test.UnconfinedTestDispatcher
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Before
import org.junit.Test
import java.nio.file.Files

@OptIn(ExperimentalCoroutinesApi::class)
class TimerViewModelRewardedSoundTest {
    private val testDispatcher = StandardTestDispatcher()

    @Before
    fun setup() {
        Dispatchers.setMain(testDispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun `free user with rewarded ad unlock keeps KLAXON through config load and startTimer`() =
        runTest(testDispatcher) {
            val harness = createHarness(this)
            backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) {
                harness.viewModel.config.collect()
            }
            advanceUntilIdle()

            harness.viewModel.requestRewardedProSoundUnlock()
            assertThat(harness.viewModel.proSoundTrialActive.value).isTrue()

            harness.viewModel.updateConfig(harness.viewModel.config.value.copy(soundType = SoundType.KLAXON))
            harness.dataStore.data.first { it[stringPreferencesKey("sound_type")] == SoundType.KLAXON.name }
            advanceUntilIdle()

            assertThat(harness.viewModel.config.value.soundType).isEqualTo(SoundType.KLAXON)

            harness.viewModel.startTimer()
            val firstStart = harness.startedStates.first { it.size == 1 }.single()
            advanceUntilIdle()
            assertThat(firstStart.config.soundType).isEqualTo(SoundType.KLAXON)

            // Unlock is consumed once the drill starts so the next drill clamps back to INTENSE.
            assertThat(harness.unlockStore.hasActiveUnlock()).isFalse()
            assertThat(harness.viewModel.proSoundTrialActive.value).isFalse()
            assertThat(harness.viewModel.config.value.soundType).isEqualTo(SoundType.INTENSE)

            // A second drill uses the clamped free sound rather than the expired trial sound.
            harness.viewModel.startTimer()
            val secondStart = harness.startedStates.first { it.size == 2 }[1]
            advanceUntilIdle()
            assertThat(secondStart.config.soundType).isEqualTo(SoundType.INTENSE)
        }

    @Test
    fun `starting a drill with a free sound preserves unused rewarded ad unlock`() =
        runTest(testDispatcher) {
            val harness = createHarness(this)
            backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) {
                harness.viewModel.config.collect()
            }
            advanceUntilIdle()

            harness.viewModel.requestRewardedProSoundUnlock()
            harness.viewModel.updateConfig(harness.viewModel.config.value.copy(soundType = SoundType.GENTLE))
            harness.dataStore.data.first { it[stringPreferencesKey("sound_type")] == SoundType.GENTLE.name }
            advanceUntilIdle()

            harness.viewModel.startTimer()
            harness.startedStates.first { it.size == 1 }
            advanceUntilIdle()

            assertThat(harness.unlockStore.hasActiveUnlock()).isTrue()
            assertThat(harness.viewModel.proSoundTrialActive.value).isTrue()
        }

    @Test
    fun `free user without rewarded ad unlock still clamps saved KLAXON to INTENSE`() =
        runTest(testDispatcher) {
            val harness = createHarness(this)
            backgroundScope.launch(UnconfinedTestDispatcher(testScheduler)) {
                harness.viewModel.config.collect()
            }
            advanceUntilIdle()

            harness.repository.saveTimerConfig(TimerConfig.DEFAULT.copy(soundType = SoundType.KLAXON))
            advanceUntilIdle()

            assertThat(harness.viewModel.config.value.soundType).isEqualTo(SoundType.INTENSE)
        }

    private fun createHarness(testScope: TestScope): Harness {
        val dataStore =
            PreferenceDataStoreFactory.create(
                scope = testScope.backgroundScope,
                produceFile = {
                    Files.createTempFile("vm-rewarded-sound-test", ".preferences_pb").toFile()
                },
            )
        val proManager = mockk<ProManager>(relaxed = true)
        val entitlementLevel = MutableStateFlow(EntitlementLevel.NONE)
        val isPro = MutableStateFlow(false)
        every { proManager.entitlementLevel } returns entitlementLevel.asStateFlow()
        every { proManager.isPro } returns isPro.asStateFlow()
        every { proManager.availableSounds(any()) } answers {
            val level = firstArg<EntitlementLevel>()
            if (level.isPro) SoundType.entries.toList() else SoundType.FREE
        }

        val unlockStore = RewardedAdUnlockStore(createFakeContext())
        val repository = TimerRepositoryImpl(dataStore, proManager, unlockStore)
        val startTimerUseCase = StartTimerUseCase(repository)
        val soundPreviewManager = mockk<SoundPreviewManager>(relaxed = true)
        val startedStates = MutableStateFlow<List<TimerState>>(emptyList())
        val serviceController = mockk<TimerServiceController>(relaxed = true)
        every { serviceController.bindService(any()) } just runs
        every { serviceController.unbindService(any()) } just runs
        every { serviceController.startTimer(any()) } answers {
            startedStates.value = startedStates.value + firstArg<TimerState>()
        }
        val analyticsService = mockk<AnalyticsService>(relaxed = true)
        every { analyticsService.rewardedAdsEnabled() } returns true
        val rewardedAdCoordinator =
            RewardedAdCoordinator(
                analyticsService = analyticsService,
                unlockStore = unlockStore,
                port = RewardedAdPort { _, onFinished -> onFinished(true) },
            )
        val viewModel =
            TimerViewModel(
                repository = repository,
                startTimerUseCase = startTimerUseCase,
                soundPreviewManager = soundPreviewManager,
                serviceController = serviceController,
                analyticsService = analyticsService,
                storeReviewManager = mockk<StoreReviewManager>(relaxed = true),
                trainingStatsService = mockk<TrainingStatsService>(relaxed = true),
                proManager = proManager,
                rewardedAdCoordinator = rewardedAdCoordinator,
                rewardedAdUnlockStore = unlockStore,
            )

        return Harness(
            dataStore = dataStore,
            viewModel = viewModel,
            repository = repository,
            unlockStore = unlockStore,
            startedStates = startedStates,
        )
    }

    private data class Harness(
        val dataStore: DataStore<Preferences>,
        val viewModel: TimerViewModel,
        val repository: TimerRepositoryImpl,
        val unlockStore: RewardedAdUnlockStore,
        val startedStates: MutableStateFlow<List<TimerState>>,
    )

    private fun createFakeContext(): Context {
        val prefs = InMemorySharedPreferences()
        val context = mockk<Context>()
        every { context.applicationContext } returns context
        every { context.getSharedPreferences(any(), any()) } returns prefs
        return context
    }

    private class InMemorySharedPreferences : SharedPreferences {
        private val values = mutableMapOf<String, Any?>()

        override fun getAll(): MutableMap<String, *> = values.toMutableMap()

        override fun getString(key: String?, defValue: String?): String? = values[key] as? String ?: defValue

        override fun getStringSet(key: String?, defValues: MutableSet<String>?): MutableSet<String>? = defValues

        override fun getInt(key: String?, defValue: Int): Int = values[key] as? Int ?: defValue

        override fun getLong(key: String?, defValue: Long): Long = values[key] as? Long ?: defValue

        override fun getFloat(key: String?, defValue: Float): Float = values[key] as? Float ?: defValue

        override fun getBoolean(key: String?, defValue: Boolean): Boolean = values[key] as? Boolean ?: defValue

        override fun contains(key: String?): Boolean = values.containsKey(key)

        override fun edit(): SharedPreferences.Editor =
            object : SharedPreferences.Editor {
                private val pending = mutableMapOf<String, Any?>()
                private var cleared = false

                override fun putString(key: String?, value: String?) = apply { if (key != null) pending[key] = value }

                override fun putStringSet(key: String?, values: MutableSet<String>?) = this

                override fun putInt(key: String?, value: Int) = apply { if (key != null) pending[key] = value }

                override fun putLong(key: String?, value: Long) = apply { if (key != null) pending[key] = value }

                override fun putFloat(key: String?, value: Float) = apply { if (key != null) pending[key] = value }

                override fun putBoolean(key: String?, value: Boolean) = apply { if (key != null) pending[key] = value }

                override fun remove(key: String?) = apply { if (key != null) pending[key] = null }

                override fun clear() = apply { cleared = true }

                override fun commit(): Boolean {
                    apply()
                    return true
                }

                override fun apply() {
                    if (cleared) values.clear()
                    for ((k, v) in pending) {
                        if (v == null) values.remove(k) else values[k] = v
                    }
                }
            }

        override fun registerOnSharedPreferenceChangeListener(
            listener: SharedPreferences.OnSharedPreferenceChangeListener?,
        ) = Unit

        override fun unregisterOnSharedPreferenceChangeListener(
            listener: SharedPreferences.OnSharedPreferenceChangeListener?,
        ) = Unit
    }
}
