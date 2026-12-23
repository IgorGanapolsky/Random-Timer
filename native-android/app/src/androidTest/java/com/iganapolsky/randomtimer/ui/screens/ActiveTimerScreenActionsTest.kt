package com.iganapolsky.randomtimer.ui.screens

import androidx.activity.ComponentActivity
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.getUnclippedBoundsInRoot
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.TimerState
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import org.junit.Assert.assertEquals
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

    private fun showScreen() {
        composeRule.setContent {
            RandomTimerTheme {
                ActiveTimerScreen(
                    state = state,
                    isPro = false,
                    onStop = {},
                    onDismissAlarm = {},
                    onPause = {},
                    onResume = {},
                    onReset = {},
                    onLoopToggle = {},
                    onVoiceToggle = {},
                    onSilence = { silenceTaps += 1 },
                )
            }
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
}
