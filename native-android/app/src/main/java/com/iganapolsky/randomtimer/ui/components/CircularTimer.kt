package com.iganapolsky.randomtimer.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.text.TextAutoSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.iganapolsky.randomtimer.domain.model.TimerStatus
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import com.iganapolsky.randomtimer.ui.theme.TimerColors
import kotlin.time.Duration

/**
 * Animation timing constants — must match iOS CircularTimerView exactly.
 * iOS uses SwiftUI withAnimation with these same durations.
 */
object CircularTimerAnimationConfig {
    /** Ball orbit: one full 360° rotation in milliseconds (LinearEasing, Restart) */
    const val SHIMMER_ORBIT_MS = 3000

    /** Circle pulse: one-way duration in ms (default easing, Reverse). Full cycle = 2x */
    const val CIRCLE_PULSE_ONE_WAY_MS = 1500

    /** Circle pulse full cycle = CIRCLE_PULSE_ONE_WAY_MS * 2 */
    const val CIRCLE_PULSE_FULL_CYCLE_MS = CIRCLE_PULSE_ONE_WAY_MS * 2

    /** Circle pulse alpha range */
    const val CIRCLE_PULSE_ALPHA_MIN = 0.3f
    const val CIRCLE_PULSE_ALPHA_MAX = 0.7f

    /** Text breathing: one-way duration in ms (default easing, Reverse). Full cycle = 2x */
    const val TEXT_BREATHING_ONE_WAY_MS = 2000

    /** Text breathing full cycle = TEXT_BREATHING_ONE_WAY_MS * 2 */
    const val TEXT_BREATHING_FULL_CYCLE_MS = TEXT_BREATHING_ONE_WAY_MS * 2

    /** Text breathing opacity range */
    const val TEXT_BREATHING_OPACITY_MAX = 1.0f
    const val TEXT_BREATHING_OPACITY_MIN = 0.85f
}

internal fun shouldBreatheText(status: TimerStatus): Boolean =
    status == TimerStatus.RUNNING || status == TimerStatus.WARNING || status == TimerStatus.DANGER

internal fun effectiveTrackAlpha(
    status: TimerStatus,
    pulseAlpha: Float,
): Float = if (status == TimerStatus.PAUSED) 0.45f else pulseAlpha

/**
 * The ring says which phase you are in: round, rest, paused or alarm.
 * WARNING and DANGER look exactly like RUNNING, so the color never says that the alarm is close.
 */
internal fun ringColor(
    status: TimerStatus,
    isResting: Boolean,
): Color =
    when (status) {
        TimerStatus.RUNNING, TimerStatus.WARNING, TimerStatus.DANGER ->
            if (isResting) TimerColors.TimerWarning else TimerColors.TimerActive
        TimerStatus.COMPLETE, TimerStatus.ALARM -> TimerColors.TimerComplete
        else -> TimerColors.TextSecondary
    }

/** A colored ring needs more light than a white one to be read from across a gym. */
internal fun ringAlpha(
    status: TimerStatus,
    pulseAlpha: Float,
): Float =
    when (status) {
        TimerStatus.COMPLETE, TimerStatus.ALARM -> 1f
        else -> (effectiveTrackAlpha(status, pulseAlpha) + 0.3f).coerceAtMost(1f)
    }

/** The part of the ring that is lit. It empties during a rest only: a round must not reveal its time. */
internal fun ringSweep(
    progress: Float,
    isResting: Boolean,
): Float = if (isResting) (1f - progress).coerceIn(0f, 1f) else 1f

@Composable
fun CircularTimer(
    progress: Float,
    status: TimerStatus,
    modifier: Modifier = Modifier,
    strokeWidth: Dp = 12.dp,
    @Suppress("UNUSED_PARAMETER") isHiddenMode: Boolean = false,
    rangeText: String = "", // e.g., "30s - 2m"
    restText: String? = null, // Time left in a rest, e.g. "00:45". Shown instead of the range.
) {
    // Random timer contract: a round never reveals elapsed or remaining time.
    // It has no progress arc, only a pulsing ring and an orbiting shimmer. A rest is no surprise.
    val isResting = restText != null
    val ringColor = ringColor(status, isResting)
    val sweep = ringSweep(progress, isResting)

    // Whether animations should be running (not paused, not complete)
    val isActivelyRunning = shouldBreatheText(status)

    // Subtle breathing animation for timer display (adds suspense)
    val pulseAlphaAnim = remember { Animatable(CircularTimerAnimationConfig.TEXT_BREATHING_OPACITY_MAX) }
    LaunchedEffect(isActivelyRunning) {
        if (isActivelyRunning) {
            pulseAlphaAnim.animateTo(
                targetValue = CircularTimerAnimationConfig.TEXT_BREATHING_OPACITY_MIN,
                animationSpec =
                    infiniteRepeatable(
                        animation = tween(durationMillis = CircularTimerAnimationConfig.TEXT_BREATHING_ONE_WAY_MS),
                        repeatMode = RepeatMode.Reverse,
                    ),
            )
        } else {
            pulseAlphaAnim.snapTo(CircularTimerAnimationConfig.TEXT_BREATHING_OPACITY_MAX)
        }
    }
    val pulseAlpha = pulseAlphaAnim.value

    // Circle pulse animation to show timer is active
    val circlePulseAlphaAnim = remember { Animatable(CircularTimerAnimationConfig.CIRCLE_PULSE_ALPHA_MIN) }
    LaunchedEffect(isActivelyRunning) {
        if (isActivelyRunning) {
            circlePulseAlphaAnim.animateTo(
                targetValue = CircularTimerAnimationConfig.CIRCLE_PULSE_ALPHA_MAX,
                animationSpec =
                    infiniteRepeatable(
                        animation = tween(durationMillis = CircularTimerAnimationConfig.CIRCLE_PULSE_ONE_WAY_MS),
                        repeatMode = RepeatMode.Reverse,
                    ),
            )
        } else {
            circlePulseAlphaAnim.snapTo(CircularTimerAnimationConfig.CIRCLE_PULSE_ALPHA_MIN)
        }
    }
    val circlePulseAlpha = circlePulseAlphaAnim.value

    // Orbiting shimmer dot
    val shimmerAngleAnim = remember { Animatable(0f) }
    LaunchedEffect(isActivelyRunning) {
        if (isActivelyRunning) {
            shimmerAngleAnim.animateTo(
                targetValue = shimmerAngleAnim.value + 360f,
                animationSpec =
                    infiniteRepeatable(
                        animation = tween(durationMillis = CircularTimerAnimationConfig.SHIMMER_ORBIT_MS, easing = LinearEasing),
                        repeatMode = RepeatMode.Restart,
                    ),
            )
        }
    }
    val shimmerAngle = shimmerAngleAnim.value

    // Accessibility: only expose status and range, never timing data
    val accessibilityText =
        when (status) {
            TimerStatus.COMPLETE, TimerStatus.ALARM -> "Timer complete"
            TimerStatus.PAUSED -> if (restText == null) "Timer paused, range $rangeText" else "Rest paused, next round in $restText"
            else -> if (restText == null) "Timer running, range $rangeText" else "Rest, next round in $restText"
        }

    Box(
        modifier =
            modifier
                .aspectRatio(1f)
                .padding(12.dp)
                .clearAndSetSemantics { contentDescription = accessibilityText },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(modifier = Modifier.fillMaxSize()) {
            val diameter = size.minDimension
            val radius = diameter / 2
            val strokePx = strokeWidth.toPx()

            val litColor = ringColor.copy(alpha = ringAlpha(status, circlePulseAlpha))
            val stroke = Stroke(width = strokePx, cap = StrokeCap.Round)
            if (isResting) {
                drawCircle(
                    color = ringColor.copy(alpha = 0.22f),
                    radius = radius - strokePx / 2,
                    style = stroke,
                )
                drawArc(
                    color = litColor,
                    startAngle = -90f,
                    sweepAngle = 360f * sweep,
                    useCenter = false,
                    topLeft = Offset(center.x - radius + strokePx / 2, center.y - radius + strokePx / 2),
                    size = Size(diameter - strokePx, diameter - strokePx),
                    style = stroke,
                )
            } else {
                drawCircle(
                    color = litColor,
                    radius = radius - strokePx / 2,
                    style = stroke,
                )
            }

            // One orbiting shimmer dot only. Extra glow rings look like additional
            // progress indicators and undermine random-timer uncertainty.
            // Not during a rest, where it would be mistaken for the end of the arc.
            if (isActivelyRunning && !isResting) {
                val shimmerAngleRad = Math.toRadians((shimmerAngle - 90).toDouble())
                val arcRadius = radius - strokePx / 2
                val shimmerX = (radius + arcRadius * kotlin.math.cos(shimmerAngleRad)).toFloat()
                val shimmerY = (radius + arcRadius * kotlin.math.sin(shimmerAngleRad)).toFloat()

                drawCircle(
                    color = Color.White.copy(alpha = 0.5f),
                    radius = strokePx,
                    center = Offset(shimmerX, shimmerY),
                )
            }
        }

        // Center display - show "Complete!" when alarm/complete, otherwise show range
        val isAlarmOrComplete = status == TimerStatus.ALARM || status == TimerStatus.COMPLETE

        if (isAlarmOrComplete) {
            // Show completion message inside the circle - "Complete!" is less abrasive than "Time's up!"
            Text(
                text = "Complete!",
                style = MaterialTheme.typography.headlineMedium,
                color = TimerColors.AccentText.copy(alpha = pulseAlpha),
                textAlign = TextAlign.Center,
            )
        } else if (rangeText.isNotEmpty()) {
            Column(
                modifier = Modifier.fillMaxWidth(0.82f),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Text(
                    text = if (restText == null) "Range" else "Next round in",
                    modifier = Modifier.fillMaxWidth(),
                    style = MaterialTheme.typography.labelMedium,
                    color = if (status == TimerStatus.PAUSED) TimerColors.TextSecondary else TimerColors.TextMuted,
                    textAlign = TextAlign.Center,
                )
                RangeText(
                    text = restText ?: rangeText,
                    color = TimerColors.TextPrimary.copy(alpha = pulseAlpha),
                )
            }
        } else {
            // Fallback - should not happen for random timer
            Text(
                text = "...",
                style = MaterialTheme.typography.displayLarge,
                color = TimerColors.TextPrimary.copy(alpha = pulseAlpha),
                textAlign = TextAlign.Center,
            )
        }
    }
}

/** The range on one line. The circle is small on a sideways phone, so the text shrinks to fit. */
@Composable
internal fun RangeText(
    text: String,
    color: Color,
    modifier: Modifier = Modifier,
) {
    val style =
        if (text.length >= 14) {
            MaterialTheme.typography.titleLarge
        } else {
            MaterialTheme.typography.headlineLarge
        }

    Text(
        text = text,
        modifier = modifier.fillMaxWidth(),
        style = style,
        color = color,
        textAlign = TextAlign.Center,
        autoSize = TextAutoSize.StepBased(minFontSize = 8.sp, maxFontSize = style.fontSize, stepSize = 1.sp),
        maxLines = 1,
        overflow = TextOverflow.Ellipsis,
    )
}

fun formatDuration(duration: Duration): String {
    val totalSeconds = duration.inWholeSeconds.coerceAtLeast(0)
    val minutes = totalSeconds / 60
    val seconds = totalSeconds % 60
    return "%02d:%02d".format(minutes, seconds)
}

@Preview(showBackground = true, backgroundColor = 0xFF0F0A1A)
@Composable
private fun CircularTimerPreview() {
    RandomTimerTheme {
        CircularTimer(
            progress = 0.5f,
            status = TimerStatus.RUNNING,
            modifier = Modifier.size(280.dp),
            rangeText = "30s - 2m",
        )
    }
}

@Preview(showBackground = true, backgroundColor = 0xFF0F0A1A)
@Composable
private fun CircularTimerCompletePreview() {
    RandomTimerTheme {
        CircularTimer(
            progress = 1f,
            status = TimerStatus.COMPLETE,
            modifier = Modifier.size(280.dp),
        )
    }
}
