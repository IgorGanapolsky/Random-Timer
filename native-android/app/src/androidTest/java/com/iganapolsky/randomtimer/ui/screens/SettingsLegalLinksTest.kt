package com.iganapolsky.randomtimer.ui.screens

import androidx.activity.ComponentActivity
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.UriHandler
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.hasTestTag
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.test.performScrollToNode
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.ui.components.LegalLinks
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class SettingsLegalLinksTest {
    @get:Rule
    val composeRule = createAndroidComposeRule<ComponentActivity>()

    @Test
    fun proOwnersSeeThePrivacyPolicyAndTermsInSettings() {
        composeRule.setContent {
            RandomTimerTheme {
                TimerSetupScreen(
                    config = TimerConfig.DEFAULT,
                    onConfigChange = {},
                    onStartTimer = {},
                    onSoundPreview = {},
                    onVolumePreview = {},
                    onCommandCuePreview = {},
                    isPro = true,
                    isElite = true,
                )
            }
        }
        composeRule.onNodeWithTag("setup_home").performScrollToNode(hasTestTag("open_settings"))
        composeRule.onNodeWithTag("open_settings").performClick()

        composeRule.onNodeWithText("Privacy Policy").performScrollTo().assertIsDisplayed()
        composeRule.onNodeWithText("Terms of Use").performScrollTo().assertIsDisplayed()
    }

    /** Tested outside the sheet: a sheet has its own link handler, which would open the real browser. */
    @Test
    fun eachLinkOpensItsOwnPage() {
        val opened = mutableListOf<String>()
        val recorder =
            object : UriHandler {
                override fun openUri(uri: String) {
                    opened += uri
                }
            }
        composeRule.setContent {
            CompositionLocalProvider(LocalUriHandler provides recorder) {
                RandomTimerTheme { LegalLinks() }
            }
        }

        composeRule.onNodeWithText("Privacy Policy").performClick()
        composeRule.onNodeWithText("Terms of Use").performClick()

        assertEquals(
            listOf(
                "https://igorganapolsky.github.io/Random-Timer/privacy-policy/",
                "https://igorganapolsky.github.io/Random-Timer/eula/",
            ),
            opened,
        )
    }
}
