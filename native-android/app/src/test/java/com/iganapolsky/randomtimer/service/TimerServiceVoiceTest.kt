package com.iganapolsky.randomtimer.service

import android.app.Application
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import com.google.common.truth.Truth.assertThat
import com.iganapolsky.randomtimer.billing.ProManager
import com.iganapolsky.randomtimer.domain.model.EntitlementLevel
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.domain.model.VoiceGender
import io.mockk.every
import io.mockk.mockk
import kotlinx.coroutines.flow.MutableStateFlow
import org.junit.After
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ServiceController
import java.time.Duration.ofSeconds
import kotlin.time.Duration.Companion.minutes

/** The voice picked on the setup screen is the voice the running timer speaks with. */
@RunWith(RobolectricTestRunner::class)
class TimerServiceVoiceTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private val entitlement = MutableStateFlow(EntitlementLevel.ELITE)
    private lateinit var controller: ServiceController<TimerForegroundService>
    private lateinit var service: TimerForegroundService

    @Before
    fun setUp() {
        controller = Robolectric.buildService(TimerForegroundService::class.java).create()
        service = controller.get()
        service.proManager = mockk<ProManager> { every { entitlementLevel } returns entitlement }
    }

    @After
    fun tearDown() {
        controller.destroy()
    }

    @Test
    fun `a timer speaks with the male voice when that is picked`() {
        TimerServiceControllerImpl(app).startTimer(timer(VoiceGender.MALE))
        deliver()

        assertThat(service.voiceCalloutManager.currentGender).isEqualTo(VoiceGender.MALE)
    }

    @Test
    fun `a timer speaks with the female voice when that is picked`() {
        TimerServiceControllerImpl(app).startTimer(timer(VoiceGender.FEMALE))
        deliver()

        assertThat(service.voiceCalloutManager.currentGender).isEqualTo(VoiceGender.FEMALE)
    }

    @Test
    fun `callouts turned on during a timer use the picked voice`() {
        TimerServiceControllerImpl(app).startTimer(timer(VoiceGender.FEMALE, voiceEnabled = false))
        deliver()
        TimerServiceControllerImpl(app).updateVoiceEnabled(true)
        deliver()
        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(35))

        assertThat(service.timerState.value?.config?.voiceEnabled).isTrue()
        assertThat(service.voiceCalloutManager.currentGender).isEqualTo(VoiceGender.FEMALE)
    }

    @Test
    fun `a timer brought back after a restart keeps its voice when Pro loads late`() {
        entitlement.value = EntitlementLevel.NONE
        TimerServiceControllerImpl(app).restoreTimer(timer(VoiceGender.FEMALE))
        deliver()
        entitlement.value = EntitlementLevel.ELITE
        shadowOf(Looper.getMainLooper()).idleFor(ofSeconds(35))

        assertThat(service.voiceCalloutManager.currentGender).isEqualTo(VoiceGender.FEMALE)
    }

    private fun deliver() {
        service.onStartCommand(shadowOf(app).nextStartedService, 0, 1)
    }

    private fun timer(
        voice: VoiceGender,
        voiceEnabled: Boolean = true,
    ) = TimerState(
        config = TimerConfig.DEFAULT.copy(volume = 0f, voiceEnabled = voiceEnabled, voiceGender = voice),
        targetDuration = 5.minutes,
        remainingDuration = 5.minutes,
        status = TimerStatus.RUNNING,
    )
}
