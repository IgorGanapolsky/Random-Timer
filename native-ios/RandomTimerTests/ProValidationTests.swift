import StoreKit
import XCTest
@testable import RandomTimer

final class TimerConfigProClampingTests: XCTestCase {
    @MainActor
    func testPaywallHiddenUnlockHoldDurationIsEightSeconds() {
        XCTAssertEqual(PaywallSheet.hiddenUnlockHoldDuration, 8.0, accuracy: 0.001)
    }

    func testPlanSelectionFollowsStoreAvailability() {
        let annual = ProManager.annualProductID
        let lifetime = ProManager.paywallProductID
        let monthly = ProManager.monthlyProductID
        XCTAssertEqual(resolvedPaywallPlan(.lifetime, availableProductIDs: [annual]), .annual)
        XCTAssertEqual(resolvedPaywallPlan(.annual, availableProductIDs: [monthly]), .monthly)
        XCTAssertEqual(resolvedPaywallPlan(.monthly, availableProductIDs: [annual, lifetime]), .lifetime)
        XCTAssertEqual(resolvedPaywallPlan(.annual, availableProductIDs: [annual, lifetime]), .annual)
        XCTAssertEqual(resolvedPaywallPlan(.annual, availableProductIDs: []), .annual)
        XCTAssertFalse(hasAnyPurchasablePaywallPlan(availableProductIDs: ["other"]))
    }

    func testPriceComparisonUsesStoreLocaleAndOmitsRoundedZero() {
        let euro = Decimal.FormatStyle.Currency(code: "EUR", locale: Locale(identifier: "fr_FR"))
        let yen = Decimal.FormatStyle.Currency(code: "JPY", locale: Locale(identifier: "ja_JP"))
        let detail = paywallAnnualMonthlyEquivalent(annualPrice: 30, style: euro)
        XCTAssertTrue(detail?.contains("2,50") == true)
        XCTAssertTrue(detail?.contains("€") == true)
        XCTAssertNil(paywallAnnualMonthlyEquivalent(annualPrice: 1, style: yen))
        XCTAssertNil(paywallAnnualMonthlyEquivalent(annualPrice: 0, style: euro))
    }

    func testTesterUnlockWorksInTestFlightAndNeverInTheAppStore() {
        XCTAssertTrue(ProManager.allowsTesterUnlock(environment: .sandbox, receiptName: "receipt"))
        XCTAssertFalse(ProManager.allowsTesterUnlock(environment: .production, receiptName: "receipt"))
        XCTAssertFalse(ProManager.allowsTesterUnlock(environment: .production, receiptName: "sandboxReceipt"))
        XCTAssertFalse(ProManager.allowsTesterUnlock(environment: .xcode, receiptName: "receipt"))
        XCTAssertTrue(ProManager.allowsTesterUnlock(environment: nil, receiptName: "sandboxReceipt"))
        XCTAssertFalse(ProManager.allowsTesterUnlock(environment: nil, receiptName: "receipt"))
        XCTAssertFalse(ProManager.allowsTesterUnlock(environment: nil, receiptName: nil))
    }

#if DEBUG
    @MainActor
    func testTesterUnlockSurvivesALaterStoreCheck() async {
        let defaults = UserDefaults.standard
        let saved = ["is_internal_user", "posthog_distinct_id"].map { ($0, defaults.object(forKey: $0)) }
        defer { saved.forEach { defaults.set($0.1, forKey: $0.0) } }
        let manager = ProManager(readStoreLevel: { .none })
        let unlocked = await manager.unlockProForDebug()
        XCTAssertTrue(unlocked)
        _ = await manager.restorePurchases()
        XCTAssertTrue(manager.isPro)
    }
#endif

    @MainActor
    func testPaywallCopyFocusesOnTrainingOutcomes() {
        XCTAssertEqual(PaywallSheet.headline, "React Faster. Train Harder. Stay Unpredictable.")
        XCTAssertEqual(
            PaywallSheet.subheadline,
            "Pro turns every session into live pressure — longer random windows, combat callouts, "
                + "and member-only sounds."
        )
        XCTAssertEqual(PaywallSheet.lifetimeHook, "Pay once. Keep Pro for good.")
        XCTAssertEqual(
            PaywallSheet.featureRows,
            [
                "Full-length 60-minute random windows",
                "Combat + MMA callouts with live time checks",
                "Member-only sound arsenal — bells, horns, sirens",
                "Round-capped loops for pads, sparring, circuits",
                "Effortless setup — train, don't tinker",
            ]
        )
    }

    func testPaywallExperimentVariantLabelsMatchAndroid() {
        XCTAssertEqual(PaywallExperimentVariants.label(defaultAnnual: false), "lifetime_default")
        XCTAssertEqual(PaywallExperimentVariants.label(defaultAnnual: true), "annual_default")
        XCTAssertEqual(PostHogExperimentKeys.paywallDefaultPlanAnnual, "paywall_default_plan_annual")
        XCTAssertEqual(PostHogExperimentKeys.paywallValueFraming, "paywall_value_framing")
    }

    @MainActor
    func testPaywallOutcomesFirstHeadlineMatchesAndroidExperimentCopy() {
        XCTAssertEqual(PaywallSheet.headlineOutcomesFirst, "Stress Less About Timing. Focus On The Fight.")
    }

    func testPaywallFeatureContextExplainsSelectedGateValue() {
        let setupContext = paywallFeatureContext(for: .setupUpgradeCTA)
        XCTAssertEqual(setupContext.eyebrow, "You tapped Unlock Pro")
        XCTAssertEqual(PaywallEntryPoint.setupUpgradeCTA.featureGateName, "setup_upgrade_cta")

        let rangeContext = paywallFeatureContext(for: .rangeGate)
        XCTAssertEqual(rangeContext.eyebrow, "You tapped 60-minute random windows")
        XCTAssertEqual(
            rangeContext.valueCopy,
            "Pro removes the 5-minute cap so long rounds, circuits, and stress drills can run on your timing."
        )

        let qualifiedContext = paywallFeatureContext(for: .qualifiedTrainingGate)
        XCTAssertEqual(qualifiedContext.eyebrow, "Three sessions logged")
        XCTAssertEqual(PaywallEntryPoint.qualifiedTrainingGate.featureGateName, "qualified_training_gate")

        XCTAssertEqual(paywallFeatureContext(for: .unknown).eyebrow, "Pro Tactical")
    }

    func testPaywallUsesApprovedAppStoreConnectProductId() {
        XCTAssertEqual(ProManager.paywallProductID, ProManager.baseProductID)
        XCTAssertEqual(ProManager.paywallProductID, "com.iganapolsky.randomtimer.pro")
        XCTAssertEqual(ProManager.annualProductID, ProManager.eliteProductID)
        XCTAssertEqual(ProManager.annualProductID, "com.iganapolsky.randomtimer.elite")
    }

    func testBillingProductCatalogDiagnosticsUseSharedAnalyticsNames() {
        XCTAssertEqual(AnalyticsEvents.billingProductCatalogStatus, "billing_product_catalog_status")
        XCTAssertEqual(AnalyticsProperties.status, "status")
        XCTAssertEqual(AnalyticsProperties.availableProductIds, "available_product_ids")
        XCTAssertEqual(AnalyticsProperties.missingProductIds, "missing_product_ids")
        XCTAssertEqual(AnalyticsProperties.productCount, "product_count")
    }

    func testPaywallDoesNotShowMissingMonthlyProductWhenStoreKitDoesNotReturnIt() {
        XCTAssertTrue(shouldShowPaywallPlan(.lifetime, availableProductIDs: []))
        XCTAssertTrue(shouldShowPaywallPlan(.annual, availableProductIDs: []))
        XCTAssertFalse(shouldShowPaywallPlan(.monthly, availableProductIDs: []))

        let approvedProductIDs: Set<String> = [
            ProManager.baseProductID,
            ProManager.eliteProductID,
        ]
        XCTAssertTrue(shouldShowPaywallPlan(.lifetime, availableProductIDs: approvedProductIDs))
        XCTAssertTrue(shouldShowPaywallPlan(.annual, availableProductIDs: approvedProductIDs))
        XCTAssertFalse(shouldShowPaywallPlan(.monthly, availableProductIDs: approvedProductIDs))
    }

    func testHasPurchasablePaywallPlanRequiresLoadedStoreProducts() {
        XCTAssertFalse(hasPurchasablePaywallPlan(.monthly, availableProductIDs: []))
        XCTAssertFalse(hasPurchasablePaywallPlan(.lifetime, availableProductIDs: []))

        let approvedProductIDs: Set<String> = [
            ProManager.baseProductID,
            ProManager.eliteProductID,
        ]
        XCTAssertTrue(hasPurchasablePaywallPlan(.lifetime, availableProductIDs: approvedProductIDs))
        XCTAssertTrue(hasPurchasablePaywallPlan(.annual, availableProductIDs: approvedProductIDs))
        XCTAssertFalse(hasPurchasablePaywallPlan(.monthly, availableProductIDs: approvedProductIDs))
        XCTAssertTrue(hasAnyPurchasablePaywallPlan(availableProductIDs: approvedProductIDs))
        XCTAssertFalse(hasAnyPurchasablePaywallPlan(availableProductIDs: []))
    }

    func testPaywallDefaultsToLifetimeUnlessTheExperimentForcesAnnual() {
        XCTAssertEqual(initialPaywallPlanSelection(defaultToAnnualExperiment: false), .lifetime)
        XCTAssertEqual(initialPaywallPlanSelection(defaultToAnnualExperiment: true), .annual)
    }

    @MainActor
    func testPricesFallBackToTheUSStorePricesBeforeTheStoreAnswers() {
        let manager = ProManager()
        XCTAssertTrue(manager.products.isEmpty)
        XCTAssertEqual(manager.formattedPrice(for: ProManager.baseProductID), "$59.99")
        XCTAssertEqual(manager.formattedPrice(for: ProManager.annualProductID), "$29.99")
        XCTAssertEqual(manager.formattedPrice(for: ProManager.monthlyProductID), "$3.99")
    }

    func testPaywallTermsDescribeTheSelectedPlanOnly() {
        XCTAssertEqual(
            paywallTerms(for: .lifetime, price: "£59.99", hasFreeTrial: false),
            "One payment of £59.99. No subscription, nothing renews."
        )
        XCTAssertEqual(
            paywallTerms(for: .annual, price: "£29.99", hasFreeTrial: false),
            "£29.99 a year. Renews every year until you cancel. Cancel anytime."
        )
        XCTAssertEqual(
            paywallTerms(for: .annual, price: "£29.99", hasFreeTrial: true),
            "7 days free, then £29.99 a year. Renews every year until you cancel. Cancel anytime."
        )
        XCTAssertEqual(
            paywallTerms(for: .monthly, price: "£3.99", hasFreeTrial: false),
            "£3.99 a month. Renews every month until you cancel. Cancel anytime."
        )
    }

    @MainActor
    func testConcurrentRestoresShareOneLookupButLaterTapsRefresh() async {
        let lookup = PurchaseRestoreLookup()
        let launch = lookup.start { .notFound }
        let tap = lookup.start { .restored }
        XCTAssertEqual(launch, tap)
        let firstResult = await tap.value
        XCTAssertEqual(firstResult, .notFound)

        let retry = lookup.start { .restored }
        XCTAssertNotEqual(launch, retry)
        let freshResult = await retry.value
        XCTAssertEqual(freshResult, .restored)
    }

    @MainActor
    func testRestoreGivesUpOnAStuckLookupAndTheNextTapStartsFresh() async {
        let lookup = PurchaseRestoreLookup()
        let slowRead = SlowRead()
        let launch = lookup.start { await slowRead.run() }

        let first = await lookup.result(within: .milliseconds(100)) { .notFound }
        XCTAssertEqual(first, .timedOut)
        XCTAssertFalse(slowRead.finished, "The timeout must not wait for the slow read")

        let second = await lookup.result(within: .seconds(10)) { .restored }
        XCTAssertEqual(second, .restored)

        // The slow read was not cancelled, so a late StoreKit answer can still unlock Pro.
        let lateResult = await launch.value
        XCTAssertEqual(lateResult, .restored)
    }

    func testUiTestProLaunchArgumentOverridesEntitlementToBase() {
        XCTAssertEqual(
            ProManager.entitlementOverride(forLaunchArguments: ["-ui-test-pro", "true"]),
            .base
        )
    }

    func testUiTestEliteLaunchArgumentOverridesEntitlementToElite() {
        XCTAssertEqual(
            ProManager.entitlementOverride(forLaunchArguments: ["-ui-test-elite", "true"]),
            .elite
        )
    }

    func testLaunchArgumentsWithoutUiTestOverrideReturnNil() {
        XCTAssertNil(ProManager.entitlementOverride(forLaunchArguments: ["-ui-test-state", "running"]))
    }

    func testReviewPromptMilestonesAdvancePredictably() {
        XCTAssertNil(reviewPromptMilestone(for: 2))
        XCTAssertNil(reviewPromptMilestone(for: 3))
        XCTAssertEqual(reviewPromptMilestone(for: 4), 4)
        XCTAssertEqual(reviewPromptMilestone(for: 9), 4)
        XCTAssertEqual(reviewPromptMilestone(for: 10), 10)
        XCTAssertEqual(reviewPromptMilestone(for: 24), 10)
        XCTAssertEqual(reviewPromptMilestone(for: 25), 25)
        XCTAssertEqual(reviewPromptMilestone(for: 74), 50)
    }

    func testReviewMilestoneDoesNotCollideWithQualifiedTrainingPaywall() {
        let paywallSession = QualifiedTrainingPaywallPolicy.sessionThreshold
        XCTAssertNil(reviewPromptMilestone(for: paywallSession))
        XCTAssertFalse(
            isEligibleForReviewPrompt(
                completionCount: paywallSession,
                lastPromptMilestone: 0,
                lastReviewTimestamp: 0,
                now: 86_400,
                minDaysBetweenRequests: 30
            )
        )
    }

    func testReviewPromptRequiresNewMilestone() {
        XCTAssertFalse(
            isEligibleForReviewPrompt(
                completionCount: 5,
                lastPromptMilestone: 4,
                lastReviewTimestamp: 0,
                now: 86_400,
                minDaysBetweenRequests: 30
            )
        )
    }

    func testReviewPromptRespectsCooldownAtNewMilestone() {
        let now: TimeInterval = 40 * 86_400
        XCTAssertFalse(
            isEligibleForReviewPrompt(
                completionCount: 10,
                lastPromptMilestone: 4,
                lastReviewTimestamp: now - (10 * 86_400),
                now: now,
                minDaysBetweenRequests: 30
            )
        )
    }

    func testReviewPromptAllowsEarnedRepeatAfterCooldown() {
        let now: TimeInterval = 40 * 86_400
        XCTAssertTrue(
            isEligibleForReviewPrompt(
                completionCount: 10,
                lastPromptMilestone: 4,
                lastReviewTimestamp: now - (31 * 86_400),
                now: now,
                minDaysBetweenRequests: 30
            )
        )
    }

    func testExpiredProUser_maxSecondsAboveFreeLimit_isClamped() {
        let proConfig = RandomTimer.TimerConfig(
            minSeconds: 0,
            maxSeconds: 3600,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: false,
            soundType: .intense,
            volume: 0.5,
            vibrationEnabled: false
        )

        let clamped = proConfig.clamped(isPro: false)

        XCTAssertEqual(clamped.maxSeconds, RandomTimer.TimerConfig.maxSecondsFree,
                       "Expired Pro user must have maxSeconds clamped to free limit")
    }

    func testExpiredProUser_proSoundType_isResetToIntense() {
        let proConfig = RandomTimer.TimerConfig(
            minSeconds: 0,
            maxSeconds: 300,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: false,
            soundType: .klaxon,
            volume: 0.5,
            vibrationEnabled: false
        )

        let clamped = proConfig.clamped(isPro: false)

        XCTAssertEqual(clamped.soundType, RandomTimer.SoundType.intense,
                       "Expired Pro user must have Pro soundType reset to .intense")
    }

    func testExpiredProUser_freeSoundType_isRetained() {
        let config = RandomTimer.TimerConfig(
            minSeconds: 0,
            maxSeconds: 300,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: false,
            soundType: .gentle,
            volume: 0.5,
            vibrationEnabled: false
        )

        let clamped = config.clamped(isPro: false)

        XCTAssertEqual(clamped.soundType, .gentle,
                       "Free soundType must be retained after clamping")
    }

    func testActiveProUser_maxSecondsUpTo3600_isRetained() {
        let proConfig = RandomTimer.TimerConfig(
            minSeconds: 0,
            maxSeconds: 3600,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: false,
            soundType: .intense,
            volume: 0.5,
            vibrationEnabled: false,
            useExtendedRange: true
        )

        let clamped = proConfig.clamped(isPro: true)

        XCTAssertEqual(clamped.maxSeconds, 3600,
                       "Active Pro user must retain maxSeconds = 3600")
    }

    func testActiveProUser_proSoundType_isRetained() {
        let proConfig = RandomTimer.TimerConfig(
            minSeconds: 0,
            maxSeconds: 300,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: false,
            soundType: .gong,
            volume: 0.5,
            vibrationEnabled: false
        )

        let clamped = proConfig.clamped(isPro: true)

        XCTAssertEqual(clamped.soundType, .gong,
                       "Active Pro user must retain Pro soundType")
    }

    func testFreeUserConfig_withinFreeLimits_isUnchanged() {
        let freeConfig = RandomTimer.TimerConfig(
            minSeconds: 30,
            maxSeconds: 300,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: true,
            soundType: .gentle,
            volume: 0.7,
            vibrationEnabled: false
        )

        let clamped = freeConfig.clamped(isPro: false)

        XCTAssertEqual(clamped.minSeconds, freeConfig.minSeconds)
        XCTAssertEqual(clamped.maxSeconds, freeConfig.maxSeconds)
        XCTAssertEqual(clamped.soundType, freeConfig.soundType)
        XCTAssertEqual(clamped.volume, freeConfig.volume, accuracy: 0.001)
    }

    func testExpiredProUser_allProSoundTypes_areResetToIntense() {
        let proSounds: [RandomTimer.SoundType] = [.klaxon, .whistle, .buzzer, .gong, .airhorn, .drumRoll, .siren, .bell]

        for sound in proSounds {
            let config = RandomTimer.TimerConfig(
                minSeconds: 0,
                maxSeconds: 300,
                alarmDuration: 10,
                soundType: sound,
                volume: 0.5
            )
            let clamped = config.clamped(isPro: false)
            XCTAssertEqual(clamped.soundType, RandomTimer.SoundType.intense,
                           "Pro sound \(sound) must be clamped to .intense for expired Pro user")
        }
    }

    func testExpiredProUser_highSavedRangeCollapsesToFreeCeiling() {
        let proConfig = RandomTimer.TimerConfig(
            minSeconds: 3300,
            maxSeconds: 3600,
            alarmDuration: 10,
            hiddenMode: false,
            repeatEnabled: false,
            soundType: .intense,
            volume: 0.5,
            vibrationEnabled: false,
            useExtendedRange: true
        )

        let clamped = proConfig.clamped(isPro: false)

        XCTAssertEqual(clamped.minSeconds, RandomTimer.TimerConfig.maxSecondsFree)
        XCTAssertEqual(clamped.maxSeconds, RandomTimer.TimerConfig.maxSecondsFree)
    }

    func testEffectiveTrainingStreakExpiresAfterMissedDay() {
        var calendar = Calendar(identifier: .gregorian)
        calendar.timeZone = TimeZone(secondsFromGMT: 0)!
        let now = calendar.date(from: DateComponents(year: 2027, month: 1, day: 10, hour: 12))!
        let sameDay = calendar.date(from: DateComponents(year: 2027, month: 1, day: 10, hour: 8))!
        let yesterday = calendar.date(from: DateComponents(year: 2027, month: 1, day: 9, hour: 21))!
        let twoDaysAgo = calendar.date(from: DateComponents(year: 2027, month: 1, day: 8, hour: 21))!

        XCTAssertEqual(effectiveTrainingStreak(storedStreak: 5, lastTrainingDate: sameDay, now: now, calendar: calendar), 5)
        XCTAssertEqual(effectiveTrainingStreak(storedStreak: 5, lastTrainingDate: yesterday, now: now, calendar: calendar), 5)
        XCTAssertEqual(effectiveTrainingStreak(storedStreak: 5, lastTrainingDate: twoDaysAgo, now: now, calendar: calendar), 0)
        XCTAssertEqual(effectiveTrainingStreak(storedStreak: 5, lastTrainingDate: nil, now: now, calendar: calendar), 0)
    }
}

/// Answers after 3 seconds and ignores cancellation, like a StoreKit read that hangs.
@MainActor
private final class SlowRead {
    private(set) var finished = false

    func run() async -> ProRestoreResult {
        await withCheckedContinuation { (continuation: CheckedContinuation<Void, Never>) in
            DispatchQueue.main.asyncAfter(deadline: .now() + 3) { continuation.resume() }
        }
        finished = true
        return Task.isCancelled ? .timedOut : .restored
    }
}
