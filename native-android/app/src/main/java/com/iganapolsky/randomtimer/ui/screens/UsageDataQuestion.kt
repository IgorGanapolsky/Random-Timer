package com.iganapolsky.randomtimer.ui.screens

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import com.iganapolsky.randomtimer.ui.components.GlassCard
import com.iganapolsky.randomtimer.ui.components.SecondaryButton
import com.iganapolsky.randomtimer.ui.components.tacticalSwitchColors
import com.iganapolsky.randomtimer.ui.theme.TimerColors

internal object UsageDataCopy {
    const val TITLE = "Share usage data?"
    const val MESSAGE =
        "It helps us fix crashes and improve the timer. If you agree, the app sends how you use it, purchase steps, " +
            "crash reports, your phone model and an approximate location based on your internet address."
    const val CHANGE_LATER = "The timer works the same either way. You can change this in Settings."
    const val ALLOW = "Share"
    const val DECLINE = "Don't Share"
    const val SETTING_TITLE = "Share usage data"
    const val SETTING_DETAIL = "Usage and crash reports that help us improve the timer."
    const val PRIVACY_POLICY = "https://igorganapolsky.github.io/Random-Timer/privacy-policy/"
}

@Composable
internal fun UsageDataQuestion(onAnswer: (Boolean) -> Unit) {
    // Back does nothing: the question needs one of the two answers.
    Dialog(
        onDismissRequest = {},
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(modifier = Modifier.fillMaxSize(), color = TimerColors.BackgroundDark) {
            Column(
                modifier = Modifier.safeDrawingPadding().verticalScroll(rememberScrollState()).padding(24.dp),
                verticalArrangement = Arrangement.spacedBy(20.dp),
            ) {
                Text(
                    text = UsageDataCopy.TITLE,
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.TextPrimary,
                    modifier = Modifier.semantics { heading() },
                )
                Text(text = UsageDataCopy.MESSAGE, color = TimerColors.TextPrimary)
                Text(text = UsageDataCopy.CHANGE_LATER, color = TimerColors.TextSecondary)
                PrivacyPolicyLink()
                SecondaryButton(
                    text = UsageDataCopy.ALLOW,
                    onClick = { onAnswer(true) },
                    modifier = Modifier.testTag("usage_data_allow"),
                )
                SecondaryButton(
                    text = UsageDataCopy.DECLINE,
                    onClick = { onAnswer(false) },
                    modifier = Modifier.testTag("usage_data_decline"),
                )
            }
        }
    }
}

@Composable
internal fun UsageDataSettingCard(
    allowed: Boolean,
    onAllowedChange: (Boolean) -> Unit,
) {
    GlassCard(modifier = Modifier.fillMaxWidth()) {
        Column {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    text = UsageDataCopy.SETTING_TITLE,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    color = TimerColors.TextPrimary,
                    modifier = Modifier.weight(1f),
                )
                Switch(
                    checked = allowed,
                    onCheckedChange = onAllowedChange,
                    colors = tacticalSwitchColors(),
                    modifier = Modifier.testTag("usage_data_toggle"),
                )
            }
            Text(
                text = UsageDataCopy.SETTING_DETAIL,
                style = MaterialTheme.typography.bodySmall,
                color = TimerColors.TextSecondary,
            )
            PrivacyPolicyLink()
        }
    }
}

@Composable
private fun PrivacyPolicyLink() {
    val uriHandler = LocalUriHandler.current
    TextButton(onClick = { uriHandler.openUri(UsageDataCopy.PRIVACY_POLICY) }) {
        Text("Privacy Policy")
    }
}
