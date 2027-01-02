package com.iganapolsky.randomtimer.ui.navigation

import android.app.Activity
import android.content.Intent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInVertically
import androidx.compose.animation.slideOutVertically
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavHostController
import androidx.navigation.compose.NavHost
import androidx.navigation.compose.composable
import androidx.navigation.compose.currentBackStackEntryAsState
import androidx.navigation.compose.rememberNavController
import com.iganapolsky.randomtimer.analytics.AnalyticsScreens
import com.iganapolsky.randomtimer.analytics.PaywallValueFraming
import com.iganapolsky.randomtimer.billing.PaywallPlanPriceInfo
import com.iganapolsky.randomtimer.billing.ProManager
import com.iganapolsky.randomtimer.billing.ProRestoreResult
import com.iganapolsky.randomtimer.monetization.QualifiedTrainingPaywallPolicy
import com.iganapolsky.randomtimer.monetization.QualifiedTrainingPaywallStore
import com.iganapolsky.randomtimer.ui.screens.ActiveTimerScreen
import com.iganapolsky.randomtimer.ui.screens.PAYWALL_BILLING_REFRESH_DELAY_MS
import com.iganapolsky.randomtimer.ui.screens.PAYWALL_BILLING_REFRESH_MAX_ATTEMPTS
import com.iganapolsky.randomtimer.ui.screens.PaywallBillingSnapshot
import com.iganapolsky.randomtimer.ui.screens.PaywallSheet
import com.iganapolsky.randomtimer.ui.screens.TimerSetupScreen
import com.iganapolsky.randomtimer.ui.screens.isPaywallPurchaseAllowed
import com.iganapolsky.randomtimer.ui.screens.shouldContinuePaywallBillingRefresh
import com.iganapolsky.randomtimer.ui.viewmodel.TimerViewModel
import kotlin.coroutines.resume
import kotlin.coroutines.suspendCoroutine
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withTimeoutOrNull

sealed class Screen(
    val route: String,
) {
    data object Setup : Screen("setup")

    data object ActiveTimer : Screen("active_timer")
}

internal fun paywallEntryPointForFeature(feature: String): String =
    when (feature) {
        "setup_upgrade_cta" -> "setup_upgrade_cta"
        "extended_range" -> "range_gate"
        "voice_callouts" -> "voice_gate"
        "repeat_loop" -> "repeat_gate"
        "pro_sounds" -> "sound_arsenal_gate"
        QualifiedTrainingPaywallPolicy.FEATURE_GATE -> QualifiedTrainingPaywallPolicy.ENTRY_POINT
        else -> "unknown"
    }

/** Same limit as the iPhone app, so Restore can never spin forever. */
private const val RESTORE_TIMEOUT_MS = 20_000L

@Composable
fun RandomTimerNavHost(
    navController: NavHostController = rememberNavController(),
    viewModel: TimerViewModel = hiltViewModel(),
    pendingDeepLinkUri: String? = null,
) {
    val config by viewModel.config.collectAsStateWithLifecycle()
    val timerState by viewModel.timerState.collectAsStateWithLifecycle()
    val isPro by viewModel.proManager.isPro.collectAsStateWithLifecycle()
    val isElite by viewModel.proManager.isElite.collectAsStateWithLifecycle()
    val proSoundTrialActive by viewModel.proSoundTrialActive.collectAsStateWithLifecycle()
    val showRewardedAdOffer = viewModel.rewardedAdOfferVisible()
    val currentRoute =
        navController
            .currentBackStackEntryAsState()
            .value
            ?.destination
            ?.route
    val context = LocalContext.current
    val activity = context as? Activity
    val scope = rememberCoroutineScope()
    var showPaywall by remember { mutableStateOf(false) }
    var proPrice by remember { mutableStateOf("$29.99") }
    var monthlyPrice by remember { mutableStateOf("$3.99") }
    var lifetimePrice by remember { mutableStateOf(ProManager.FALLBACK_LIFETIME_PRICE) }
    var annualPriceInfo by remember { mutableStateOf<PaywallPlanPriceInfo?>(null) }
    var monthlyPriceInfo by remember { mutableStateOf<PaywallPlanPriceInfo?>(null) }
    var paywallEntryPoint by remember { mutableStateOf("unknown") }
    var paywallTrialEligibilityByProductId by remember { mutableStateOf(emptyMap<String, Boolean>()) }
    var paywallAvailableProductIds by remember { mutableStateOf(emptySet<String>()) }
    var paywallBillingCatalogProbed by remember { mutableStateOf(false) }
    var paywallBillingReady by remember { mutableStateOf(false) }
    var paywallDefaultToAnnual by remember { mutableStateOf(false) }
    var paywallValueFramingVariant by remember { mutableStateOf(PaywallValueFraming.CONTROL) }
    val qualifiedTrainingPaywallStore = remember { QualifiedTrainingPaywallStore(context) }

    suspend fun loadPaywallPrices() {
        proPrice = viewModel.proManager.getFormattedPrice(ProManager.PRO_PRODUCT_ID)
        monthlyPrice = viewModel.proManager.getFormattedMonthlyPrice()
        lifetimePrice = viewModel.proManager.getFormattedPrice(ProManager.BASE_PRODUCT_ID)
        annualPriceInfo = viewModel.proManager.getCachedPlanPriceInfo(ProManager.ELITE_PRODUCT_ID)
        monthlyPriceInfo = viewModel.proManager.getCachedPlanPriceInfo(ProManager.MONTHLY_PRODUCT_ID)
    }

    fun presentPaywallForFeature(feature: String) {
        viewModel.trackFeatureGateHit(feature)
        scope.launch {
            paywallAvailableProductIds = viewModel.proManager.availablePaywallProductIds()
            loadPaywallPrices()
            paywallBillingCatalogProbed = true
            paywallBillingReady = viewModel.proManager.isBillingClientReady()
            paywallEntryPoint = paywallEntryPointForFeature(feature)
            paywallTrialEligibilityByProductId =
                mapOf(
                    ProManager.MONTHLY_PRODUCT_ID to
                        viewModel.proManager.hasFreeTrialOffer(ProManager.MONTHLY_PRODUCT_ID),
                    ProManager.ELITE_PRODUCT_ID to
                        viewModel.proManager.hasFreeTrialOffer(ProManager.ELITE_PRODUCT_ID),
                )
            paywallDefaultToAnnual =
                suspendCoroutine { cont ->
                    viewModel.resolvePaywallDefaultAnnualExperiment { enabled ->
                        cont.resume(enabled)
                    }
                }
            paywallValueFramingVariant = viewModel.paywallValueFramingVariant()
            showPaywall = true
        }
    }

    LaunchedEffect(pendingDeepLinkUri, isPro) {
        val monetizationTarget = monetizationDeepLinkFromUri(pendingDeepLinkUri)
        if (monetizationTarget != null && !isPro) {
            presentPaywallForFeature(monetizationTarget.feature)
        }
    }

    // Auto-navigate based on timer state
    LaunchedEffect(timerState, currentRoute) {
        if (timerState != null) {
            // Timer is running - go to active timer screen
            if (currentRoute != Screen.ActiveTimer.route) {
                navController.navigate(Screen.ActiveTimer.route) {
                    launchSingleTop = true
                }
            }
        } else {
            // Timer stopped - go back to setup screen
            if (currentRoute == Screen.ActiveTimer.route) {
                val popped = navController.popBackStack(Screen.Setup.route, inclusive = false)
                if (!popped) {
                    navController.navigate(Screen.Setup.route) {
                        launchSingleTop = true
                        popUpTo(Screen.ActiveTimer.route) { inclusive = true }
                    }
                }
                // Prompt for review after timer completion (if eligible)
                activity?.let { viewModel.storeReviewManager.requestReview(it) }
            }
        }
    }

    LaunchedEffect(timerState, currentRoute, isPro, viewModel.totalSessions) {
        if (
            timerState == null &&
                currentRoute == Screen.Setup.route &&
                QualifiedTrainingPaywallPolicy.shouldPresent(
                    completedSessionCount = viewModel.totalSessions,
                    isPro = isPro,
                    alreadyPresented = qualifiedTrainingPaywallStore.hasPresented(),
                )
        ) {
            viewModel.trackQualifiedTrainingPaywallEligible(viewModel.totalSessions)
            qualifiedTrainingPaywallStore.markPresented()
            presentPaywallForFeature(QualifiedTrainingPaywallPolicy.FEATURE_GATE)
        }
    }

    NavHost(
        navController = navController,
        startDestination = Screen.Setup.route,
    ) {
        composable(
            Screen.Setup.route,
            enterTransition = { fadeIn(animationSpec = tween(300)) },
            exitTransition = {
                fadeOut(animationSpec = tween(300)) +
                    slideOutVertically(animationSpec = tween(300)) { it / 4 }
            },
            popEnterTransition = { fadeIn(animationSpec = tween(300)) },
            popExitTransition = { fadeOut(animationSpec = tween(300)) },
        ) {
            LaunchedEffect(Unit) {
                viewModel.trackScreen(AnalyticsScreens.TIMER_SETUP)
            }
            val setupEnterTimeMs = remember { System.currentTimeMillis() }
            DisposableEffect(Unit) {
                onDispose {
                    val dwellSeconds = (System.currentTimeMillis() - setupEnterTimeMs) / 1000.0
                    viewModel.trackScreenDwellTime("timer_setup", dwellSeconds)
                }
            }
            TimerSetupScreen(
                config = config,
                onConfigChange = viewModel::updateConfig,
                onStartTimer = viewModel::startTimer,
                onSoundPreview = viewModel::previewSound,
                onVolumePreview = viewModel::previewVolume,
                onCommandCuePreview = viewModel::previewCommandCue,
                totalSessions = viewModel.totalSessions,
                currentStreak = viewModel.currentStreak,
                isPro = isPro,
                isElite = isElite,
                proSoundTrialActive = proSoundTrialActive,
                showRewardedAdOffer = showRewardedAdOffer,
                onWatchRewardedAd = viewModel::requestRewardedProSoundUnlock,
                onUpgradeTap = { feature ->
                    presentPaywallForFeature(feature)
                },
                onVoiceGenderSelected = { gender ->
                    viewModel.trackVoiceGenderSelected(gender)
                },
                onSecretUnlock = {
                    viewModel.proManager.forcePro()
                },
            )
        }

        composable(
            Screen.ActiveTimer.route,
            enterTransition = {
                fadeIn(animationSpec = tween(300)) +
                    slideInVertically(animationSpec = tween(300)) { it / 4 }
            },
            exitTransition = { fadeOut(animationSpec = tween(300)) },
            popEnterTransition = { fadeIn(animationSpec = tween(300)) },
            popExitTransition = {
                fadeOut(animationSpec = tween(300)) +
                    slideOutVertically(animationSpec = tween(300)) { it / 4 }
            },
        ) {
            LaunchedEffect(Unit) {
                viewModel.trackScreen(AnalyticsScreens.ACTIVE_TIMER)
            }
            val state = timerState
            if (state == null) {
                LaunchedEffect(Unit) {
                    val popped = navController.popBackStack(Screen.Setup.route, inclusive = false)
                    if (!popped) {
                        navController.navigate(Screen.Setup.route) {
                            launchSingleTop = true
                            popUpTo(Screen.ActiveTimer.route) { inclusive = true }
                        }
                    }
                }
            } else {
                ActiveTimerScreen(
                    state = state,
                    isPro = isPro,
                    onStop = {
                        viewModel.cancelTimer()
                    },
                    onDismissAlarm = {
                        viewModel.dismissAlarm()
                    },
                    onPause = viewModel::pauseTimer,
                    onResume = viewModel::resumeTimer,
                    onReset = {
                        viewModel.resetTimer()
                    },
                    onLoopToggle = viewModel::updateLoopSetting,
                    onVoiceToggle = viewModel::updateVoiceSetting,
                    onSilence = viewModel::silenceAlarm,
                    totalSessions = viewModel.totalSessions,
                    currentStreak = viewModel.currentStreak,
                    onShareDrill = { shareMessage ->
                        val sendIntent =
                            Intent(Intent.ACTION_SEND).apply {
                                type = "text/plain"
                                putExtra(Intent.EXTRA_TEXT, shareMessage)
                            }
                        context.startActivity(Intent.createChooser(sendIntent, "Share Drill"))
                    },
                )
            }
        }
    }

    LaunchedEffect(showPaywall, paywallEntryPoint, paywallDefaultToAnnual) {
        if (showPaywall) {
            viewModel.trackPaywallViewed(paywallEntryPoint, paywallDefaultToAnnual)
        }
    }

    LaunchedEffect(showPaywall) {
        if (!showPaywall) return@LaunchedEffect
        repeat(PAYWALL_BILLING_REFRESH_MAX_ATTEMPTS) { attempt ->
            paywallAvailableProductIds = viewModel.proManager.availablePaywallProductIds()
            loadPaywallPrices()
            paywallBillingReady = viewModel.proManager.isBillingClientReady()
            paywallBillingCatalogProbed = true
            val snapshot =
                PaywallBillingSnapshot(
                    catalogProbed = paywallBillingCatalogProbed,
                    billingReady = paywallBillingReady,
                    availableProductIds = paywallAvailableProductIds,
                )
            if (!shouldContinuePaywallBillingRefresh(snapshot, attempt)) {
                return@LaunchedEffect
            }
            delay(PAYWALL_BILLING_REFRESH_DELAY_MS)
        }
    }

    LaunchedEffect(showPaywall, isPro) {
        if (showPaywall && isPro) {
            showPaywall = false
        }
    }

    if (showPaywall) {
        var isRestoring by remember { mutableStateOf(false) }
        var restoreProblem by remember { mutableStateOf<ProRestoreResult?>(null) }
        PaywallSheet(
            entryPoint = paywallEntryPoint,
            proPrice = proPrice,
            monthlyPrice = monthlyPrice,
            lifetimePrice = lifetimePrice,
            defaultToAnnualPlan = paywallDefaultToAnnual,
            valueFramingVariant = paywallValueFramingVariant,
            trialEligibilityByProductId = paywallTrialEligibilityByProductId,
            availableProductIds = paywallAvailableProductIds,
            billingCatalogProbed = paywallBillingCatalogProbed,
            billingReady = paywallBillingReady,
            annualPriceInfo = annualPriceInfo,
            monthlyPriceInfo = monthlyPriceInfo,
            onPreviewVoice = { viewModel.previewCommandCue(config.voiceGender) },
            onRetryLoadPlans = {
                scope.launch {
                    paywallBillingCatalogProbed = false
                    paywallAvailableProductIds = viewModel.proManager.availablePaywallProductIds()
                    loadPaywallPrices()
                    paywallBillingReady = viewModel.proManager.isBillingClientReady()
                    paywallBillingCatalogProbed = true
                }
            },
            onPlanSelected = { plan, productId, selectionSource ->
                viewModel.trackPaywallOfferSelected(
                    entryPoint = paywallEntryPoint,
                    productId = productId,
                    plan = plan,
                    selectionSource = selectionSource,
                )
            },
            onPurchase = { productID ->
                scope.launch {
                    paywallAvailableProductIds =
                        viewModel.proManager.availablePaywallProductIds(forPurchaseLaunch = true)
                    paywallBillingReady = viewModel.proManager.isBillingClientReady()
                    if (
                        !isPaywallPurchaseAllowed(
                            billingCatalogProbed = paywallBillingCatalogProbed,
                            billingReady = paywallBillingReady,
                            availableProductIds = paywallAvailableProductIds,
                            selectedProductId = productID,
                        )
                    ) {
                        android.widget.Toast
                            .makeText(
                                activity ?: return@launch,
                                "Purchase unavailable. Please try again later.",
                                android.widget.Toast.LENGTH_LONG,
                            ).show()
                        return@launch
                    }
                    val launched =
                        activity?.let {
                            viewModel.proManager.launchPurchase(it, productID, paywallEntryPoint)
                        } ?: false
                    if (!launched) {
                        paywallAvailableProductIds =
                            viewModel.proManager.availablePaywallProductIds(forPurchaseLaunch = true)
                        paywallBillingReady = viewModel.proManager.isBillingClientReady()
                        android.widget.Toast
                            .makeText(
                                activity ?: return@launch,
                                "Purchase unavailable. Please try again later.",
                                android.widget.Toast.LENGTH_LONG,
                            ).show()
                    }
                }
            },
            onDebugUnlock = {
                if (viewModel.proManager.unlockProForDebug(paywallEntryPoint)) {
                    showPaywall = false
                }
            },
            onRestore = {
                scope.launch {
                    isRestoring = true
                    val result =
                        withTimeoutOrNull(RESTORE_TIMEOUT_MS) {
                            viewModel.proManager.restorePurchasesFromPaywall(paywallEntryPoint)
                        } ?: ProRestoreResult.FAILED
                    isRestoring = false
                    if (result == ProRestoreResult.RESTORED) {
                        showPaywall = false
                    } else {
                        restoreProblem = result
                    }
                }
            },
            isRestoring = isRestoring,
            restoreProblem = restoreProblem,
            onRestoreProblemSeen = { restoreProblem = null },
            onDismiss = {
                viewModel.trackPaywallDismissed(paywallEntryPoint)
                showPaywall = false
            },
        )
    }
}
