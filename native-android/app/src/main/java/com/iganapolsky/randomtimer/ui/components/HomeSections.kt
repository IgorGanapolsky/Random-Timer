package com.iganapolsky.randomtimer.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.only
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Tune
import androidx.compose.material.icons.filled.WorkspacePremium
import androidx.compose.material.icons.outlined.Timer
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.ExperimentalComposeUiApi
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.testTagsAsResourceId
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.iganapolsky.randomtimer.domain.model.DrillPreset
import com.iganapolsky.randomtimer.domain.model.TimerConfig
import com.iganapolsky.randomtimer.ui.theme.TimerColors
import kotlinx.coroutines.launch

/** Row of one-tap drills, plus a chip that opens the custom range. */
@Composable
fun DrillPresetSection(
    config: TimerConfig,
    formatSeconds: (Int) -> String,
    onPresetTap: (DrillPreset) -> Unit,
    onCustomTap: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Column(modifier = modifier.fillMaxWidth()) {
        Text(
            text = "PICK A DRILL",
            style = MaterialTheme.typography.labelMedium,
            fontWeight = FontWeight.Bold,
            color = TimerColors.AccentText,
            modifier = Modifier.semantics { heading() },
        )
        Spacer(modifier = Modifier.height(8.dp))
        Row(
            modifier = Modifier.fillMaxWidth().horizontalScroll(rememberScrollState()),
            horizontalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            for (preset in DrillPreset.entries) {
                DrillChip(
                    title = preset.title,
                    detail = "${formatSeconds(preset.minSeconds)} - ${formatSeconds(preset.maxSeconds)}",
                    selected = preset.isSelected(config),
                    onClick = { onPresetTap(preset) },
                    modifier = Modifier.testTag("preset_${preset.name.lowercase()}"),
                )
            }
            DrillChip(
                title = "Custom",
                detail = "Fine-tune",
                selected = false,
                onClick = onCustomTap,
                modifier = Modifier.testTag("open_custom_range"),
            )
        }
        DrillPreset.entries.firstOrNull { it.isSelected(config) }?.let { preset ->
            Text(
                text = preset.summary(config, formatSeconds),
                style = MaterialTheme.typography.bodySmall,
                color = TimerColors.TextSecondary,
                modifier = Modifier.padding(top = 8.dp).testTag("drill_summary"),
            )
        }
    }
}

@Composable
private fun DrillChip(
    title: String,
    detail: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    Surface(
        onClick = onClick,
        modifier = modifier.semantics { this.selected = selected },
        shape = RoundedCornerShape(14.dp),
        color = if (selected) TimerColors.AccentPrimary.copy(alpha = 0.15f) else TimerColors.GlassBackground,
        border =
            BorderStroke(
                width = if (selected) 2.dp else 1.dp,
                color = if (selected) TimerColors.AccentText else TimerColors.GlassBorder,
            ),
    ) {
        Column(
            modifier =
                Modifier
                    .defaultMinSize(minWidth = 96.dp, minHeight = 64.dp)
                    .padding(horizontal = 18.dp, vertical = 12.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Text(
                text = title,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
                color = if (selected) TimerColors.AccentText else TimerColors.TextPrimary,
            )
            Text(
                text = detail,
                style = MaterialTheme.typography.labelSmall,
                color = TimerColors.TextSecondary,
            )
        }
    }
}

/** The current random window in large type. [proBadge] is the lock shown to free users. */
@Composable
fun RangeSummaryCard(
    minText: String,
    maxText: String,
    onAdjust: () -> Unit,
    modifier: Modifier = Modifier,
    proBadge: @Composable () -> Unit = {},
) {
    GlassCard(modifier = modifier.fillMaxWidth()) {
        Column {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.SpaceBetween,
                verticalAlignment = Alignment.CenterVertically,
            ) {
                IconLabel(
                    text = "Timer Range",
                    icon = Icons.Outlined.Timer,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                )
                proBadge()
            }
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = "Each timer picks a random duration in your range \u2014 stay ready for anything.",
                style = MaterialTheme.typography.bodySmall,
                color = TimerColors.TextSecondary,
            )
            Spacer(modifier = Modifier.height(12.dp))
            Text(
                text = "$minText \u2013 $maxText",
                style = MaterialTheme.typography.headlineLarge,
                fontWeight = FontWeight.Bold,
                color = TimerColors.TextPrimary,
                modifier =
                    Modifier
                        .testTag("range_summary")
                        .semantics { contentDescription = "Random window from $minText to $maxText" },
            )
            Box(
                modifier =
                    Modifier
                        .clickable(
                            onClickLabel = "Adjust timer range",
                            role = Role.Button,
                            onClick = onAdjust,
                        ).heightIn(min = 48.dp)
                        .testTag("adjust_range"),
                contentAlignment = Alignment.CenterStart,
            ) {
                IconLabel(
                    text = "Adjust range",
                    icon = Icons.Filled.Tune,
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = TimerColors.AccentText,
                )
            }
        }
    }
}

@Composable
fun ProUpsellCard(
    onUnlock: () -> Unit,
    modifier: Modifier = Modifier,
) {
    GlassCard(modifier = modifier.fillMaxWidth()) {
        Column {
            IconLabel(
                text = "Train like a Pro",
                icon = Icons.Filled.WorkspacePremium,
                style = MaterialTheme.typography.titleMedium,
                fontWeight = FontWeight.SemiBold,
            )
            Spacer(modifier = Modifier.height(8.dp))
            Text(
                text =
                    "60-minute random windows, combat voice callouts, round caps, " +
                        "and the full sound arsenal.",
                style = MaterialTheme.typography.bodySmall,
                color = TimerColors.TextSecondary,
            )
            Spacer(modifier = Modifier.height(8.dp))
            Surface(
                onClick = onUnlock,
                modifier = Modifier.testTag("unlock_pro"),
                shape = RoundedCornerShape(10.dp),
                color = TimerColors.AccentPrimary.copy(alpha = 0.15f),
                border = BorderStroke(1.dp, TimerColors.AccentText),
            ) {
                Text(
                    text = "Unlock Pro",
                    style = MaterialTheme.typography.titleSmall,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.AccentText,
                    modifier = Modifier.padding(horizontal = 14.dp, vertical = 8.dp),
                )
            }
        }
    }
}

/** Full-height sheet with a centered title and a Done button. Back and swipe down close it too. */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalComposeUiApi::class)
@Composable
fun FullHeightSheet(
    title: String,
    onDismiss: () -> Unit,
    content: @Composable () -> Unit,
) {
    val sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    val scope = rememberCoroutineScope()

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = sheetState,
        containerColor = TimerColors.BackgroundDark,
        contentColor = TimerColors.TextPrimary,
    ) {
        Column(modifier = Modifier.fillMaxSize().semantics { testTagsAsResourceId = true }) {
            Box(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal))
                        .padding(horizontal = 8.dp),
            ) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.SemiBold,
                    textAlign = TextAlign.Center,
                    modifier = Modifier.align(Alignment.Center).semantics { heading() },
                )
                TextButton(
                    onClick = {
                        scope.launch { sheetState.hide() }.invokeOnCompletion { onDismiss() }
                    },
                    modifier = Modifier.align(Alignment.CenterEnd).testTag("sheet_done"),
                ) {
                    Text(
                        text = "Done",
                        style = MaterialTheme.typography.titleMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = TimerColors.AccentText,
                    )
                }
            }
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .weight(1f)
                        .verticalScroll(rememberScrollState())
                        .windowInsetsPadding(
                            WindowInsets.safeDrawing.only(WindowInsetsSides.Horizontal + WindowInsetsSides.Bottom),
                        )
                        .padding(horizontal = 16.dp)
                        .padding(top = 8.dp, bottom = 24.dp),
                verticalArrangement = Arrangement.spacedBy(16.dp),
            ) {
                content()
            }
        }
    }
}
