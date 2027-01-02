package com.iganapolsky.randomtimer.ui.screens

import com.iganapolsky.randomtimer.billing.ProManager
import java.util.Locale
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class PaywallSheetTest {
    @Test
    fun `hidden unlock hold duration is eight seconds`() {
        assertEquals(8_000L, HIDDEN_UNLOCK_HOLD_DURATION_MS)
    }

    @Test
    fun `paywall copy focuses on training outcomes`() {
        assertEquals("React Faster. Train Harder. Stay Unpredictable.", PAYWALL_HEADLINE)
        assertEquals(
            "Pro turns every session into live pressure — longer random windows, combat callouts, and member-only sounds.",
            PAYWALL_SUBHEADLINE,
        )
        assertEquals("Pay once. Keep Pro for good.", PAYWALL_LIFETIME_HOOK)
        assertEquals(
            listOf(
                "Full-length 60-minute random windows",
                "Combat + MMA callouts with live time checks",
                "Member-only sound arsenal — bells, horns, sirens",
                "Round-capped loops for pads, sparring, circuits",
                "Effortless setup — train, don't tinker",
            ),
            PAYWALL_FEATURE_ROWS,
        )
    }

    @Test
    fun `paywall feature context explains selected gate value`() {
        val setupContext = paywallFeatureContext("setup_upgrade_cta")
        assertEquals("You tapped Unlock Pro", setupContext.eyebrow)

        val rangeContext = paywallFeatureContext("range_gate")
        assertEquals("You tapped 60-minute random windows", rangeContext.eyebrow)
        assertEquals(
            "Pro removes the 5-minute cap so long rounds, circuits, and stress drills can run on your timing.",
            rangeContext.valueCopy,
        )

        val qualifiedContext = paywallFeatureContext("qualified_training_gate")
        assertEquals("Three sessions logged", qualifiedContext.eyebrow)

        val unknownContext = paywallFeatureContext("unknown")
        assertEquals("Pro Tactical", unknownContext.eyebrow)
    }

    @Test
    fun `price label normalizes to yearly pricing`() {
        assertEquals("$29.99/year", normalizedPriceLabel("$29.99"))
        assertEquals("$29.99/yr", normalizedPriceLabel("$29.99/yr"))
    }

    @Test
    fun `stripPriceSuffix removes trailing slash unit`() {
        assertEquals("$3.99", stripPriceSuffix("$3.99/mo"))
        assertEquals("$3.99", stripPriceSuffix("$3.99/month"))
        assertEquals("$29.99", stripPriceSuffix("$29.99/yr"))
        assertEquals("$29.99", stripPriceSuffix("$29.99/year"))
        assertEquals("$29.99", stripPriceSuffix("$29.99"))
    }

    @Test
    fun `subscription plan selection enum has monthly annual and lifetime variants`() {
        val monthly = SubscriptionPlanSelection.MONTHLY
        val annual = SubscriptionPlanSelection.ANNUAL
        val lifetime = SubscriptionPlanSelection.LIFETIME
        assertEquals(SubscriptionPlanSelection.MONTHLY, monthly)
        assertEquals(SubscriptionPlanSelection.ANNUAL, annual)
        assertEquals(SubscriptionPlanSelection.LIFETIME, lifetime)
        assertEquals("monthly", planNameForSelection(monthly))
        assertEquals("annual", planNameForSelection(annual))
        assertEquals("lifetime", planNameForSelection(lifetime))
        assertEquals(ProManager.BASE_PRODUCT_ID, productIdForPlan(lifetime))
    }

    @Test
    fun `cta label uses trial eligibility for the selected product only`() {
        val trialEligibility =
            mapOf(
                ProManager.MONTHLY_PRODUCT_ID to false,
                ProManager.ELITE_PRODUCT_ID to true,
            )

        assertEquals(
            "Start Monthly \u2022 $3.99/mo",
            ctaLabelForPlan(
                selectedPlan = SubscriptionPlanSelection.MONTHLY,
                proPrice = "$29.99",
                monthlyPrice = "$3.99",
                lifetimePrice = "$59.99",
                trialEligibilityByProductId = trialEligibility,
            ),
        )
        assertEquals(
            "Start 7-Day Free Trial",
            ctaLabelForPlan(
                selectedPlan = SubscriptionPlanSelection.ANNUAL,
                proPrice = "$29.99",
                monthlyPrice = "$3.99",
                lifetimePrice = "$59.99",
                trialEligibilityByProductId = trialEligibility,
            ),
        )
        assertEquals(
            "Unlock Lifetime \u2022 $59.99",
            ctaLabelForPlan(
                selectedPlan = SubscriptionPlanSelection.LIFETIME,
                proPrice = "$29.99",
                monthlyPrice = "$3.99",
                lifetimePrice = "$59.99",
                trialEligibilityByProductId = trialEligibility,
            ),
        )
    }

    @Test
    fun `paywall defaults to lifetime unless the experiment forces annual`() {
        assertEquals(SubscriptionPlanSelection.LIFETIME, initialPlanSelection(defaultToAnnualPlan = false))
        assertEquals(SubscriptionPlanSelection.ANNUAL, initialPlanSelection(defaultToAnnualPlan = true))
    }

    @Test
    fun `paywall terms describe the selected plan only`() {
        assertEquals(
            "One payment of £59.99. No subscription, nothing renews.",
            paywallTerms(SubscriptionPlanSelection.LIFETIME, "£59.99", hasFreeTrial = false),
        )
        assertEquals(
            "£29.99 a year. Renews every year until you cancel. Cancel anytime.",
            paywallTerms(SubscriptionPlanSelection.ANNUAL, "£29.99/yr", hasFreeTrial = false),
        )
        assertEquals(
            "7 days free, then £29.99 a year. Renews every year until you cancel. Cancel anytime.",
            paywallTerms(SubscriptionPlanSelection.ANNUAL, "£29.99", hasFreeTrial = true),
        )
        assertEquals(
            "£3.99 a month. Renews every month until you cancel. Cancel anytime.",
            paywallTerms(SubscriptionPlanSelection.MONTHLY, "£3.99/mo", hasFreeTrial = false),
        )
    }

    @Test
    fun `purchase area says when plans are loading or unavailable`() {
        assertEquals("Loading plans…", purchaseButtonLabel(false, false, "Buy"))
        assertEquals("Purchases unavailable", purchaseButtonLabel(true, false, "Buy"))
        assertEquals("Buy", purchaseButtonLabel(true, true, "Buy"))
        assertEquals("Loading subscription options from Google Play…", purchaseNote(false, false, "Terms"))
        assertEquals("Terms", purchaseNote(true, true, "Terms"))
    }

    @Test
    fun `high intent gates hide top dismiss link`() {
        assertEquals(false, shouldShowTopPaywallDismiss("voice_gate"))
        assertEquals(false, shouldShowTopPaywallDismiss("repeat_gate"))
        assertEquals(false, shouldShowTopPaywallDismiss("qualified_training_gate"))
        assertEquals(true, shouldShowTopPaywallDismiss("unknown"))
        assertEquals(true, shouldShowTopPaywallDismiss("setup_upgrade_cta"))
    }

    @Test
    fun `known billing catalog hides unavailable paywall plans`() {
        val availableProductIds =
            setOf(
                ProManager.BASE_PRODUCT_ID,
                ProManager.ELITE_PRODUCT_ID,
            )

        assertEquals(
            true,
            shouldShowPaywallPlan(
                SubscriptionPlanSelection.LIFETIME,
                availableProductIds,
                billingCatalogProbed = true,
            ),
        )
        assertEquals(
            true,
            shouldShowPaywallPlan(
                SubscriptionPlanSelection.ANNUAL,
                availableProductIds,
                billingCatalogProbed = true,
            ),
        )
        assertEquals(
            false,
            shouldShowPaywallPlan(
                SubscriptionPlanSelection.MONTHLY,
                availableProductIds,
                billingCatalogProbed = true,
            ),
        )
    }

    @Test
    fun `unprobed billing catalog hides paywall plans`() {
        assertEquals(
            false,
            shouldShowPaywallPlan(SubscriptionPlanSelection.LIFETIME, emptySet(), billingCatalogProbed = false),
        )
        assertEquals(
            false,
            shouldShowPaywallPlan(SubscriptionPlanSelection.ANNUAL, emptySet(), billingCatalogProbed = false),
        )
        assertEquals(
            false,
            shouldShowPaywallPlan(SubscriptionPlanSelection.MONTHLY, emptySet(), billingCatalogProbed = false),
        )
    }

    @Test
    fun `probed empty billing catalog hides paywall plans`() {
        assertEquals(
            false,
            shouldShowPaywallPlan(SubscriptionPlanSelection.MONTHLY, emptySet(), billingCatalogProbed = true),
        )
        assertEquals(false, hasPurchasablePaywallPlan(emptySet(), billingCatalogProbed = true))
        assertEquals(
            false,
            hasPurchasablePaywallPlan(
                setOf(ProManager.ELITE_PRODUCT_ID),
                billingCatalogProbed = true,
                billingReady = false,
            ),
        )
    }

    @Test
    fun `initial plan selection prefers first purchasable plan when default is missing`() {
        val available =
            setOf(
                ProManager.ELITE_PRODUCT_ID,
            )
        assertEquals(
            SubscriptionPlanSelection.ANNUAL,
            initialPlanSelection(
                defaultToAnnualPlan = false,
                availableProductIds = available,
                billingCatalogProbed = true,
            ),
        )
    }

    @Test
    fun `annual savings percent and monthly equivalent match storefront currency`() {
        assertEquals(37, paywallAnnualSavingsPercent(29_990_000L, 3_990_000L))
        assertNull(paywallAnnualSavingsPercent(60_000_000L, 3_990_000L))
        assertNull(paywallAnnualSavingsPercent(0L, 3_990_000L))

        val usd = paywallAnnualMonthlyEquivalent(29_990_000L, "USD", Locale.US)
        assertEquals("About $2.50/month", usd)

        val eur = paywallAnnualMonthlyEquivalent(30_000_000L, "EUR", Locale.FRANCE)
        assertTrue(eur != null && eur.contains("2,50") && eur.contains("€"))

        assertNull(paywallAnnualMonthlyEquivalent(1_000_000L, "JPY", Locale.JAPAN))
        assertNull(paywallAnnualMonthlyEquivalent(0L, "USD", Locale.US))
        assertNull(paywallAnnualMonthlyEquivalent(29_990_000L, "INVALID", Locale.US))
    }
}
