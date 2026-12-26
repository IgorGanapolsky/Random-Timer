package com.iganapolsky.randomtimer.ui

import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onAllNodesWithContentDescription
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.iganapolsky.randomtimer.MainActivity
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class TimerSetupSmokeTest {
    @get:Rule
    val composeRule = createAndroidComposeRule<MainActivity>()

    private var firstTest = true

    @Before
    fun prepareTest() {
        if (firstTest) {
            firstTest = false
        } else {
            DeviceTestSupport.prepareNextTest(composeRule)
        }
    }

    @Test
    fun homeShowsDrillsAndRangeAndSettings() {
        DeviceTestSupport.waitForSetupScreen(composeRule)

        composeRule.onNodeWithTag("start_timer", useUnmergedTree = true).assertExists()
        composeRule.onNodeWithTag("preset_reaction").assertExists()
        composeRule.onNodeWithTag("range_summary").assertExists()
        composeRule.onNodeWithTag("setup_home").performScrollToNode(hasTestTag("open_settings"))
        composeRule.onNodeWithTag("open_settings").assertExists()
    }

    @Test
    fun tappingADrillSetsTheRange() {
        DeviceTestSupport.waitForSetupScreen(composeRule)

        composeRule.onNodeWithTag("preset_boxing").performScrollTo().performClick()

        composeRule.waitUntil(timeoutMillis = DeviceTestSupport.SETUP_READY_TIMEOUT_MS) {
            composeRule
                .onAllNodesWithContentDescription("Random window from 2m 30s to 3m 30s")
                .fetchSemanticsNodes()
                .isNotEmpty()
        }
        composeRule.onNodeWithTag("preset_boxing").assertIsSelected()
        composeRule.onNodeWithTag("drill_summary").assertExists()
        composeRule.onNodeWithTag("preset_reaction").performScrollTo().performClick()
    }

    @Test
    fun customRangeHasBothSliders() {
        DeviceTestSupport.waitForSetupScreen(composeRule)
        DeviceTestSupport.scrollToTimeRangeSliders(composeRule)

        composeRule.onNodeWithContentDescription("Minimum time slider").assertExists()
        composeRule.onNodeWithContentDescription("Maximum time slider").assertExists()
    }

    @Test
    fun doneClosesTheSheet() {
        DeviceTestSupport.waitForSetupScreen(composeRule)
        DeviceTestSupport.scrollToTimeRangeSliders(composeRule)

        composeRule.onNodeWithTag("sheet_done").performClick()

        composeRule.waitUntil(timeoutMillis = DeviceTestSupport.SETUP_READY_TIMEOUT_MS) {
            composeRule
                .onAllNodesWithContentDescription("Minimum time slider")
                .fetchSemanticsNodes()
                .isEmpty()
        }
    }

    @Test
    fun soundArsenalLockVisibleForFreeUsers() {
        DeviceTestSupport.waitForSetupScreen(composeRule)
        DeviceTestSupport.openSheet(
            composeRule,
            openerTag = "open_settings",
            contentDescription = "Unlock Sound Arsenal",
        )

        composeRule
            .onNodeWithContentDescription("Unlock Sound Arsenal", useUnmergedTree = true)
            .assertExists()
    }
}
