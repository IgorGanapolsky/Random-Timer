package com.iganapolsky.randomtimer.ui.components

import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import com.iganapolsky.randomtimer.ui.theme.TimerColors

private val ButtonShape = RoundedCornerShape(16.dp)

/** Visible CTA copy: never return whitespace-only (Material labels can collapse visually). */
internal fun nonBlankButtonLabel(label: String): String = label.trim().ifBlank { "Continue" }

@Composable
fun PrimaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    backgroundColor: Color = TimerColors.AccentPrimary,
    contentColor: Color = TimerColors.TextPrimary,
    minHeight: Dp = 64.dp,
    textStyle: TextStyle = MaterialTheme.typography.titleMedium,
) {
    PressableButton(
        text = text,
        onClick = onClick,
        modifier = modifier,
        enabled = enabled,
        containerColor = backgroundColor,
        contentColor = contentColor,
        minHeight = minHeight,
        textStyle = textStyle.copy(fontWeight = FontWeight.Bold),
    )
}

@Composable
fun SecondaryButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    minHeight: Dp = 56.dp,
) {
    PressableButton(
        text = text,
        onClick = onClick,
        modifier = modifier,
        enabled = enabled,
        containerColor = TimerColors.GlassBackground,
        contentColor = TimerColors.TextPrimary,
        minHeight = minHeight,
        textStyle = MaterialTheme.typography.titleMedium.copy(fontWeight = FontWeight.SemiBold),
        border = BorderStroke(1.dp, TimerColors.GlassBorder),
    )
}

@Composable
fun DangerButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    minHeight: Dp = 56.dp,
) {
    PrimaryButton(
        text = text,
        onClick = onClick,
        modifier = modifier,
        enabled = enabled,
        backgroundColor = TimerColors.TimerDestructive,
        minHeight = minHeight,
    )
}

/** Heights are minimums, so large font settings grow the button instead of clipping its label. */
@Composable
private fun PressableButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier,
    enabled: Boolean,
    containerColor: Color,
    contentColor: Color,
    minHeight: Dp,
    textStyle: TextStyle,
    border: BorderStroke? = null,
) {
    val interactionSource = remember { MutableInteractionSource() }
    val isPressed by interactionSource.collectIsPressedAsState()
    val scale by animateFloatAsState(
        targetValue = if (isPressed) 0.97f else 1f,
        animationSpec = spring(stiffness = Spring.StiffnessMediumLow),
        label = "pressScale",
    )
    val alpha by animateFloatAsState(
        targetValue = if (isPressed) 0.85f else 1f,
        animationSpec = spring(stiffness = Spring.StiffnessMediumLow),
        label = "pressAlpha",
    )

    Button(
        onClick = onClick,
        modifier =
            modifier
                .fillMaxWidth()
                .heightIn(min = minHeight)
                .graphicsLayer {
                    scaleX = scale
                    scaleY = scale
                    this.alpha = alpha
                },
        enabled = enabled,
        interactionSource = interactionSource,
        shape = ButtonShape,
        colors =
            ButtonDefaults.buttonColors(
                containerColor = containerColor,
                contentColor = contentColor,
                disabledContainerColor = containerColor.copy(alpha = containerColor.alpha * 0.5f),
                disabledContentColor = contentColor.copy(alpha = 0.5f),
            ),
        border = border,
        contentPadding = PaddingValues(horizontal = 16.dp, vertical = 10.dp),
    ) {
        Text(
            text = nonBlankButtonLabel(text),
            style = textStyle,
            color = if (enabled) contentColor else contentColor.copy(alpha = 0.5f),
            textAlign = TextAlign.Center,
            maxLines = 3,
        )
    }
}

@Preview(showBackground = true, backgroundColor = 0xFF0F0A1A)
@Composable
private fun PrimaryButtonPreview() {
    RandomTimerTheme {
        PrimaryButton(
            text = "Start Timer",
            onClick = {},
        )
    }
}

@Preview(showBackground = true, backgroundColor = 0xFF0F0A1A)
@Composable
private fun SecondaryButtonPreview() {
    RandomTimerTheme {
        SecondaryButton(
            text = "Cancel",
            onClick = {},
        )
    }
}

@Preview(showBackground = true, backgroundColor = 0xFF0F0A1A)
@Composable
private fun DangerButtonPreview() {
    RandomTimerTheme {
        DangerButton(
            text = "Stop Alarm",
            onClick = {},
        )
    }
}
