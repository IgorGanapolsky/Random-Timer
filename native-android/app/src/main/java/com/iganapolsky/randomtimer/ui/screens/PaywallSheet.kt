package com.iganapolsky.randomtimer.ui.screens

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.gestures.awaitEachGesture
import androidx.compose.foundation.gestures.awaitFirstDown
import androidx.compose.foundation.gestures.waitForUpOrCancellation
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.GraphicEq
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.input.pointer.changedToUp
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import com.iganapolsky.randomtimer.analytics.PaywallValueFraming
import com.iganapolsky.randomtimer.billing.PaywallPlanPriceInfo
import com.iganapolsky.randomtimer.billing.ProManager
import com.iganapolsky.randomtimer.billing.ProRestoreResult
import com.iganapolsky.randomtimer.ui.components.LegalLinks
import com.iganapolsky.randomtimer.ui.components.PrimaryButton
import com.iganapolsky.randomtimer.ui.theme.TimerColors
import java.math.BigDecimal
import java.math.RoundingMode
import java.text.NumberFormat
import java.util.Currency
import java.util.Locale
import kotlin.math.roundToInt
import kotlinx.coroutines.withTimeoutOrNull

internal const val HIDDEN_UNLOCK_HOLD_DURATION_MS = 8_000L
internal const val PAYWALL_HEADLINE = "React Faster. Train Harder. Stay Unpredictable."
internal const val PAYWALL_SUBHEADLINE =
    "Pro turns every session into live pressure — longer random windows, combat callouts, and member-only sounds."
internal const val PAYWALL_LIFETIME_HOOK = "Pay once. Keep Pro for good."
internal const val PAYWALL_HEADLINE_OUTCOMES_FIRST = "Stress Less About Timing. Focus On The Fight."
internal const val PAYWALL_SUBHEADLINE_OUTCOMES_FIRST =
    "Longer random windows, combat callouts, and full-spectrum sounds — built so every rep feels closer to live pressure."
internal val PAYWALL_FEATURE_ROWS =
    listOf(
        "Full-length 60-minute random windows",
        "Combat + MMA callouts with live time checks",
        "Member-only sound arsenal — bells, horns, sirens",
        "Round-capped loops for pads, sparring, circuits",
        "Effortless setup — train, don't tinker",
    )

internal data class PaywallFeatureContext(
    val eyebrow: String,
    val valueCopy: String,
)

/** Gates with strong purchase intent: these emit the initial offer_select on open. */
internal val HIGH_INTENT_ENTRY_POINTS: Set<String> =
    setOf(
        "qualified_training_gate",
        "voice_gate",
        "range_gate",
        "sound_arsenal_gate",
        "repeat_gate",
    )

/** High-intent gates keep dismiss in the sticky footer only so users see value + CTA first. */
internal fun shouldShowTopPaywallDismiss(entryPoint: String): Boolean =
    entryPoint !in HIGH_INTENT_ENTRY_POINTS

internal fun paywallFeatureContext(entryPoint: String): PaywallFeatureContext =
    when (entryPoint) {
        "setup_upgrade_cta" ->
            PaywallFeatureContext(
                eyebrow = "You tapped Unlock Pro",
                valueCopy = "Pro turns the setup screen into a full training console: longer random windows, live callouts, round caps, and the full sound arsenal.",
            )
        "range_gate" ->
            PaywallFeatureContext(
                eyebrow = "You tapped 60-minute random windows",
                valueCopy = "Pro removes the 5-minute cap so long rounds, circuits, and stress drills can run on your timing.",
            )
        "voice_gate" ->
            PaywallFeatureContext(
                eyebrow = "You tapped voice callouts",
                valueCopy = "Pro adds time checks plus combat, MMA, and conditioning cues without revealing the random timer.",
            )
        "repeat_gate" ->
            PaywallFeatureContext(
                eyebrow = "You tapped round control",
                valueCopy = "Pro lets you cap loops from 1-100 rounds instead of guessing when a training block should end.",
            )
        "sound_arsenal_gate" ->
            PaywallFeatureContext(
                eyebrow = "You tapped the sound arsenal",
                valueCopy = "Pro lets you equip the full alarm arsenal instead of only previewing locked sounds.",
            )
        "qualified_training_gate" ->
            PaywallFeatureContext(
                eyebrow = "Three sessions logged",
                valueCopy = "You are training like a serious athlete. Pro unlocks longer random windows, combat callouts, round caps, and the full sound arsenal for your next block.",
            )
        else ->
            PaywallFeatureContext(
                eyebrow = "Pro Tactical",
                valueCopy = "Unlock longer random windows, combat callouts, round caps, and the full sound arsenal.",
            )
    }

/** Computes whole-percentage savings of the annual plan compared to 12 monthly payments. */
internal fun paywallAnnualSavingsPercent(
    annualPriceMicros: Long,
    monthlyPriceMicros: Long,
): Int? {
    if (annualPriceMicros <= 0L || monthlyPriceMicros <= 0L) return null
    val twelveMonths = monthlyPriceMicros * 12L
    if (annualPriceMicros >= twelveMonths) return null
    val ratio = (twelveMonths - annualPriceMicros).toDouble() / twelveMonths.toDouble()
    val pct = (ratio * 100.0).roundToInt()
    return pct.takeIf { it > 0 }
}

/** Formats the storefront-locale monthly equivalent of an annual plan, omitting values that round to zero. */
internal fun paywallAnnualMonthlyEquivalent(
    annualPriceMicros: Long,
    currencyCode: String,
    locale: Locale = Locale.getDefault(),
): String? {
    if (annualPriceMicros <= 0L || currencyCode.isBlank()) return null
    val currency =
        try {
            Currency.getInstance(currencyCode)
        } catch (_: IllegalArgumentException) {
            return null
        }
    val formatter =
        NumberFormat.getCurrencyInstance(locale).apply {
            this.currency = currency
        }
    val perMonth =
        BigDecimal
            .valueOf(annualPriceMicros)
            .divide(BigDecimal.valueOf(12_000_000L), 6, RoundingMode.HALF_UP)
    val formatted = formatter.format(perMonth)
    if (formatted == formatter.format(BigDecimal.ZERO)) {
        return null
    }
    return "About $formatted/month"
}

/** Identifies which subscription plan the user has selected on the paywall. */
internal enum class SubscriptionPlanSelection {
    MONTHLY,
    ANNUAL,
    LIFETIME,
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun PaywallSheet(
    entryPoint: String = "unknown",
    proPrice: String,
    monthlyPrice: String = "$3.99",
    lifetimePrice: String = ProManager.FALLBACK_LIFETIME_PRICE,
    defaultToAnnualPlan: Boolean = false,
    valueFramingVariant: String = PaywallValueFraming.CONTROL,
    trialEligibilityByProductId: Map<String, Boolean> = emptyMap(),
    availableProductIds: Set<String> = emptySet(),
    billingCatalogProbed: Boolean = false,
    billingReady: Boolean = true,
    annualPriceInfo: PaywallPlanPriceInfo? = null,
    monthlyPriceInfo: PaywallPlanPriceInfo? = null,
    onPreviewVoice: (() -> Unit)? = null,
    onRetryLoadPlans: (() -> Unit)? = null,
    onPurchase: (String) -> Unit,
    onPlanSelected: (plan: String, productId: String, selectionSource: String) -> Unit = { _, _, _ -> },
    onRestore: () -> Unit,
    onDismiss: () -> Unit,
    onDebugUnlock: (() -> Unit)? = null,
    isRestoring: Boolean = false,
    restoreProblem: ProRestoreResult? = null,
    onRestoreProblemSeen: () -> Unit = {},
) {
    val haptic = LocalHapticFeedback.current
    val initialSelection =
        initialPlanSelection(
            defaultToAnnualPlan = defaultToAnnualPlan,
            availableProductIds = availableProductIds,
            billingCatalogProbed = billingCatalogProbed,
        )
    var selectedPlan by remember(entryPoint, defaultToAnnualPlan, availableProductIds, billingCatalogProbed) {
        mutableStateOf(initialSelection)
    }
    LaunchedEffect(availableProductIds, billingCatalogProbed, selectedPlan) {
        if (!shouldShowPaywallPlan(selectedPlan, availableProductIds, billingCatalogProbed)) {
            selectedPlan = fallbackPaywallPlan(availableProductIds, billingCatalogProbed)
        }
    }
    val hasPurchasablePlan =
        hasPurchasablePaywallPlan(availableProductIds, billingCatalogProbed, billingReady)
    var initialOfferSelectTracked by remember(entryPoint) { mutableStateOf(false) }
    LaunchedEffect(entryPoint, billingCatalogProbed, hasPurchasablePlan, selectedPlan) {
        if (
            !initialOfferSelectTracked &&
                entryPoint in HIGH_INTENT_ENTRY_POINTS &&
                hasPurchasablePlan
        ) {
            initialOfferSelectTracked = true
            onPlanSelected(
                planNameForSelection(selectedPlan),
                productIdForPlan(selectedPlan),
                "paywall_open",
            )
        }
    }
    val featureContext = paywallFeatureContext(entryPoint)
    val headline =
        if (valueFramingVariant == PaywallValueFraming.OUTCOMES_FIRST) {
            PAYWALL_HEADLINE_OUTCOMES_FIRST
        } else {
            PAYWALL_HEADLINE
        }
    val subheadline =
        if (valueFramingVariant == PaywallValueFraming.OUTCOMES_FIRST) {
            PAYWALL_SUBHEADLINE_OUTCOMES_FIRST
        } else {
            PAYWALL_SUBHEADLINE
        }
    val purchaseProductId = productIdForPlan(selectedPlan)
    val annualMonthlyEquivalent =
        annualPriceInfo?.let { info ->
            paywallAnnualMonthlyEquivalent(
                annualPriceMicros = info.priceAmountMicros,
                currencyCode = info.currencyCode,
            )
        }
    val annualBadgeLabel =
        when {
            trialEligibilityByProductId[ProManager.ELITE_PRODUCT_ID] == true -> "7 DAYS FREE"
            annualPriceInfo != null &&
                monthlyPriceInfo != null &&
                annualPriceInfo.currencyCode == monthlyPriceInfo.currencyCode ->
                paywallAnnualSavingsPercent(
                    annualPriceMicros = annualPriceInfo.priceAmountMicros,
                    monthlyPriceMicros = monthlyPriceInfo.priceAmountMicros,
                )?.let { "SAVE $it%" }
            else -> null
        }
    val ctaLabel =
        ctaLabelForPlan(
            selectedPlan = selectedPlan,
            proPrice = proPrice,
            monthlyPrice = monthlyPrice,
            lifetimePrice = lifetimePrice,
            trialEligibilityByProductId = trialEligibilityByProductId,
        )
    val termsText =
        paywallTerms(
            plan = selectedPlan,
            price =
                when (selectedPlan) {
                    SubscriptionPlanSelection.MONTHLY -> monthlyPrice
                    SubscriptionPlanSelection.ANNUAL -> proPrice
                    SubscriptionPlanSelection.LIFETIME -> lifetimePrice
                },
            hasFreeTrial = trialEligibilityByProductId[purchaseProductId] == true,
        )

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = TimerColors.BackgroundDark,
    ) {
        val scrollState = rememberScrollState()
        Scaffold(
            containerColor = TimerColors.BackgroundDark,
            contentColor = TimerColors.TextPrimary,
            bottomBar = {
                Column(
                    modifier =
                        Modifier
                            .fillMaxWidth()
                            .navigationBarsPadding()
                            .padding(horizontal = 24.dp, vertical = 10.dp),
                    horizontalAlignment = Alignment.CenterHorizontally,
                ) {
                    HorizontalDivider(color = TimerColors.TextSecondary.copy(alpha = 0.28f))
                    Spacer(modifier = Modifier.height(12.dp))
                    if (isRestoring || restoreProblem != null) {
                        RestoreStatus(problem = restoreProblem, onSeen = onRestoreProblemSeen)
                    } else {
                        Text(
                            text = purchaseNote(billingCatalogProbed, hasPurchasablePlan, termsText),
                            style = MaterialTheme.typography.bodySmall,
                            color = TimerColors.TextSecondary,
                            textAlign = TextAlign.Center,
                            modifier = Modifier.padding(bottom = 12.dp),
                        )
                        PrimaryButton(
                            text = purchaseButtonLabel(billingCatalogProbed, hasPurchasablePlan, ctaLabel),
                            onClick = {
                                if (
                                    !isPaywallPurchaseAllowed(
                                        billingCatalogProbed = billingCatalogProbed,
                                        billingReady = billingReady,
                                        availableProductIds = availableProductIds,
                                        selectedProductId = purchaseProductId,
                                    )
                                ) {
                                    return@PrimaryButton
                                }
                                onPlanSelected(planNameForSelection(selectedPlan), purchaseProductId, "primary_cta")
                                onPurchase(purchaseProductId)
                            },
                            enabled = hasPurchasablePlan,
                            modifier =
                                Modifier
                                    .fillMaxWidth()
                                    .border(
                                        width = 2.5.dp,
                                        color = Color.White.copy(alpha = 0.95f),
                                        shape = RoundedCornerShape(16.dp),
                                    ),
                        )
                        Spacer(modifier = Modifier.height(10.dp))
                        if (billingCatalogProbed && !hasPurchasablePlan && onRetryLoadPlans != null) {
                            Text(
                                text = "Retry loading plans",
                                style = MaterialTheme.typography.labelLarge,
                                fontWeight = FontWeight.Bold,
                                color = TimerColors.AccentText,
                                modifier =
                                    Modifier
                                        .testTag("paywall_retry_plans")
                                        .clickable(onClick = onRetryLoadPlans)
                                        .padding(vertical = 4.dp),
                                textAlign = TextAlign.Center,
                            )
                            Spacer(modifier = Modifier.height(6.dp))
                        }
                        Text(
                            text = "Restore purchase",
                            style = MaterialTheme.typography.labelMedium,
                            color = TimerColors.TextSecondary,
                            modifier = Modifier.clickable(onClick = onRestore),
                            textAlign = TextAlign.Center,
                        )
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = "Not now",
                        style = MaterialTheme.typography.labelMedium,
                        color = TimerColors.TextSecondary,
                        modifier = Modifier.clickable(onClick = onDismiss),
                        textAlign = TextAlign.Center,
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    LegalLinks()
                }
            },
        ) { innerPadding ->
            Column(
                modifier =
                    Modifier
                        .fillMaxWidth()
                        .padding(innerPadding)
                        .verticalScroll(scrollState)
                        .padding(horizontal = 24.dp, vertical = 16.dp)
                        .padding(bottom = 12.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                if (shouldShowTopPaywallDismiss(entryPoint)) {
                    Text(
                        text = "Not now",
                        style = MaterialTheme.typography.labelMedium,
                        color = TimerColors.TextSecondary,
                        modifier =
                            Modifier
                                .align(Alignment.Start)
                                .clickable(onClick = onDismiss),
                    )

                    Spacer(modifier = Modifier.height(16.dp))
                }

                Surface(
                    shape = CircleShape,
                    color = TimerColors.AccentPrimary.copy(alpha = 0.12f),
                ) {
                    Text(
                        text = "BOXING · MMA · BJJ · DRY-FIRE",
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = TimerColors.AccentText,
                        modifier = Modifier.padding(horizontal = 10.dp, vertical = 4.dp),
                    )
                }

                Spacer(modifier = Modifier.height(8.dp))

                Text(
                    text = headline,
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.TextPrimary,
                    textAlign = TextAlign.Center,
                    modifier =
                        Modifier.fillMaxWidth().then(
                            if (onDebugUnlock != null) {
                                Modifier.holdForHiddenUnlock(
                                    holdDurationMs = HIDDEN_UNLOCK_HOLD_DURATION_MS,
                                    haptic = haptic,
                                    onHoldComplete = onDebugUnlock,
                                )
                            } else {
                                Modifier
                            },
                        ),
                )

                Spacer(modifier = Modifier.height(6.dp))

                Text(
                    text = subheadline,
                    style = MaterialTheme.typography.bodySmall,
                    color = TimerColors.TextSecondary,
                    textAlign = TextAlign.Center,
                )
                if (hasPurchasablePlan && selectedPlan == SubscriptionPlanSelection.LIFETIME) {
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = PAYWALL_LIFETIME_HOOK,
                        style = MaterialTheme.typography.bodyMedium,
                        fontWeight = FontWeight.SemiBold,
                        color = TimerColors.AccentText,
                        textAlign = TextAlign.Center,
                    )
                }
                Spacer(modifier = Modifier.height(10.dp))
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    shape = RoundedCornerShape(14.dp),
                    colors =
                        CardDefaults.cardColors(
                            containerColor = TimerColors.AccentPrimary.copy(alpha = 0.08f),
                        ),
                    border = BorderStroke(1.dp, TimerColors.AccentPrimary.copy(alpha = 0.25f)),
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text(
                            text = featureContext.eyebrow,
                            style = MaterialTheme.typography.labelSmall,
                            fontWeight = FontWeight.Bold,
                            color = TimerColors.AccentText,
                        )
                        Spacer(modifier = Modifier.height(4.dp))
                        Text(
                            text = featureContext.valueCopy,
                            style = MaterialTheme.typography.bodySmall,
                            color = TimerColors.TextPrimary,
                        )
                    }
                }

                Spacer(modifier = Modifier.height(14.dp))

                Text(
                    text = "CHOOSE A PLAN",
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.AccentText,
                    modifier = Modifier.align(Alignment.Start),
                )

                Spacer(modifier = Modifier.height(8.dp))

                if (shouldShowPaywallPlan(SubscriptionPlanSelection.LIFETIME, availableProductIds, billingCatalogProbed)) {
                    PlanOptionCard(
                        title = "Lifetime",
                        priceLabel = "${stripPriceSuffix(lifetimePrice)} once",
                        detail = null,
                        badge = "No renewal",
                        isSelected = selectedPlan == SubscriptionPlanSelection.LIFETIME,
                        onClick = {
                            selectedPlan = SubscriptionPlanSelection.LIFETIME
                            onPlanSelected("lifetime", ProManager.BASE_PRODUCT_ID, "plan_card")
                        },
                    )

                    Spacer(modifier = Modifier.height(8.dp))
                }

                if (shouldShowPaywallPlan(SubscriptionPlanSelection.ANNUAL, availableProductIds, billingCatalogProbed)) {
                    PlanOptionCard(
                        title = "Annual",
                        priceLabel = "${stripPriceSuffix(proPrice)}/year",
                        detail = annualMonthlyEquivalent,
                        badge = annualBadgeLabel,
                        isSelected = selectedPlan == SubscriptionPlanSelection.ANNUAL,
                        onClick = {
                            selectedPlan = SubscriptionPlanSelection.ANNUAL
                            onPlanSelected("annual", ProManager.ELITE_PRODUCT_ID, "plan_card")
                        },
                    )

                    Spacer(modifier = Modifier.height(8.dp))
                }

                if (shouldShowPaywallPlan(SubscriptionPlanSelection.MONTHLY, availableProductIds, billingCatalogProbed)) {
                    PlanOptionCard(
                        title = "Monthly",
                        priceLabel = "${stripPriceSuffix(monthlyPrice)}/month",
                        detail = null,
                        badge = null,
                        isSelected = selectedPlan == SubscriptionPlanSelection.MONTHLY,
                        onClick = {
                            selectedPlan = SubscriptionPlanSelection.MONTHLY
                            onPlanSelected("monthly", ProManager.MONTHLY_PRODUCT_ID, "plan_card")
                        },
                    )
                }

                if (onPreviewVoice != null) {
                    Spacer(modifier = Modifier.height(12.dp))
                    Surface(
                        onClick = {
                            haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                            onPreviewVoice()
                        },
                        modifier = Modifier.fillMaxWidth().testTag("paywall_voice_preview_button"),
                        shape = RoundedCornerShape(14.dp),
                        color = TimerColors.GlassBackground,
                        border = BorderStroke(1.dp, TimerColors.GlassBorder),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth().padding(12.dp),
                            horizontalArrangement = Arrangement.spacedBy(10.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Icon(
                                imageVector = Icons.Filled.GraphicEq,
                                contentDescription = null,
                                tint = TimerColors.AccentText,
                                modifier = Modifier.size(22.dp),
                            )
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = "Hear a Live Pro Voice Callout",
                                    style = MaterialTheme.typography.bodySmall,
                                    fontWeight = FontWeight.SemiBold,
                                    color = TimerColors.TextPrimary,
                                )
                                Text(
                                    text = "Tap to sample real combat callouts before unlocking",
                                    style = MaterialTheme.typography.labelSmall,
                                    color = TimerColors.TextSecondary,
                                )
                            }
                            Surface(
                                shape = CircleShape,
                                color = TimerColors.AccentPrimary.copy(alpha = 0.16f),
                            ) {
                                Text(
                                    text = "TEST",
                                    style = MaterialTheme.typography.labelSmall,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = TimerColors.AccentText,
                                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                )
                            }
                        }
                    }
                }

                Spacer(modifier = Modifier.height(14.dp))

                Text(
                    text = "PRO FEATURES",
                    style = MaterialTheme.typography.labelSmall,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.AccentText,
                    modifier = Modifier.align(Alignment.Start),
                )

                Spacer(modifier = Modifier.height(8.dp))

                PAYWALL_FEATURE_ROWS.forEach { feature ->
                    ProFeatureRow(text = feature)
                }

                Spacer(modifier = Modifier.height(16.dp))
            }
        }
    }
}

internal fun productIdForPlan(plan: SubscriptionPlanSelection): String =
    when (plan) {
        SubscriptionPlanSelection.MONTHLY -> ProManager.MONTHLY_PRODUCT_ID
        SubscriptionPlanSelection.ANNUAL -> ProManager.ELITE_PRODUCT_ID
        SubscriptionPlanSelection.LIFETIME -> ProManager.BASE_PRODUCT_ID
    }

internal fun planNameForSelection(plan: SubscriptionPlanSelection): String =
    when (plan) {
        SubscriptionPlanSelection.MONTHLY -> "monthly"
        SubscriptionPlanSelection.ANNUAL -> "annual"
        SubscriptionPlanSelection.LIFETIME -> "lifetime"
    }

/** Lifetime unlocks the same Pro features as annual and never renews, so it is the plan we open on. */
internal fun initialPlanSelection(
    defaultToAnnualPlan: Boolean,
    availableProductIds: Set<String> = emptySet(),
    billingCatalogProbed: Boolean = false,
): SubscriptionPlanSelection {
    val preferred =
        if (defaultToAnnualPlan) SubscriptionPlanSelection.ANNUAL else SubscriptionPlanSelection.LIFETIME
    if (!billingCatalogProbed || availableProductIds.isEmpty()) {
        return preferred
    }
    return if (shouldShowPaywallPlan(preferred, availableProductIds, billingCatalogProbed)) {
        preferred
    } else {
        fallbackPaywallPlan(availableProductIds, billingCatalogProbed)
    }
}

internal fun shouldShowPaywallPlan(
    plan: SubscriptionPlanSelection,
    availableProductIds: Set<String>,
    billingCatalogProbed: Boolean = false,
): Boolean {
    if (!billingCatalogProbed) {
        return false
    }
    if (availableProductIds.isEmpty()) {
        return false
    }
    val knownPaywallProductIds = SubscriptionPlanSelection.entries.map(::productIdForPlan).toSet()
    if (availableProductIds.intersect(knownPaywallProductIds).isEmpty()) {
        return false
    }
    return availableProductIds.contains(productIdForPlan(plan))
}

internal fun hasPurchasablePaywallPlan(
    availableProductIds: Set<String>,
    billingCatalogProbed: Boolean,
    billingReady: Boolean = true,
): Boolean =
    billingCatalogProbed &&
        billingReady &&
        SubscriptionPlanSelection.entries.any {
            shouldShowPaywallPlan(it, availableProductIds, billingCatalogProbed)
        }

/** Gate purchase taps on a live billing connection, not only the catalog snapshot from paywall open. */
internal fun isPaywallPurchaseAllowed(
    billingCatalogProbed: Boolean,
    billingReady: Boolean,
    availableProductIds: Set<String>,
    selectedProductId: String,
): Boolean =
    billingCatalogProbed &&
        billingReady &&
        availableProductIds.contains(selectedProductId)

internal fun fallbackPaywallPlan(
    availableProductIds: Set<String>,
    billingCatalogProbed: Boolean = false,
): SubscriptionPlanSelection =
    listOf(
        SubscriptionPlanSelection.LIFETIME,
        SubscriptionPlanSelection.ANNUAL,
        SubscriptionPlanSelection.MONTHLY,
    ).firstOrNull { shouldShowPaywallPlan(it, availableProductIds, billingCatalogProbed) }
        ?: SubscriptionPlanSelection.ANNUAL

/** The line above the purchase button. */
internal fun purchaseNote(
    billingCatalogProbed: Boolean,
    hasPurchasablePlan: Boolean,
    terms: String,
): String =
    when {
        hasPurchasablePlan -> terms
        billingCatalogProbed -> "Purchases are temporarily unavailable. Please try again later."
        else -> "Loading subscription options from Google Play\u2026"
    }

internal fun purchaseButtonLabel(
    billingCatalogProbed: Boolean,
    hasPurchasablePlan: Boolean,
    ctaLabel: String,
): String =
    when {
        hasPurchasablePlan -> ctaLabel
        billingCatalogProbed -> "Purchases unavailable"
        else -> "Loading plans\u2026"
    }

/** Replaces the purchase button while Restore runs, and until its result has been read. */
@Composable
internal fun RestoreStatus(
    problem: ProRestoreResult?,
    onSeen: () -> Unit,
) {
    Column(horizontalAlignment = Alignment.CenterHorizontally) {
        if (problem == null) {
            CircularProgressIndicator(color = TimerColors.AccentText)
            Spacer(modifier = Modifier.height(12.dp))
        }
        Text(
            text = problem?.title ?: "Checking purchases\u2026",
            style = MaterialTheme.typography.titleMedium,
            fontWeight = FontWeight.SemiBold,
            color = TimerColors.TextPrimary,
            textAlign = TextAlign.Center,
            modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        )
        if (problem != null) {
            Text(
                text = problem.hint,
                style = MaterialTheme.typography.bodySmall,
                color = TimerColors.TextSecondary,
                textAlign = TextAlign.Center,
                modifier = Modifier.padding(vertical = 12.dp),
            )
            PrimaryButton(text = "OK", onClick = onSeen)
        }
    }
}

/** What the buyer agrees to for the selected plan, using the store's own price. */
internal fun paywallTerms(
    plan: SubscriptionPlanSelection,
    price: String,
    hasFreeTrial: Boolean,
): String {
    val storePrice = stripPriceSuffix(price)
    val trial = if (hasFreeTrial) "7 days free, then " else ""
    return when (plan) {
        SubscriptionPlanSelection.LIFETIME ->
            "One payment of $storePrice. No subscription, nothing renews."
        SubscriptionPlanSelection.ANNUAL ->
            "$trial$storePrice a year. Renews every year until you cancel. Cancel anytime."
        SubscriptionPlanSelection.MONTHLY ->
            "$trial$storePrice a month. Renews every month until you cancel. Cancel anytime."
    }
}

internal fun ctaLabelForPlan(
    selectedPlan: SubscriptionPlanSelection,
    proPrice: String,
    monthlyPrice: String,
    lifetimePrice: String,
    trialEligibilityByProductId: Map<String, Boolean>,
): String {
    val productId = productIdForPlan(selectedPlan)
    if (trialEligibilityByProductId[productId] == true) {
        return "Start 7-Day Free Trial"
    }
    return when (selectedPlan) {
        SubscriptionPlanSelection.MONTHLY -> "Start Monthly \u2022 ${stripPriceSuffix(monthlyPrice)}/mo"
        SubscriptionPlanSelection.ANNUAL -> "Start Annual \u2022 ${stripPriceSuffix(proPrice)}/yr"
        SubscriptionPlanSelection.LIFETIME -> "Unlock Lifetime \u2022 ${stripPriceSuffix(lifetimePrice)}"
    }
}

@Composable
private fun PlanOptionCard(
    title: String,
    priceLabel: String,
    detail: String?,
    badge: String?,
    isSelected: Boolean,
    onClick: () -> Unit,
) {
    val borderColor = if (isSelected) TimerColors.AccentPrimary else TimerColors.TextSecondary.copy(alpha = 0.3f)
    val bgColor = if (isSelected) TimerColors.AccentPrimary.copy(alpha = 0.08f) else TimerColors.BackgroundDark

    Card(
        modifier =
            Modifier
                .fillMaxWidth()
                .selectable(selected = isSelected, role = Role.RadioButton, onClick = onClick),
        shape = RoundedCornerShape(12.dp),
        border = BorderStroke(width = if (isSelected) 2.dp else 1.dp, color = borderColor),
        colors = CardDefaults.cardColors(containerColor = bgColor),
    ) {
        Row(
            modifier =
                Modifier
                    .fillMaxWidth()
                    .padding(horizontal = 16.dp, vertical = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = title,
                    style = MaterialTheme.typography.bodyMedium,
                    color = TimerColors.TextSecondary,
                )
                Text(
                    text = priceLabel,
                    style = MaterialTheme.typography.titleMedium,
                    fontWeight = FontWeight.Bold,
                    color = TimerColors.TextPrimary,
                )
                if (detail != null) {
                    Text(
                        text = detail,
                        style = MaterialTheme.typography.bodySmall,
                        color = TimerColors.TextSecondary,
                    )
                }
                if (badge != null) {
                    Text(
                        text = badge,
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = TimerColors.AccentText,
                    )
                }
            }
            RadioButton(
                selected = isSelected,
                onClick = null,
                colors =
                    RadioButtonDefaults.colors(
                        selectedColor = TimerColors.AccentText,
                        unselectedColor = TimerColors.TextSecondary,
                    ),
                modifier = Modifier.padding(start = 12.dp),
            )
        }
    }
}

/** Strips any existing /yr, /year, /mo, /month suffix so callers can append their own unit. */
internal fun stripPriceSuffix(price: String): String = price.trim().substringBefore("/")

internal fun normalizedPriceLabel(price: String): String {
    val trimmed = price.trim()
    val lowered = trimmed.lowercase()
    return if ("/yr" in lowered || "/year" in lowered) {
        trimmed
    } else {
        "$trimmed/year"
    }
}

private fun Modifier.holdForHiddenUnlock(
    holdDurationMs: Long,
    haptic: androidx.compose.ui.hapticfeedback.HapticFeedback,
    onHoldComplete: () -> Unit,
): Modifier =
    pointerInput(holdDurationMs, onHoldComplete) {
        awaitPointerEventScope {
            while (true) {
                awaitFirstDown(requireUnconsumed = false)
                val success =
                    withTimeoutOrNull(holdDurationMs) {
                        var released = false
                        while (!released) {
                            val event = awaitPointerEvent()
                            if (event.changes.any { it.changedToUp() }) {
                                released = true
                            }
                        }
                        false // Released before timeout
                    } ?: true

                if (success) {
                    haptic.performHapticFeedback(HapticFeedbackType.LongPress)
                    onHoldComplete()
                    // Wait for the final up event before allowing next hold
                    while (true) {
                        val event = awaitPointerEvent()
                        if (event.changes.any { it.changedToUp() }) break
                    }
                }
            }
        }
    }

@Composable
private fun ProFeatureRow(text: String) {
    Row(
        modifier =
            Modifier
                .fillMaxWidth()
                .padding(vertical = 6.dp),
        horizontalArrangement = Arrangement.Start,
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text(
            text = "\u2713",
            style = MaterialTheme.typography.bodyMedium,
            color = TimerColors.AccentText,
            modifier = Modifier.padding(end = 12.dp),
        )
        Text(
            text = text,
            style = MaterialTheme.typography.bodyMedium,
            color = TimerColors.TextPrimary,
        )
    }
}
