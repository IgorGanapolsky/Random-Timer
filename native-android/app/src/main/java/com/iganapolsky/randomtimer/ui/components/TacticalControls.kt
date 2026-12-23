package com.iganapolsky.randomtimer.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.SwitchColors
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import com.iganapolsky.randomtimer.ui.theme.TimerColors

/** Thin red slider with a round white thumb, the same look as on iOS. */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun TacticalSlider(
    value: Float,
    onValueChange: (Float) -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    valueRange: ClosedFloatingPointRange<Float> = 0f..1f,
    onValueChangeFinished: (() -> Unit)? = null,
) {
    val colors =
        SliderDefaults.colors(
            thumbColor = TimerColors.SliderThumb,
            activeTrackColor = TimerColors.AccentPrimary,
            inactiveTrackColor = TimerColors.SliderTrack,
            disabledActiveTrackColor = TimerColors.TextMuted.copy(alpha = 0.5f),
            disabledInactiveTrackColor = TimerColors.SliderTrack,
        )
    Slider(
        value = value,
        onValueChange = onValueChange,
        modifier = modifier,
        enabled = enabled,
        valueRange = valueRange,
        onValueChangeFinished = onValueChangeFinished,
        colors = colors,
        thumb = {
            Box(
                modifier =
                    Modifier
                        .size(24.dp)
                        .background(
                            color = if (enabled) TimerColors.SliderThumb else TimerColors.TextMuted,
                            shape = CircleShape,
                        ),
            )
        },
        track = { sliderState ->
            SliderDefaults.Track(
                sliderState = sliderState,
                modifier = Modifier.height(4.dp),
                enabled = enabled,
                colors = colors,
                drawStopIndicator = null,
                thumbTrackGapSize = 0.dp,
            )
        },
    )
}

@Composable
fun tacticalSwitchColors(): SwitchColors =
    SwitchDefaults.colors(
        checkedThumbColor = Color.White,
        checkedTrackColor = TimerColors.AccentPrimary,
        uncheckedThumbColor = Color.White,
        uncheckedTrackColor = TimerColors.SliderTrack,
        uncheckedBorderColor = TimerColors.SliderTrack,
    )

/** Text with a one-color icon in front of it. */
@Composable
fun IconLabel(
    text: String,
    icon: ImageVector,
    style: TextStyle,
    modifier: Modifier = Modifier,
    color: Color = TimerColors.TextPrimary,
    fontWeight: FontWeight? = null,
    iconSize: Dp = 18.dp,
) {
    Row(modifier = modifier, verticalAlignment = Alignment.CenterVertically) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            tint = color,
            modifier = Modifier.size(iconSize),
        )
        Spacer(modifier = Modifier.width(8.dp))
        Text(text = text, style = style, fontWeight = fontWeight, color = color)
    }
}

/** Small "PRO" chip with a lock. Tapping it opens the upgrade screen. */
@Composable
fun ProLockChip(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        onClick = onClick,
        modifier = modifier,
        shape = RoundedCornerShape(4.dp),
        color = TimerColors.AccentPrimary.copy(alpha = 0.1f),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "PRO",
                style = MaterialTheme.typography.labelSmall,
                fontWeight = FontWeight.Bold,
                color = TimerColors.AccentText,
            )
            Spacer(modifier = Modifier.width(4.dp))
            Icon(
                imageVector = Icons.Filled.Lock,
                contentDescription = null,
                tint = TimerColors.AccentText,
                modifier = Modifier.size(12.dp),
            )
        }
    }
}
