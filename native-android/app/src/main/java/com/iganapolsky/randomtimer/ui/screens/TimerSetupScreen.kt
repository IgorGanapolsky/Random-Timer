package com.iganapolsky.randomtimer.ui.screens

import android.content.Context
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.spring
import androidx.compose.animation.expandVertically
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.detectTapGestures
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.VolumeUp
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.AutoAwesome
import androidx.compose.material.icons.filled.Bolt
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material.icons.filled.LocalFireDepartment
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Remove
import androidx.compose.material.icons.filled.Repeat
import androidx.compose.material.icons.filled.Verified
import androidx.compose.material.icons.filled.WaterDrop
import androidx.compose.material.icons.filled.WorkspacePremium
import androidx.compose.material.icons.outlined.Timer
import androidx.compose.material3.CenterAlignedTopAppBar
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.stateDescription
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.iganapolsky.randomtimer.analytics.AnalyticsService
import com.iganapolsky.randomtimer.stats.TacticalCoach
import com.iganapolsky.randomtimer.domain.model.RangeToggleProfiles
import com.iganapolsky.randomtimer.domain.model.SoundType
import com.iganapolsky.randomtimer.domain.model.TimeRangeAdjuster
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.domain.model.VoiceGender
import com.iganapolsky.randomtimer.domain.model.activationLegacyRangePresetIfEligible
import com.iganapolsky.randomtimer.domain.model.sanitizedStoredRange
import com.iganapolsky.randomtimer.domain.model.toggleExtendedRange
import com.iganapolsky.randomtimer.ui.components.DrillPresetSection
import com.iganapolsky.randomtimer.ui.components.FullHeightSheet
import com.iganapolsky.randomtimer.ui.components.GlassCard
import com.iganapolsky.randomtimer.ui.components.IconLabel
import com.iganapolsky.randomtimer.ui.components.LegalLinks
import com.iganapolsky.randomtimer.ui.components.PrimaryButton
import com.iganapolsky.randomtimer.ui.components.ProLockChip
import com.iganapolsky.randomtimer.ui.components.ProUpsellCard
import com.iganapolsky.randomtimer.ui.components.RangeSummaryCard
import com.iganapolsky.randomtimer.ui.components.SecondaryButton
import com.iganapolsky.randomtimer.ui.components.TacticalSlider
import com.iganapolsky.randomtimer.ui.components.tacticalSwitchColors
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import com.iganapolsky.randomtimer.ui.theme.TimerColors
import kotlin.math.roundToInt
import kotlinx.coroutines.withTimeoutOrNull

private const val ONBOARDING_PREFS = "onboarding"
private const val KEY_RANGE_NUDGE_APPLIED = "activation_first_run_range_nudge_applied"
private const val COACH_PREFS = "tactical_coach"
private const val KEY_DISMISSED_COACH_TIP = "dismissed_coach_tip_text"

private data class SetupSpacingValues(
    val outerHorizontal: Dp,
    val listItem: Dp,
    val listTop: Dp,
    val listBottom: Dp,
    val cardContent: Dp,
    val headerToContent: Dp,
    val chipGap: Dp,
    val startButtonTop: Dp,
)

private object SetupSpacing {
    val regular =
        SetupSpacingValues(
            outerHorizontal = 16.dp,
            listItem = 16.dp,
            listTop = 8.dp,
            listBottom = 24.dp,
            cardContent = 16.dp,
            headerToContent = 8.dp,
            chipGap = 8.dp,
            startButtonTop = 16.dp,
        )

    val compact =
        SetupSpacingValues(
            outerHorizontal = 12.dp,
            listItem = 12.dp,
            listTop = 4.dp,
            listBottom = 16.dp,
            cardContent = 12.dp,
            headerToContent = 6.dp,
            chipGap = 6.dp,
            startButtonTop = 8.dp,
        )
}

internal fun primaryStartButtonText(hasFirstCompleted: Boolean): String =
    if (hasFirstCompleted) {
        "Start Timer"
    } else {
        "Start First Drill"
    }

internal fun readHasFirstCompleted(context: Context): Boolean =
    context
        .getSharedPreferences(AnalyticsService.PREFS_NAME, Context.MODE_PRIVATE)
        .getBoolean(AnalyticsService.KEY_HAS_COMPLETED, false)

@OptIn(ExperimentalMaterial3Api::class, ExperimentalFoundationApi::class, ExperimentalLayoutApi::class)
@Composable
fun TimerSetupScreen(
    config: TimerConfig,
    onConfigChange: (TimerConfig) -> Unit,
    onStartTimer: () -> Unit,
    onSoundPreview: (SoundType) -> Unit,
    onVolumePreview: (Float) -> Unit,
    onCommandCuePreview: (VoiceGender) -> Unit,
    totalSessions: Int = 0,
    currentStreak: Int = 0,
    isPro: Boolean = false,
    isElite: Boolean = false,
    onUpgradeTap: (String) -> Unit = {},
    onVoiceGenderSelected: (VoiceGender) -> Unit = {},
    onSecretUnlock: () -> Unit = {},
    proSoundTrialActive: Boolean = false,
    showRewardedAdOffer: Boolean = false,
    onWatchRewardedAd: () -> Unit = {},
    modifier: Modifier = Modifier,
) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var hasFirstCompleted by remember(context) { mutableStateOf(readHasFirstCompleted(context)) }
    val haptic = LocalHapticFeedback.current
    var showArsenal by remember { mutableStateOf(true) }
    var showSettings by rememberSaveable { mutableStateOf(false) }
    var showCustomRange by rememberSaveable { mutableStateOf(false) }
    var dismissedCoachTipText by remember(context) {
        mutableStateOf(
            context
                .getSharedPreferences(COACH_PREFS, Context.MODE_PRIVATE)
                .getString(KEY_DISMISSED_COACH_TIP, "")
                .orEmpty(),
        )
    }
    val activeCoachTip =
        TacticalCoach
            .tipFor(totalSessions = totalSessions, currentStreak = currentStreak)
            ?.takeIf { it != dismissedCoachTipText }
    var storedFreeMinSeconds by rememberSaveable { mutableIntStateOf(TimerConfig.DEFAULT.minSeconds) }
    var storedFreeMaxSeconds by rememberSaveable { mutableIntStateOf(TimerConfig.DEFAULT.maxSeconds) }
    var storedExtendedMinSeconds by rememberSaveable { mutableIntStateOf(TimerConfig.DEFAULT.minSeconds) }
    var storedExtendedMaxSeconds by rememberSaveable { mutableIntStateOf(TimerConfig.DEFAULT.maxSeconds) }

    LaunchedEffect(isPro) {
        showArsenal = true
    }

    DisposableEffect(lifecycleOwner, context) {
        val observer =
            LifecycleEventObserver { _, event ->
                if (event == Lifecycle.Event.ON_RESUME) {
                    hasFirstCompleted = readHasFirstCompleted(context)
                }
            }
        lifecycleOwner.lifecycle.addObserver(observer)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer) }
    }

    LaunchedEffect(
        config.useExtendedRange,
        config.minSeconds,
        config.maxSeconds,
    ) {
        val prefs = context.getSharedPreferences(ONBOARDING_PREFS, Context.MODE_PRIVATE)
        if (prefs.getBoolean(KEY_RANGE_NUDGE_APPLIED, false)) return@LaunchedEffect
        val next = activationLegacyRangePresetIfEligible(config)
        if (next != null) {
            prefs.edit().putBoolean(KEY_RANGE_NUDGE_APPLIED, true).apply()
            onConfigChange(next)
        }
    }

    LaunchedEffect(config.useExtendedRange, config.minSeconds, config.maxSeconds) {
        if (config.useExtendedRange) {
            val sanitized =
                sanitizedStoredRange(
                    minSeconds = config.minSeconds,
                    maxSeconds = config.maxSeconds,
                    maxSecondsLimit = TimerConfig.MAX_SECONDS_PRO,
                )
            storedExtendedMinSeconds = sanitized.first
            storedExtendedMaxSeconds = sanitized.second
        } else {
            val sanitized =
                sanitizedStoredRange(
                    minSeconds = config.minSeconds,
                    maxSeconds = config.maxSeconds,
                    maxSecondsLimit = TimerConfig.MAX_SECONDS_FREE,
                )
            storedFreeMinSeconds = sanitized.first
            storedFreeMaxSeconds = sanitized.second
        }
    }

    /** A range the user picks is final: the one-time move away from the old 30s-2m default must not undo it. */
    fun applyUserConfig(next: TimerConfig) {
        if (next.minSeconds != config.minSeconds || next.maxSeconds != config.maxSeconds) {
            context
                .getSharedPreferences(ONBOARDING_PREFS, Context.MODE_PRIVATE)
                .edit()
                .putBoolean(KEY_RANGE_NUDGE_APPLIED, true)
                .apply()
        }
        onConfigChange(next)
    }

    fun updateConfig(
        minSeconds: Int = config.minSeconds,
        maxSeconds: Int = config.maxSeconds,
        alarmDuration: Int = config.alarmDuration,
        repeatEnabled: Boolean = config.repeatEnabled,
        soundType: SoundType = config.soundType,
        volume: Float = config.volume,
        vibrationEnabled: Boolean = config.vibrationEnabled,
        useExtendedRange: Boolean = config.useExtendedRange,
        voiceEnabled: Boolean = config.voiceEnabled,
        voiceGender: VoiceGender = config.voiceGender,
        repeatRounds: Int = config.repeatRounds,
        restSeconds: Int = config.restSeconds,
    ) {
        applyUserConfig(
            config.copy(
                minSeconds = minSeconds,
                maxSeconds = maxSeconds,
                alarmDuration = alarmDuration,
                hiddenMode = false,
                repeatEnabled = repeatEnabled,
                soundType = soundType,
                volume = volume,
                vibrationEnabled = vibrationEnabled,
                useExtendedRange = useExtendedRange,
                voiceEnabled = voiceEnabled,
                voiceGender = voiceGender,
                repeatRounds = repeatRounds,
                restSeconds = restSeconds,
            ),
        )
    }

    BoxWithConstraints(modifier = modifier.fillMaxSize()) {
        val isCompactHeight = TimerSetupLayoutPolicy.isCompactHeightViewport(maxHeight.value.toInt())
        val showTitle = TimerSetupLayoutPolicy.showsTitleBar(maxHeight.value.toInt())
        val spacing = if (isCompactHeight) SetupSpacing.compact else SetupSpacing.regular

        @Composable
        fun ExtendedRangeLock() {
            Text(
                text = "PRO: 1H \uD83D\uDD12",
                style = MaterialTheme.typography.labelSmall,
                color = TimerColors.AccentText,
                modifier =
                    Modifier.clickable(
                        interactionSource = remember { MutableInteractionSource() },
                        indication = null,
                    ) {
                        onUpgradeTap("extended_range")
                    },
            )
        }

        @Composable
        fun TimerRangeCard() {
            GlassCard(modifier = Modifier.fillMaxWidth(), padding = spacing.cardContent) {
                Column {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconLabel(
                            text = "Timer Range",
                            icon = Icons.Outlined.Timer,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                            color = TimerColors.TextPrimary,
                        )
                        Spacer(modifier = Modifier.weight(1f))
                        if (!isPro) {
                            ExtendedRangeLock()
                        } else {
                            FilterChip(
                                selected = config.useExtendedRange,
                                onClick = {
                                    val result =
                                        toggleExtendedRange(
                                            current = config,
                                            profiles =
                                                RangeToggleProfiles(
                                                    freeMinSeconds = storedFreeMinSeconds,
                                                    freeMaxSeconds = storedFreeMaxSeconds,
                                                    extendedMinSeconds = storedExtendedMinSeconds,
                                                    extendedMaxSeconds = storedExtendedMaxSeconds,
                                                ),
                                        )
                                    storedFreeMinSeconds = result.profiles.freeMinSeconds
                                    storedFreeMaxSeconds = result.profiles.freeMaxSeconds
                                    storedExtendedMinSeconds = result.profiles.extendedMinSeconds
                                    storedExtendedMaxSeconds = result.profiles.extendedMaxSeconds
                                    onConfigChange(result.config)
                                },
                                label = {
                                    Text(
                                        text = if (config.useExtendedRange) "1H" else "5m",
                                        style = MaterialTheme.typography.labelMedium,
                                        fontWeight = if (config.useExtendedRange) FontWeight.Bold else FontWeight.Normal,
                                    )
                                },
                                colors =
                                    FilterChipDefaults.filterChipColors(
                                        containerColor = TimerColors.GlassBackground,
                                        selectedContainerColor = TimerColors.AccentPrimary.copy(alpha = 0.3f),
                                        labelColor = TimerColors.TextSecondary,
                                        selectedLabelColor = TimerColors.AccentText,
                                    ),
                                border =
                                    FilterChipDefaults.filterChipBorder(
                                        borderColor = TimerColors.GlassBorder,
                                        selectedBorderColor = TimerColors.AccentPrimary,
                                        enabled = true,
                                        selected = config.useExtendedRange,
                                    ),
                            )
                        }
                    }
                    Spacer(modifier = Modifier.height(spacing.headerToContent))
                    Text(
                        text = "Each timer picks a random duration in your range \u2014 stay ready for anything.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    Spacer(modifier = Modifier.height(spacing.headerToContent))

                    val maxRange =
                        if (isPro &&
                            config.useExtendedRange
                        ) {
                            TimerConfig.MAX_SECONDS_PRO
                        } else {
                            TimerConfig.MAX_SECONDS_FREE
                        }
                    TimeRangeSliders(
                        minValue = config.minSeconds,
                        maxValue = config.maxSeconds,
                        maxSliderRange = maxRange.toFloat(),
                        compactMode = isCompactHeight,
                        onMinChange = { newMin ->
                            val (min, max) =
                                TimeRangeAdjuster.adjustForMinChange(
                                    currentMinSeconds = config.minSeconds,
                                    currentMaxSeconds = config.maxSeconds,
                                    newMinSeconds = newMin,
                                    maxSecondsLimit = maxRange,
                                )
                            updateConfig(minSeconds = min, maxSeconds = max)
                        },
                        onMaxChange = { newMax ->
                            val (adjMin, adjMax) =
                                TimeRangeAdjuster.adjustForMaxChange(
                                    currentMinSeconds = config.minSeconds,
                                    currentMaxSeconds = config.maxSeconds,
                                    newMaxSeconds = newMax,
                                    maxSecondsLimit = maxRange,
                                )
                            updateConfig(minSeconds = adjMin, maxSeconds = adjMax)
                        },
                    )
                }
            }
        }

        @Composable
        fun AlarmSoundCard() {
            GlassCard(modifier = Modifier.fillMaxWidth(), padding = spacing.cardContent) {
                Column {
                    IconLabel(
                        text = "Alarm Sound",
                        icon = Icons.Filled.Notifications,
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = TimerColors.TextPrimary,
                    )

                    Spacer(modifier = Modifier.height(spacing.headerToContent))

                    // Duration Chips
                    FlowRow(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(spacing.chipGap),
                    ) {
                        TimerConfig.ALARM_DURATION_OPTIONS.forEach { duration ->
                            FilterChip(
                                selected = config.alarmDuration == duration,
                                onClick = {
                                    haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                    updateConfig(alarmDuration = duration)
                                },
                                label = {
                                    Text(
                                        text = "${duration}s",
                                        style = MaterialTheme.typography.labelSmall,
                                        color =
                                            if (config.alarmDuration ==
                                                duration
                                            ) {
                                                TimerColors.AccentText
                                            } else {
                                                TimerColors.TextSecondary
                                            },
                                    )
                                },
                                colors =
                                    FilterChipDefaults.filterChipColors(
                                        containerColor = TimerColors.GlassBackground,
                                        selectedContainerColor = TimerColors.AccentPrimary.copy(alpha = 0.2f),
                                    ),
                                border =
                                    FilterChipDefaults.filterChipBorder(
                                        borderColor = TimerColors.GlassBorder,
                                        selectedBorderColor = TimerColors.AccentPrimary,
                                        enabled = true,
                                        selected = config.alarmDuration == duration,
                                    ),
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(16.dp))

                    // AI Voice Callouts (Elite Feature)
                    Column(
                        modifier =
                            Modifier
                                .fillMaxWidth()
                                .padding(vertical = 8.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.Top,
                        ) {
                            Column(
                                modifier = Modifier.weight(1f),
                                verticalArrangement = Arrangement.spacedBy(4.dp),
                            ) {
                                IconLabel(
                                    text = "Voice Callouts",
                                    icon = Icons.Filled.GraphicEq,
                                    style = MaterialTheme.typography.titleSmall,
                                    fontWeight = FontWeight.SemiBold,
                                    color = if (isPro) TimerColors.TextPrimary else TimerColors.TextMuted,
                                )
                                Text(
                                    text = "Time checks and command cues that keep you sharp under pressure",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = TimerColors.TextMuted,
                                )
                            }

                            Spacer(modifier = Modifier.width(12.dp))

                            if (isPro) {
                                Switch(
                                    checked = config.voiceEnabled,
                                    onCheckedChange = { updateConfig(voiceEnabled = it) },
                                    modifier = Modifier.semantics { contentDescription = "Voice Enabled" },
                                    colors = tacticalSwitchColors(),
                                )
                            } else {
                                Row(
                                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Surface(
                                        onClick = {
                                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                            onCommandCuePreview(config.voiceGender)
                                        },
                                        modifier =
                                            Modifier.semantics { contentDescription = "Preview Voice Callouts" },
                                        shape = RoundedCornerShape(4.dp),
                                        color = TimerColors.AccentPrimary.copy(alpha = 0.1f),
                                    ) {
                                        Text(
                                            text = "PREVIEW",
                                            style = MaterialTheme.typography.labelSmall,
                                            fontWeight = FontWeight.Bold,
                                            color = TimerColors.AccentText,
                                            modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                        )
                                    }
                                    ProLockChip(
                                        onClick = {
                                            onUpgradeTap("voice_callouts")
                                        },
                                        modifier =
                                            Modifier.semantics { contentDescription = "Unlock Voice Callouts" },
                                    )
                                }
                            }
                        }

                        if (config.voiceEnabled || !isPro) {
                            Row(
                                modifier =
                                    Modifier
                                        .fillMaxWidth()
                                        .padding(top = 8.dp),
                                horizontalArrangement = Arrangement.spacedBy(8.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                VoiceGender.entries.forEach { gender ->
                                    FilterChip(
                                        selected = config.voiceGender == gender,
                                        onClick = {
                                            updateConfig(voiceGender = gender)
                                            onVoiceGenderSelected(gender)
                                            onCommandCuePreview(gender)
                                        },
                                        label = {
                                            Text(
                                                text =
                                                    if (gender == VoiceGender.MALE) {
                                                        "Male"
                                                    } else {
                                                        "Female"
                                                    },
                                            )
                                        },
                                        colors =
                                            FilterChipDefaults.filterChipColors(
                                                selectedContainerColor = TimerColors.AccentPrimary.copy(alpha = 0.2f),
                                                selectedLabelColor = TimerColors.AccentText,
                                            ),
                                        border =
                                            FilterChipDefaults.filterChipBorder(
                                                selectedBorderColor = TimerColors.AccentPrimary,
                                                enabled = true,
                                                selected = config.voiceGender == gender,
                                            ),
                                    )
                                }
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(16.dp))

                    // Core Sounds
                    Row(
                        modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Min),
                        horizontalArrangement = Arrangement.spacedBy(12.dp),
                    ) {
                        SoundTypeButton(
                            label = "Fire Alarm",
                            icon = Icons.Filled.LocalFireDepartment,
                            selected = config.soundType == SoundType.INTENSE,
                            onClick = {
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                updateConfig(soundType = SoundType.INTENSE)
                                onSoundPreview(SoundType.INTENSE)
                            },
                            modifier = Modifier.weight(1f).fillMaxHeight(),
                        )
                        SoundTypeButton(
                            label = "Gentle",
                            icon = Icons.Filled.WaterDrop,
                            selected = config.soundType == SoundType.GENTLE,
                            onClick = {
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                updateConfig(soundType = SoundType.GENTLE)
                                onSoundPreview(SoundType.GENTLE)
                            },
                            modifier = Modifier.weight(1f).fillMaxHeight(),
                        )
                    }

                    Spacer(modifier = Modifier.height(20.dp))

                    // Volume
                    VolumeSlider(
                        value = config.volume,
                        onValueChange = {
                            updateConfig(volume = it)
                            onVolumePreview(it)
                        },
                        onValueChangeFinished = { },
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    // Vibration
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "Vibration",
                            style = MaterialTheme.typography.bodyMedium,
                            color = TimerColors.TextSecondary,
                        )
                        Switch(
                            checked = config.vibrationEnabled,
                            modifier = Modifier.semantics { contentDescription = "Vibration" },
                            onCheckedChange = { newValue ->
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                onConfigChange(
                                    config.copy(vibrationEnabled = newValue),
                                )
                            },
                            colors = tacticalSwitchColors(),
                        )
                    }
                }
            }
        }

        @Composable
        fun RepeatLoopCard() {
            GlassCard(modifier = Modifier.fillMaxWidth(), padding = spacing.cardContent) {
                Column {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        IconLabel(
                            text = "Repeat Loop",
                            icon = Icons.Filled.Repeat,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.SemiBold,
                        )

                        Switch(
                            checked = config.repeatEnabled,
                            modifier = Modifier.semantics { contentDescription = "Loop Enabled" },
                            onCheckedChange = { updateConfig(repeatEnabled = it) },
                            colors = tacticalSwitchColors(),
                        )
                    }

                    if (config.repeatEnabled) {
                        Spacer(modifier = Modifier.height(16.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = repeatLoopDetailTitle(isPro = isPro),
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = FontWeight.SemiBold,
                                    color = if (isPro) TimerColors.TextPrimary else TimerColors.TextMuted,
                                )
                                Text(
                                    text =
                                        repeatLoopDetailSummary(
                                            isPro = isPro,
                                            repeatRounds = config.repeatRounds,
                                        ),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = TimerColors.AccentText,
                                )
                            }

                            if (isPro) {
                                IconButton(
                                    onClick = {
                                        if (config.repeatRounds > 0) {
                                            updateConfig(repeatRounds = config.repeatRounds - 1)
                                        }
                                    },
                                ) {
                                    Icon(
                                        Icons.Default.Remove,
                                        contentDescription = "Decrease Rounds",
                                        tint = TimerColors.TextPrimary,
                                    )
                                }
                                Text(
                                    text = config.repeatRounds.toString(),
                                    style = MaterialTheme.typography.bodyLarge,
                                    color = TimerColors.TextPrimary,
                                    modifier = Modifier.padding(horizontal = 8.dp),
                                )
                                IconButton(
                                    onClick = {
                                        if (config.repeatRounds < 100) {
                                            updateConfig(repeatRounds = config.repeatRounds + 1)
                                        }
                                    },
                                ) {
                                    Icon(
                                        Icons.Default.Add,
                                        contentDescription = "Increase Rounds",
                                        tint = TimerColors.TextPrimary,
                                    )
                                }
                            } else {
                                ProLockChip(
                                    onClick = {
                                        onUpgradeTap("repeat_loop")
                                    },
                                )
                            }
                        }
                        Spacer(modifier = Modifier.height(8.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = "Rest Between Rounds",
                                    style = MaterialTheme.typography.labelMedium,
                                    fontWeight = FontWeight.SemiBold,
                                    color = TimerColors.TextPrimary,
                                )
                                Text(
                                    text = if (config.restSeconds == 0) "No rest" else formatTime(config.restSeconds),
                                    style = MaterialTheme.typography.labelSmall,
                                    color = TimerColors.AccentText,
                                    modifier = Modifier.testTag("rest_value"),
                                )
                            }
                            IconButton(
                                onClick = {
                                    TimerConfig.REST_OPTIONS.lastOrNull { it < config.restSeconds }?.let {
                                        updateConfig(restSeconds = it)
                                    }
                                },
                            ) {
                                Icon(
                                    Icons.Default.Remove,
                                    contentDescription = "Decrease rest",
                                    tint = TimerColors.TextPrimary,
                                )
                            }
                            IconButton(
                                onClick = {
                                    TimerConfig.REST_OPTIONS.firstOrNull { it > config.restSeconds }?.let {
                                        updateConfig(restSeconds = it)
                                    }
                                },
                            ) {
                                Icon(
                                    Icons.Default.Add,
                                    contentDescription = "Increase rest",
                                    tint = TimerColors.TextPrimary,
                                )
                            }
                        }
                    }
                }
            }
        }

        @Composable
        fun SoundArsenalSection() {
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 4.dp),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Row(
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Sound Arsenal",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = if (isPro) TimerColors.TextPrimary else TimerColors.TextMuted,
                        modifier =
                            Modifier.pointerInput(isPro) {
                                detectTapGestures(
                                    onTap = {
                                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                        showArsenal = !showArsenal
                                    },
                                    onPress = {
                                        val released = withTimeoutOrNull(8000L) { tryAwaitRelease() }
                                        if (released == null) {
                                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                            onSecretUnlock()
                                        }
                                    },
                                )
                            },
                    )

                    if (!isPro) {
                        ProLockChip(
                            onClick = {
                                haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                                onUpgradeTap("pro_sounds")
                            },
                            modifier =
                                Modifier.semantics { contentDescription = "Unlock Sound Arsenal" },
                        )
                    }
                }

                val actionLabel =
                    when {
                        showArsenal -> "Hide Sound Arsenal"
                        isPro -> "View Sound Arsenal"
                        else -> "Preview Sounds"
                    }
                Text(
                    text = actionLabel,
                    style = MaterialTheme.typography.labelSmall,
                    color = TimerColors.AccentText,
                    fontWeight = FontWeight.Bold,
                    modifier =
                        Modifier.clickable {
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            showArsenal = !showArsenal
                        },
                )
            }

            AnimatedVisibility(
                visible = showArsenal,
                enter = fadeIn() + expandVertically(),
                exit = fadeOut() + shrinkVertically(),
            ) {
                SoundArsenalCard(
                    config = config,
                    isPro = isPro,
                    proSoundTrialActive = proSoundTrialActive,
                    showRewardedAdOffer = showRewardedAdOffer,
                    padding = spacing.cardContent,
                    headerToContent = spacing.headerToContent,
                    onSelectSound = { sound ->
                        haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                        updateConfig(soundType = sound)
                        onSoundPreview(sound)
                    },
                    onPreviewSound = onSoundPreview,
                    onUpgradeTap = onUpgradeTap,
                    onWatchRewardedAd = onWatchRewardedAd,
                )
            }
        }

        Scaffold(
            topBar = {
                if (showTitle) {
                    CenterAlignedTopAppBar(
                        title = {
                            Text(
                                text = "Random Tactical Timer",
                                style = MaterialTheme.typography.titleMedium,
                                fontWeight = FontWeight.SemiBold,
                                color = TimerColors.TextPrimary,
                            )
                        },
                        windowInsets =
                            WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal),
                        colors =
                            TopAppBarDefaults.topAppBarColors(
                                containerColor = TimerColors.BackgroundDark,
                            ),
                    )
                }
            },
            bottomBar = {
                Column(
                    modifier =
                        Modifier
                            .fillMaxWidth()
                            .windowInsetsPadding(
                                WindowInsets.safeDrawing.only(
                                    WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom,
                                ),
                            )
                            .padding(horizontal = spacing.outerHorizontal)
                            .padding(bottom = 16.dp, top = 8.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    PrimaryButton(
                        text = primaryStartButtonText(hasFirstCompleted),
                        onClick = onStartTimer,
                        modifier =
                            Modifier
                                .semantics { testTagsAsResourceId = true }
                                .testTag("start_timer")
                                .graphicsLayer {
                                    scaleX = 1.02f
                                    scaleY = 1.02f
                                },
                    )
                }
            },
            containerColor = TimerColors.BackgroundDark,
            contentWindowInsets = WindowInsets.safeDrawing,
            modifier = Modifier.fillMaxSize(),
        ) { paddingValues ->
            LazyColumn(
                modifier =
                    Modifier
                        .fillMaxSize()
                        .semantics { testTagsAsResourceId = true }
                        .testTag("setup_home")
                        .padding(paddingValues)
                        .padding(horizontal = spacing.outerHorizontal),
                verticalArrangement = Arrangement.spacedBy(spacing.listItem),
                contentPadding =
                    PaddingValues(
                        top = spacing.listTop,
                        bottom = spacing.listBottom,
                    ),
            ) {
                // 0. Momentum & status strip (matches iOS momentumHeaderBar)
                item {
                    MomentumHeaderBar(
                        totalSessions = totalSessions,
                        currentStreak = currentStreak,
                        isPro = isPro,
                        onExplorePro = { onUpgradeTap("setup_upgrade_cta") },
                    )
                }

                item {
                    DrillPresetSection(
                        config = config,
                        formatSeconds = ::formatTime,
                        onPresetTap = { preset ->
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            applyUserConfig(preset.applyTo(config))
                        },
                        onCustomTap = { showCustomRange = true },
                    )
                }

                item {
                    RangeSummaryCard(
                        minText = formatTime(config.minSeconds),
                        maxText = formatTime(config.maxSeconds),
                        onAdjust = { showCustomRange = true },
                        proBadge = { if (!isPro) ExtendedRangeLock() },
                    )
                }

                if (activeCoachTip != null) {
                    item {
                        TacticalCoachCard(
                            tip = activeCoachTip,
                            onDismiss = {
                                dismissedCoachTipText = activeCoachTip
                                context
                                    .getSharedPreferences(COACH_PREFS, Context.MODE_PRIVATE)
                                    .edit()
                                    .putString(KEY_DISMISSED_COACH_TIP, activeCoachTip)
                                    .apply()
                            },
                        )
                    }
                }

                if (!isPro) {
                    item {
                        ProUpsellCard(onUnlock = { onUpgradeTap("setup_upgrade_cta") })
                    }
                }

                item {
                    SecondaryButton(
                        text = "Settings",
                        onClick = { showSettings = true },
                        modifier = Modifier.testTag("open_settings"),
                    )
                }
            }
        }

        if (showCustomRange) {
            FullHeightSheet(title = "Custom Range", onDismiss = { showCustomRange = false }) {
                TimerRangeCard()
            }
        }

        if (showSettings) {
            FullHeightSheet(title = "Settings", onDismiss = { showSettings = false }) {
                AlarmSoundCard()
                RepeatLoopCard()
                SoundArsenalSection()
                LegalLinks()
            }
        }
    }
}

internal fun momentumPillText(
    totalSessions: Int,
    currentStreak: Int,
): String =
    if (totalSessions > 0) {
        val drillWord = if (totalSessions == 1) "drill" else "drills"
        "${currentStreak}d streak · $totalSessions $drillWord"
    } else {
        "READY · DRILL #1"
    }

@Composable
private fun MomentumHeaderBar(
    totalSessions: Int,
    currentStreak: Int,
    isPro: Boolean,
    onExplorePro: () -> Unit,
) {
    Row(
        modifier = Modifier.fillMaxWidth(),
        horizontalArrangement = Arrangement.SpaceBetween,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Surface(
            modifier = Modifier.testTag("training_momentum_pill"),
            shape = CircleShape,
            color = TimerColors.GlassBackground,
            border = BorderStroke(1.dp, TimerColors.GlassBorder),
        ) {
            Row(
                modifier = Modifier.padding(horizontal = 12.dp, vertical = 7.dp),
                horizontalArrangement = Arrangement.spacedBy(6.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = if (totalSessions > 0) Icons.Filled.LocalFireDepartment else Icons.Filled.Bolt,
                    contentDescription = null,
                    tint = if (totalSessions > 0) TimerColors.AccentText else TimerColors.TimerActive,
                    modifier = Modifier.size(14.dp),
                )
                Text(
                    text = momentumPillText(totalSessions = totalSessions, currentStreak = currentStreak),
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = if (totalSessions > 0) FontWeight.SemiBold else FontWeight.Bold,
                    color = if (totalSessions > 0) TimerColors.TextPrimary else TimerColors.TextSecondary,
                )
            }
        }

        if (isPro) {
            Surface(
                modifier = Modifier.testTag("pro_all_access_badge"),
                shape = CircleShape,
                color = TimerColors.AccentPrimary.copy(alpha = 0.14f),
                border = BorderStroke(1.dp, TimerColors.AccentPrimary.copy(alpha = 0.45f)),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.spacedBy(5.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.Filled.Verified,
                        contentDescription = null,
                        tint = TimerColors.AccentText,
                        modifier = Modifier.size(14.dp),
                    )
                    Text(
                        text = "PRO ALL ACCESS",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.ExtraBold,
                        color = TimerColors.AccentText,
                    )
                }
            }
        } else {
            Surface(
                onClick = onExplorePro,
                modifier =
                    Modifier
                        .testTag("header_pro_pill")
                        .semantics { contentDescription = "Explore Pro features" },
                shape = CircleShape,
                color = TimerColors.AccentPrimary.copy(alpha = 0.12f),
                border = BorderStroke(1.dp, TimerColors.AccentPrimary.copy(alpha = 0.35f)),
            ) {
                Row(
                    modifier = Modifier.padding(horizontal = 10.dp, vertical = 6.dp),
                    horizontalArrangement = Arrangement.spacedBy(4.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.Filled.WorkspacePremium,
                        contentDescription = null,
                        tint = TimerColors.AccentText,
                        modifier = Modifier.size(14.dp),
                    )
                    Text(
                        text = "PRO",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.ExtraBold,
                        color = TimerColors.AccentText,
                    )
                }
            }
        }
    }
}

@Composable
private fun TacticalCoachCard(
    tip: String,
    onDismiss: () -> Unit,
) {
    GlassCard(
        modifier = Modifier.fillMaxWidth().testTag("tactical_coach_card"),
        padding = 14.dp,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
            verticalAlignment = Alignment.Top,
        ) {
            Icon(
                imageVector = Icons.Filled.AutoAwesome,
                contentDescription = null,
                tint = TimerColors.AccentText,
                modifier = Modifier.padding(top = 2.dp).size(18.dp),
            )
            Column(
                modifier = Modifier.weight(1f),
                verticalArrangement = Arrangement.spacedBy(4.dp),
            ) {
                Text(
                    text = "TACTICAL COACH",
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.AccentText,
                )
                Text(
                    text = tip,
                    style = MaterialTheme.typography.bodySmall,
                    color = TimerColors.TextPrimary,
                )
            }
            IconButton(
                onClick = onDismiss,
                modifier = Modifier.size(28.dp),
            ) {
                Icon(
                    imageVector = Icons.Filled.Close,
                    contentDescription = "Dismiss tactical coach tip",
                    tint = TimerColors.TextMuted,
                    modifier = Modifier.size(16.dp),
                )
            }
        }
    }
}

internal fun repeatLoopDetailTitle(isPro: Boolean): String = "Round Selection"

internal fun repeatLoopDetailSummary(
    isPro: Boolean,
    repeatRounds: Int,
): String =
    when {
        !isPro -> "Infinite Loop (Pro: set 1–100 rounds)"
        repeatRounds == 0 -> "Infinite Rounds"
        else -> "$repeatRounds Rounds"
    }

internal fun soundArsenalFreeFooterText(
    canEquipProSounds: Boolean,
): String =
    if (canEquipProSounds) {
        "Trial active — tap a Pro sound to equip it for your next drill."
    } else {
        "Tap a sound to preview. Unlock Pro to equip it."
    }

internal const val SOUND_ARSENAL_REWARDED_AD_CTA = "Watch ad to try one Pro sound"

@Composable
private fun SoundArsenalCard(
    config: TimerConfig,
    isPro: Boolean,
    proSoundTrialActive: Boolean,
    showRewardedAdOffer: Boolean,
    padding: Dp,
    headerToContent: Dp,
    onSelectSound: (SoundType) -> Unit,
    onPreviewSound: (SoundType) -> Unit,
    onUpgradeTap: (String) -> Unit,
    onWatchRewardedAd: () -> Unit,
) {
    val canEquipProSounds = isPro || proSoundTrialActive
    GlassCard(
        modifier =
            Modifier.fillMaxWidth().graphicsLayer {
                alpha = if (canEquipProSounds) 1f else 0.6f
            },
        padding = padding,
    ) {
        Column {
            IconLabel(
                text = "Sound Arsenal",
                icon = Icons.AutoMirrored.Filled.VolumeUp,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = if (canEquipProSounds) TimerColors.TextPrimary else TimerColors.TextMuted,
            )
            Spacer(modifier = Modifier.height(headerToContent))

            val proSounds = SoundType.PRO
            for (row in proSounds.chunked(2)) {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.spacedBy(12.dp),
                ) {
                    for (sound in row) {
                        SoundTypeButton(
                            label =
                                sound.name
                                    .lowercase()
                                    .replaceFirstChar { it.uppercase() }
                                    .replace("_", " ") +
                                    if (!canEquipProSounds) " \uD83D\uDD12" else "",
                            selected = config.soundType == sound,
                            onClick = {
                                if (canEquipProSounds) {
                                    onSelectSound(sound)
                                } else {
                                    onPreviewSound(sound)
                                }
                            },
                            modifier = Modifier.weight(1f),
                        )
                    }
                    if (row.size == 1) {
                        Spacer(modifier = Modifier.weight(1f))
                    }
                }
                Spacer(modifier = Modifier.height(8.dp))
            }

            if (!isPro) {
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    Text(
                        text = soundArsenalFreeFooterText(canEquipProSounds),
                        style = MaterialTheme.typography.labelSmall,
                        color = TimerColors.TextMuted,
                        textAlign = TextAlign.Center,
                    )
                    if (showRewardedAdOffer && !canEquipProSounds) {
                        Text(
                            text = SOUND_ARSENAL_REWARDED_AD_CTA,
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = FontWeight.Bold,
                            color = TimerColors.AccentText,
                            textAlign = TextAlign.Center,
                            modifier =
                                Modifier
                                    .testTag("rewarded_ad_cta")
                                    .clickable { onWatchRewardedAd() },
                        )
                    }
                }
            }
        }
    }
}

@Composable
private fun TimeRangeSliders(
    minValue: Int,
    maxValue: Int,
    maxSliderRange: Float = TimerConfig.MAX_SECONDS_FREE.toFloat(),
    compactMode: Boolean = false,
    enabled: Boolean = true,
    onMinChange: (Int) -> Unit,
    onMaxChange: (Int) -> Unit,
) {
    val haptic = LocalHapticFeedback.current
    val coarseNudgeStep = 5
    val fineNudgeStep = 1
    val minFloorSeconds = TimeRangeAdjuster.DEFAULT_MIN_SECONDS
    val minGapSeconds = TimeRangeAdjuster.DEFAULT_MIN_GAP_SECONDS
    val maxSliderRangeInt = maxSliderRange.toInt()
    val sectionGap = if (compactMode) 8.dp else 12.dp
    val rowGap = 4.dp
    val nudgeSize = 32.dp

    Column(verticalArrangement = Arrangement.spacedBy(sectionGap)) {
        // Display
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.Center,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = formatTime(minValue),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                color = if (enabled) TimerColors.TextPrimary else TimerColors.TextMuted,
            )
            Text(
                text = " - ",
                style = MaterialTheme.typography.titleMedium,
                color = TimerColors.TextSecondary,
            )
            Text(
                text = formatTime(maxValue),
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.Bold,
                color = if (enabled) TimerColors.TextPrimary else TimerColors.TextMuted,
            )
        }

        // Min slider
        Column {
            Text(
                text = "Minimum: ${formatTime(minValue)}",
                style = MaterialTheme.typography.labelSmall,
                color = TimerColors.TextMuted,
                modifier = Modifier.fillMaxWidth(),
                textAlign = TextAlign.Center,
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(rowGap),
            ) {
                NudgeButton(
                    label = "\u2212",
                    enabled = enabled && minValue >= (minFloorSeconds + coarseNudgeStep),
                    description = "Decrease minimum",
                    onClick = { onMinChange(minValue - coarseNudgeStep) },
                    width = nudgeSize,
                    height = nudgeSize,
                )
                TacticalSlider(
                    value = minValue.toFloat(),
                    onValueChange = { raw ->
                        val snapped = snapToStep(raw, coarseNudgeStep, minFloorSeconds, maxSliderRangeInt - minGapSeconds)
                        onMinChange(snapped)
                    },
                    enabled = enabled,
                    valueRange = minFloorSeconds.toFloat()..(maxSliderRangeInt - minGapSeconds).toFloat(),
                    modifier =
                        Modifier
                            .weight(1f)
                            .semantics(mergeDescendants = true) {
                                contentDescription = "Minimum time slider"
                                stateDescription = formatTime(minValue)
                            },
                )
                NudgeButton(
                    label = "+",
                    enabled = enabled && minValue <= (maxValue - minGapSeconds - coarseNudgeStep),
                    description = "Increase minimum",
                    onClick = { onMinChange(minValue + coarseNudgeStep) },
                    width = nudgeSize,
                    height = nudgeSize,
                )
            }
        }

        // Max slider
        Column {
            Text(
                text = "Maximum: ${formatTime(maxValue)}",
                style = MaterialTheme.typography.labelSmall,
                color = TimerColors.TextMuted,
                modifier = Modifier.fillMaxWidth(),
                textAlign = TextAlign.Center,
            )
            Row(
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(rowGap),
            ) {
                NudgeButton(
                    label = "\u2212",
                    enabled = enabled && maxValue >= (minValue + minGapSeconds + coarseNudgeStep),
                    description = "Decrease maximum",
                    onClick = { onMaxChange(maxValue - coarseNudgeStep) },
                    width = nudgeSize,
                    height = nudgeSize,
                )
                TacticalSlider(
                    value = maxValue.toFloat(),
                    onValueChange = { raw ->
                        val snapped = snapToStep(raw, coarseNudgeStep, minGapSeconds, maxSliderRangeInt)
                        onMaxChange(snapped)
                    },
                    enabled = enabled,
                    valueRange = minGapSeconds.toFloat()..maxSliderRange,
                    modifier =
                        Modifier
                            .weight(1f)
                            .semantics(mergeDescendants = true) {
                                contentDescription = "Maximum time slider"
                                stateDescription = formatTime(maxValue)
                            },
                )
                NudgeButton(
                    label = "+",
                    enabled = enabled && maxValue <= (maxSliderRangeInt - coarseNudgeStep),
                    description = "Increase maximum",
                    onClick = { onMaxChange(maxValue + coarseNudgeStep) },
                    width = nudgeSize,
                    height = nudgeSize,
                )
            }
        }
    }
}

private fun snapToStep(
    rawValue: Float,
    stepSize: Int,
    min: Int,
    max: Int,
): Int {
    val snapped = (rawValue / stepSize).roundToInt() * stepSize
    return snapped.coerceIn(min, max)
}

@Composable
private fun NudgeButton(
    label: String,
    enabled: Boolean,
    onClick: () -> Unit,
    width: Dp,
    height: Dp,
    description: String,
    modifier: Modifier = Modifier,
) {
    Surface(
        onClick = onClick,
        enabled = enabled,
        shape = CircleShape,
        color = if (enabled) TimerColors.AccentPrimary.copy(alpha = 0.12f) else TimerColors.GlassBackground,
        border =
            BorderStroke(
                1.dp,
                if (enabled) TimerColors.AccentPrimary.copy(alpha = 0.6f) else TimerColors.GlassBorder,
            ),
        modifier = modifier.size(width).semantics { contentDescription = description },
    ) {
        Column(
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                text = label,
                style = MaterialTheme.typography.labelLarge,
                fontWeight = FontWeight.Bold,
                color = if (enabled) TimerColors.AccentText else TimerColors.TextMuted,
                textAlign = TextAlign.Center,
            )
        }
    }
}

private fun formatTime(seconds: Int): String =
    if (seconds >= 60) {
        val mins = seconds / 60
        val secs = seconds % 60
        if (secs > 0) "${mins}m ${secs}s" else "${mins}m"
    } else {
        "${seconds}s"
    }

@Composable
private fun SoundTypeButton(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    icon: ImageVector? = null,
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

    Surface(
        onClick = onClick,
        modifier =
            modifier.graphicsLayer {
                scaleX = scale
                scaleY = scale
                this.alpha = alpha
            },
        interactionSource = interactionSource,
        shape = RoundedCornerShape(12.dp),
        color =
            if (selected) {
                TimerColors.AccentPrimary.copy(alpha = 0.15f)
            } else {
                TimerColors.GlassBackground
            },
        border =
            BorderStroke(
                width = if (selected) 2.dp else 1.dp,
                color = if (selected) TimerColors.AccentPrimary else TimerColors.GlassBorder,
            ),
    ) {
        Row(
            modifier = Modifier.padding(horizontal = 14.dp, vertical = 12.dp),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Icon(
                imageVector = Icons.Filled.CheckCircle,
                contentDescription = null,
                tint = TimerColors.AccentText.copy(alpha = if (selected) 1f else 0f),
                modifier = Modifier.size(18.dp),
            )
            val contentColor = if (selected) TimerColors.AccentText else TimerColors.TextPrimary
            if (icon != null) {
                Icon(
                    imageVector = icon,
                    contentDescription = null,
                    tint = contentColor,
                    modifier = Modifier.size(18.dp),
                )
            }
            Text(
                text = label,
                style = MaterialTheme.typography.bodyMedium,
                color = contentColor,
            )
        }
    }
}

@Composable
private fun VolumeSlider(
    value: Float,
    onValueChange: (Float) -> Unit,
    onValueChangeFinished: () -> Unit,
) {
    Column {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            IconLabel(
                text = "Volume",
                icon = Icons.AutoMirrored.Filled.VolumeUp,
                style = MaterialTheme.typography.bodyMedium,
                color = TimerColors.TextSecondary,
            )
            Text(
                text = "${(value * 100).toInt()}%",
                style = MaterialTheme.typography.labelMedium,
                color = TimerColors.TextPrimary,
            )
        }
        Row(
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp),
        ) {
            NudgeButton(
                label = "\u2212",
                enabled = value > 0f,
                description = "Decrease volume",
                onClick = { onValueChange((value - 0.05f).coerceAtLeast(0f)) },
                width = 32.dp,
                height = 32.dp,
            )
            TacticalSlider(
                value = value,
                onValueChange = onValueChange,
                onValueChangeFinished = onValueChangeFinished,
                modifier = Modifier.weight(1f).semantics { contentDescription = "Volume" },
            )
            NudgeButton(
                label = "+",
                enabled = value < 1f,
                description = "Increase volume",
                onClick = { onValueChange((value + 0.05f).coerceAtMost(1f)) },
                width = 32.dp,
                height = 32.dp,
            )
        }
    }
}

@Preview(showBackground = true)
@Composable
private fun TimerSetupScreenPreview() {
    RandomTimerTheme {
        TimerSetupScreen(
            config = TimerConfig.DEFAULT,
            onConfigChange = {},
            onStartTimer = {},
            onSoundPreview = { _ -> },
            onVolumePreview = { _ -> },
            onCommandCuePreview = { _ -> },
        )
    }
}
