package com.iganapolsky.randomtimer.ui.components

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.unit.dp
import com.iganapolsky.randomtimer.ui.theme.TimerColors

internal const val PRIVACY_POLICY_URL = "https://igorganapolsky.github.io/Random-Timer/privacy-policy/"
internal const val TERMS_OF_USE_URL = "https://igorganapolsky.github.io/Random-Timer/eula/"

/** On the Pro screen and in Settings, because Pro owners never see the Pro screen. */
@Composable
fun LegalLinks(modifier: Modifier = Modifier) {
    val uriHandler = LocalUriHandler.current
    Row(
        horizontalArrangement = Arrangement.spacedBy(16.dp),
        modifier = modifier.fillMaxWidth(),
    ) {
        for ((label, url) in listOf("Privacy Policy" to PRIVACY_POLICY_URL, "Terms of Use" to TERMS_OF_USE_URL)) {
            Text(
                text = label,
                style = MaterialTheme.typography.labelSmall,
                color = TimerColors.TextSecondary,
                modifier = Modifier.clickable { uriHandler.openUri(url) },
            )
        }
    }
}
