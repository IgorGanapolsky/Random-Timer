package com.iganapolsky.randomtimer.ui.screens

import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.requiredSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.DpSize
import androidx.compose.ui.unit.dp
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import kotlin.time.Duration.Companion.seconds

@RunWith(AndroidJUnit4::class)
class ActiveTimerScreenActionsTest {
    @get:Rule
    val composeRule = createAndroidComposeRule<ComponentActivity>()

    private var state by mutableStateOf(
        TimerState(
            config = TimerConfig.DEFAULT,
            targetDuration = 30.seconds,
            remainingDuration = 20.seconds,
            status = TimerStatus.RUNNING,
        ),
    )
    private var silenceTaps = 0
    private val loopChanges = mutableListOf<Boolean>()

    /** A 360 x 640 dp phone with large text, minus the system bars. */
    private fun showOnSmallPhone(size: DpSize = DpSize(360.dp, 568.dp)) {
        composeRule.setContent {
            val density = LocalDensity.current.density
            CompositionLocalProvider(LocalDensity provides Density(density, fontScale = 1.3f)) {
                Box(modifier = Modifier.requiredSize(size)) { Screen() }
            }
        }
    }

    private fun showScreen() {
        composeRule.setContent { Screen() }
    }

    @Composable
    private fun Screen() {
        RandomTimerTheme {
            ActiveTimerScreen(
                state = state,
                isPro = false,
                onStop = {},
                onDismissAlarm = {},
                onPause = {},
                onResume = {},
                onReset = {},
                onLoopToggle = { loopChanges += it },
                onVoiceToggle = {},
                onSilence = { silenceTaps += 1 },
            )
        }
    }

    @Test
    fun pauseIsLargeAndResetSitsBesideStop() {
        showScreen()

        composeRule.onNodeWithText("Pause").assertHeightIsAtLeast(72.dp)
        val reset = composeRule.onNodeWithText("Reset").getUnclippedBoundsInRoot()
        val stop = composeRule.onNodeWithText("Stop").getUnclippedBoundsInRoot()
        assertEquals(reset.top, stop.top)
        composeRule.onNodeWithText("Silence").assertDoesNotExist()
    }

    @Test
    fun silenceShowsUntilTheAlarmIsSilenced() {
        state = state.copy(status = TimerStatus.ALARM, alarmTimeRemaining = 10.seconds)
        showScreen()

        composeRule.onNodeWithText("Silence").assertIsDisplayed().performClick()
        composeRule.runOnIdle { assertEquals(1, silenceTaps) }

        state = state.copy(isAlarmSilenced = true)

        composeRule.onNodeWithText("Silence").assertDoesNotExist()
        composeRule.onNodeWithText("Stop").assertIsDisplayed()
        composeRule.onNodeWithText("Reset").assertIsDisplayed()
    }

    @Test
    fun buttonsKeepTheirSizeOnASmallPhoneWithLargeText() {
        showOnSmallPhone()

        listOf("Reset", "Stop").forEach { composeRule.onNodeWithText(it).assertHeightIsAtLeast(56.dp) }

        state = state.copy(status = TimerStatus.ALARM, alarmTimeRemaining = 10.seconds)

        listOf("Silence", "Stop", "Reset").forEach { composeRule.onNodeWithText(it).assertHeightIsAtLeast(56.dp) }
    }

    @Test
    fun alarmTextStaysClearOfTheButtonsOnASmallPhone() {
        state = state.copy(status = TimerStatus.ALARM, alarmTimeRemaining = 10.seconds)
        showOnSmallPhone()

        val badge = composeRule.onNodeWithText("Loop Off").getUnclippedBoundsInRoot()
        val silence = composeRule.onNodeWithText("Silence").getUnclippedBoundsInRoot()
        assertTrue("Loop badge ends at ${badge.bottom}, Silence starts at ${silence.top}", badge.bottom <= silence.top)
    }

    @Test
    fun alarmButtonsKeepTheirSizeInShortLandscape() {
        state = state.copy(status = TimerStatus.ALARM, alarmTimeRemaining = 10.seconds)
        showOnSmallPhone(DpSize(640.dp, 300.dp))

        listOf("Silence", "Stop", "Reset").forEach { composeRule.onNodeWithText(it).assertHeightIsAtLeast(56.dp) }
    }

    @Test
    fun loopBadgeSwitchesTheLoop() {
        showScreen()

        composeRule.onNodeWithText("Loop Off").performClick()

        composeRule.runOnIdle { assertEquals(listOf(true), loopChanges) }
        composeRule.onNodeWithText("Loop Off").assertDoesNotExist()
    }
}
