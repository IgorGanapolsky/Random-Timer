import StoreKit
import SwiftUI

enum PaywallEntryPoint: String {
    case setupUpgradeCTA = "setup_upgrade_cta"
    case rangeGate = "range_gate"
    case voiceGate = "voice_gate"
    case repeatGate = "repeat_gate"
    case soundArsenalGate = "sound_arsenal_gate"
    case qualifiedTrainingGate = "qualified_training_gate"
    case unknown = "unknown"

    /// Maps to the analytics feature name for feature_gate_hit events.
    var featureGateName: String {
        switch self {
        case .setupUpgradeCTA: return "setup_upgrade_cta"
        case .rangeGate: return "extended_range"
        case .voiceGate: return "voice_callouts"
        case .repeatGate: return "repeat_loop"
        case .soundArsenalGate: return "pro_sounds"
        case .qualifiedTrainingGate: return "qualified_training_gate"
        case .unknown: return "unknown"
        }
    }
}

struct PaywallFeatureContext: Equatable {
    let eyebrow: String
    let valueCopy: String
}

func paywallFeatureContext(for entryPoint: PaywallEntryPoint) -> PaywallFeatureContext {
    switch entryPoint {
    case .setupUpgradeCTA:
        return PaywallFeatureContext(
            eyebrow: "You tapped Unlock Pro",
            valueCopy: "Pro turns the setup screen into a full training console: longer random windows, "
                + "live callouts, round caps, and the full sound arsenal."
        )
    case .rangeGate:
        return PaywallFeatureContext(
            eyebrow: "You tapped 60-minute random windows",
            valueCopy: "Pro removes the 5-minute cap so long rounds, circuits, "
                + "and stress drills can run on your timing."
        )
    case .voiceGate:
        return PaywallFeatureContext(
            eyebrow: "You tapped voice callouts",
            valueCopy: "Pro adds time checks plus combat, MMA, and conditioning cues "
                + "without revealing the random timer."
        )
    case .repeatGate:
        return PaywallFeatureContext(
            eyebrow: "You tapped round control",
            valueCopy: "Pro lets you cap loops from 1-100 rounds instead of guessing when a training block should end."
        )
    case .soundArsenalGate:
        return PaywallFeatureContext(
            eyebrow: "You tapped the sound arsenal",
            valueCopy: "Pro lets you equip the full alarm arsenal instead of only previewing locked sounds."
        )
    case .qualifiedTrainingGate:
        return PaywallFeatureContext(
            eyebrow: "Three sessions logged",
            valueCopy: "You are training like a serious athlete. Pro unlocks longer random windows, combat callouts, "
                + "round caps, and the full sound arsenal for your next block."
        )
    case .unknown:
        return PaywallFeatureContext(
            eyebrow: "Pro Tactical",
            valueCopy: "Unlock longer random windows, combat callouts, round caps, and the full sound arsenal."
        )
    }
}

/// Which plan option is highlighted on the paywall.
enum PaywallPlanSelection {
    case monthly
    case annual
    case lifetime
}

/// Lifetime unlocks the same Pro features as annual and never renews, so it is the plan we open on.
func initialPaywallPlanSelection(defaultToAnnualExperiment: Bool) -> PaywallPlanSelection {
    defaultToAnnualExperiment ? .annual : .lifetime
}

/// What the buyer agrees to for the selected plan, using the store's own price.
func paywallTerms(for plan: PaywallPlanSelection, price: String, hasFreeTrial: Bool) -> String {
    let trial = hasFreeTrial ? "7 days free, then " : ""
    switch plan {
    case .lifetime:
        return "One payment of \(price). No subscription, nothing renews."
    case .annual:
        return "\(trial)\(price) a year. Renews every year until you cancel. Cancel anytime."
    case .monthly:
        return "\(trial)\(price) a month. Renews every month until you cancel. Cancel anytime."
    }
}

func shouldShowPaywallPlan(
    _ plan: PaywallPlanSelection,
    availableProductIDs: Set<String>
) -> Bool {
    if availableProductIDs.isEmpty {
        return plan != .monthly
    }

    let requiredProductID: String
    switch plan {
    case .monthly:
        requiredProductID = ProManager.monthlyProductID
    case .annual:
        requiredProductID = ProManager.annualProductID
    case .lifetime:
        requiredProductID = ProManager.paywallProductID
    }
    return availableProductIDs.contains(requiredProductID)
}

/// True when StoreKit returned the product for this plan (required before launching purchase).
func hasPurchasablePaywallPlan(
    _ plan: PaywallPlanSelection,
    availableProductIDs: Set<String>
) -> Bool {
    !availableProductIDs.isEmpty && shouldShowPaywallPlan(plan, availableProductIDs: availableProductIDs)
}

func hasAnyPurchasablePaywallPlan(availableProductIDs: Set<String>) -> Bool {
    [PaywallPlanSelection.monthly, .annual, .lifetime].contains {
        hasPurchasablePaywallPlan($0, availableProductIDs: availableProductIDs)
    }
}

/// Computes whole-percentage savings of the annual plan compared to 12 monthly payments.
func paywallAnnualSavingsPercent(annualPrice: Decimal, monthlyPrice: Decimal) -> Int? {
    let twelveMonths = monthlyPrice * Decimal(12)
    guard twelveMonths > 0, annualPrice > 0, annualPrice < twelveMonths else {
        return nil
    }
    let ratio = NSDecimalNumber(decimal: (twelveMonths - annualPrice) / twelveMonths).doubleValue
    let pct = Int((ratio * 100.0).rounded())
    return pct > 0 ? pct : nil
}

/// Prefer the shopper's choice when StoreKit refreshes or returns a partial catalog.
func resolvedPaywallPlan(_ current: PaywallPlanSelection, availableProductIDs: Set<String>) -> PaywallPlanSelection {
    [current, .lifetime, .annual, .monthly].first {
        hasPurchasablePaywallPlan($0, availableProductIDs: availableProductIDs)
    } ?? current
}

/// Use the storefront's currency and locale for the secondary comparison.
func paywallAnnualMonthlyEquivalent(annualPrice: Decimal, style: Decimal.FormatStyle.Currency) -> String? {
    guard annualPrice > 0 else { return nil }
    let amount = (annualPrice / 12).formatted(style)
    guard amount != Decimal.zero.formatted(style) else { return nil }
    return "About \(amount)/month"
}

struct PaywallSheet: View {
    static let hiddenUnlockHoldDuration: TimeInterval = 8.0
    static let headline = "React Faster. Train Harder. Stay Unpredictable."
    static let headlineOutcomesFirst = "Stress Less About Timing. Focus On The Fight."
    static let subheadline =
        "Pro turns every session into live pressure — longer random windows, combat callouts, "
        + "and member-only sounds."
    static let subheadlineOutcomesFirst =
        "Longer random windows, combat callouts, and full-spectrum sounds — "
        + "built so every rep feels closer to live pressure."
    static let lifetimeHook = "Pay once. Keep Pro for good."
    static let featureTitle = "PRO FEATURES"
    static let featureRows = [
        "Full-length 60-minute random windows",
        "Combat + MMA callouts with live time checks",
        "Member-only sound arsenal — bells, horns, sirens",
        "Round-capped loops for pads, sparring, circuits",
        "Effortless setup — train, don't tinker",
    ]

    @EnvironmentObject var proManager: ProManager
    @Environment(\.dismiss) private var dismiss
    @State private var hasTrackedDismiss = false
    @State private var purchaseError: String?
    @State private var showEmptyRestore = false
    @State private var restoreTimedOut = false
    @State private var isRestoring = false
    @State private var isLoadingPlans = true
    @State private var selectedPlan: PaywallPlanSelection
    @State private var introOfferEligibleProductIDs: Set<String> = []
    let entryPoint: PaywallEntryPoint
    let defaultToAnnualExperiment: Bool
    let valueFramingVariant: String
    let onPreviewVoice: (() -> Void)?

    init(
        entryPoint: PaywallEntryPoint,
        defaultToAnnualExperiment: Bool = false,
        valueFramingVariant: String = PaywallValueFraming.control,
        onPreviewVoice: (() -> Void)? = nil
    ) {
        self.entryPoint = entryPoint
        self.defaultToAnnualExperiment = defaultToAnnualExperiment
        self.valueFramingVariant = valueFramingVariant
        self.onPreviewVoice = onPreviewVoice
        _selectedPlan = State(initialValue: initialPaywallPlanSelection(
            defaultToAnnualExperiment: defaultToAnnualExperiment
        ))
    }

    private var displayHeadline: String {
        valueFramingVariant == PaywallValueFraming.outcomesFirst
            ? Self.headlineOutcomesFirst
            : Self.headline
    }

    private var displaySubheadline: String {
        valueFramingVariant == PaywallValueFraming.outcomesFirst
            ? Self.subheadlineOutcomesFirst
            : Self.subheadline
    }

    private var featureContext: PaywallFeatureContext {
        paywallFeatureContext(for: entryPoint)
    }

    // MARK: - Derived helpers

    private var monthlyPrice: String {
        proManager.formattedPrice(for: ProManager.monthlyProductID)
    }

    private var annualPrice: String {
        proManager.formattedPrice(for: ProManager.annualProductID)
    }

    private var annualMonthlyEquivalentSubtitle: String? {
        guard let annual = proManager.products.first(where: { $0.id == ProManager.annualProductID }) else {
            return nil
        }
        return paywallAnnualMonthlyEquivalent(annualPrice: annual.price, style: annual.priceFormatStyle)
    }

    private var annualBadgeLabel: String? {
        if introOfferEligibleProductIDs.contains(ProManager.annualProductID) {
            return "7 DAYS FREE"
        }
        // Only advertise a savings percentage when StoreKit returned both real plans in the same currency.
        guard let annualProduct = proManager.products.first(where: { $0.id == ProManager.annualProductID }),
              let monthlyProduct = proManager.products.first(where: { $0.id == ProManager.monthlyProductID }),
              annualProduct.priceFormatStyle.currencyCode == monthlyProduct.priceFormatStyle.currencyCode,
              let pct = paywallAnnualSavingsPercent(
                  annualPrice: annualProduct.price,
                  monthlyPrice: monthlyProduct.price
              )
        else {
            return nil
        }
        return "SAVE \(pct)%"
    }

    private var lifetimePrice: String {
        proManager.formattedPrice(for: ProManager.paywallProductID)
    }

    private var selectedProductID: String {
        switch selectedPlan {
        case .monthly: return ProManager.monthlyProductID
        case .annual: return ProManager.annualProductID
        case .lifetime: return ProManager.paywallProductID
        }
    }

    private var selectedPrice: String {
        proManager.formattedPrice(for: selectedProductID)
    }

    private var productsEligibilityKey: String {
        proManager.products.map(\.id).sorted().joined(separator: "|")
    }

    private var availableProductIDs: Set<String> {
        Set(proManager.products.map(\.id))
    }

    private var ctaLabel: String {
        if introOfferEligibleProductIDs.contains(selectedProductID) {
            return "Start 7-Day Free Trial"
        }
        switch selectedPlan {
        case .monthly: return "Start Monthly \u{2022} \(monthlyPrice)/mo"
        case .annual: return "Start Annual \u{2022} \(annualPrice)/yr"
        case .lifetime: return "Unlock Lifetime \u{2022} \(lifetimePrice)"
        }
    }

    /// Never pass an all-whitespace title to `PrimaryButton` (empty labels can disappear in sheets).
    private var canPurchaseSelectedPlan: Bool {
        hasPurchasablePaywallPlan(selectedPlan, availableProductIDs: availableProductIDs)
    }

    private var ctaButtonTitle: String {
        if availableProductIDs.isEmpty {
            return "Loading plans…"
        }
        if !canPurchaseSelectedPlan {
            return "Purchases unavailable"
        }
        let trimmed = ctaLabel.trimmingCharacters(in: .whitespacesAndNewlines)
        return trimmed.isEmpty ? "Continue" : trimmed
    }

    /// Headline, value props, and plan picker — scrolls so the purchase strip can stay pinned.
    @ViewBuilder
    private var paywallScrollContent: some View {
        VStack(spacing: 24) {
            HStack {
                Spacer()

                Button("Restore purchase") {
                    Task {
                        await restorePurchaseFromPaywall()
                    }
                }
                .disabled(isRestoring || showEmptyRestore)
                .font(.footnote.weight(.semibold))
                .foregroundColor(.textSecondary)

                Button {
                    trackDismiss(method: "close_button")
                    dismiss()
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .font(.title3)
                        .foregroundColor(.textSecondary)
                        .accessibilityLabel("Close paywall")
                }
            }

            VStack(spacing: 6) {
                Text("BOXING · MMA · BJJ · DRY-FIRE")
                    .font(.caption2.weight(.bold))
                    .tracking(0.8)
                    .foregroundColor(.accentText)
                    .padding(.horizontal, 10)
                    .padding(.vertical, 4)
                    .background(Capsule().fill(Color.accentPrimary.opacity(0.12)))

                Text(displayHeadline)
                    .font(.title2)
                    .fontWeight(.bold)
                    .foregroundColor(.textPrimary)
                    .multilineTextAlignment(.center)

                VStack(spacing: 4) {
                    Text(displaySubheadline)
                    if canPurchaseSelectedPlan && selectedPlan == .lifetime {
                        Text(Self.lifetimeHook)
                            .fontWeight(.semibold)
                            .foregroundColor(.accentText)
                    }
                }
                .font(.caption)
                .foregroundColor(.textSecondary)
                .multilineTextAlignment(.center)
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 8)
            .contentShape(Rectangle())
            .highPriorityGesture(
                LongPressGesture(minimumDuration: Self.hiddenUnlockHoldDuration, maximumDistance: 100)
                    .onEnded { _ in
                        Task { await triggerDebugUnlock() }
                    }
            )

            VStack(alignment: .leading, spacing: 4) {
                Text(featureContext.eyebrow)
                    .font(.caption.bold())
                    .foregroundColor(.accentText)
                Text(featureContext.valueCopy)
                    .font(.caption)
                    .foregroundColor(.textPrimary)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(14)
            .background(
                RoundedRectangle(cornerRadius: 14)
                    .fill(Color.accentPrimary.opacity(0.08))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 14)
                    .stroke(Color.accentPrimary.opacity(0.25), lineWidth: 1)
            )

            if let onPreviewVoice {
                Button {
                    onPreviewVoice()
                } label: {
                    HStack(spacing: 10) {
                        Image(systemName: "waveform.circle.fill")
                            .font(.title3)
                            .foregroundColor(.accentText)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Hear a Live Pro Voice Callout")
                                .font(.footnote.weight(.semibold))
                                .foregroundColor(.textPrimary)
                            Text("Tap to sample real combat callouts before unlocking")
                                .font(.caption2)
                                .foregroundColor(.textSecondary)
                        }
                        Spacer()
                        Text("TEST")
                            .font(.caption2.weight(.heavy))
                            .foregroundColor(.accentText)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(Capsule().fill(Color.accentPrimary.opacity(0.16)))
                    }
                    .padding(12)
                    .background(
                        RoundedRectangle(cornerRadius: 14)
                            .fill(Color.glassBackground)
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: 14)
                            .stroke(Color.glassBorder, lineWidth: 1)
                    )
                }
                .buttonStyle(.plain)
                .accessibilityIdentifier("paywall_voice_preview_button")
            }

            VStack(alignment: .leading, spacing: 16) {
                VStack(alignment: .leading, spacing: 8) {
                    Text(Self.featureTitle)
                        .font(.caption.bold())
                        .foregroundColor(.accentText)
                    ForEach(Self.featureRows, id: \.self) { feature in
                        ProFeatureRow(text: feature)
                    }
                }
            }
            .padding(.horizontal)

            VStack(alignment: .leading, spacing: 8) {
                Text(hasAnyPurchasablePaywallPlan(availableProductIDs: availableProductIDs) ? "CHOOSE A PLAN" : "PLANS")
                    .font(.caption.bold())
                    .foregroundColor(.accentText)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal)

                if hasPurchasablePaywallPlan(.lifetime, availableProductIDs: availableProductIDs) {
                    PlanOptionRow(
                        title: "Lifetime",
                        priceLabel: "\(lifetimePrice) once",
                        detail: "No renewal",
                        badge: nil,
                        isSelected: selectedPlan == .lifetime
                    ) {
                        selectedPlan = .lifetime
                        trackOfferSelected(
                            plan: "lifetime",
                            productID: ProManager.paywallProductID,
                            selectionSource: "plan_card"
                        )
                    }
                }

                if hasPurchasablePaywallPlan(.annual, availableProductIDs: availableProductIDs) {
                    PlanOptionRow(
                        title: "Annual",
                        priceLabel: "\(annualPrice)/year",
                        detail: annualMonthlyEquivalentSubtitle,
                        badge: annualBadgeLabel,
                        isSelected: selectedPlan == .annual
                    ) {
                        selectedPlan = .annual
                        trackOfferSelected(
                            plan: "annual",
                            productID: ProManager.annualProductID,
                            selectionSource: "plan_card"
                        )
                    }
                }

                if hasPurchasablePaywallPlan(.monthly, availableProductIDs: availableProductIDs) {
                    PlanOptionRow(
                        title: "Monthly",
                        priceLabel: "\(monthlyPrice)/month",
                        detail: nil,
                        badge: nil,
                        isSelected: selectedPlan == .monthly
                    ) {
                        selectedPlan = .monthly
                        trackOfferSelected(
                            plan: "monthly",
                            productID: ProManager.monthlyProductID,
                            selectionSource: "plan_card"
                        )
                    }
                }
            }
            .onChange(of: productsEligibilityKey, initial: true) { _, _ in
                selectedPlan = resolvedPaywallPlan(selectedPlan, availableProductIDs: availableProductIDs)
            }
        }
    }

    @ViewBuilder
    private var purchaseControls: some View {
        if isLoadingPlans && !canPurchaseSelectedPlan {
            Text("Loading plans from the App Store…")
                .font(.footnote)
                .foregroundColor(.textSecondary)
                .multilineTextAlignment(.center)
        } else if !canPurchaseSelectedPlan {
            Text("The App Store didn’t return a plan. You can retry or restore a purchase.")
                .font(.footnote)
                .foregroundColor(.textSecondary)
                .multilineTextAlignment(.center)
        } else {
            Text(paywallTerms(
                for: selectedPlan,
                price: selectedPrice,
                hasFreeTrial: introOfferEligibleProductIDs.contains(selectedProductID)
            ))
            .font(.footnote)
            .foregroundColor(.textSecondary)
            .multilineTextAlignment(.center)
            .fixedSize(horizontal: false, vertical: true)
        }
        if !isLoadingPlans && !canPurchaseSelectedPlan {
            Button("Retry loading plans") {
                isLoadingPlans = true
                Task { await loadPlans() }
            }
            .buttonStyle(.borderedProminent)
            .accessibilityIdentifier("paywall_retry_plans")
        } else {
            purchaseButton
        }

        Button("Restore purchase") {
            Task {
                await restorePurchaseFromPaywall()
            }
        }
        .font(.footnote)
        .foregroundColor(.textSecondary)
    }

    private var purchaseButton: some View {
        PrimaryButton(title: ctaButtonTitle) {
            guard canPurchaseSelectedPlan else { return }
            Task {
                trackOfferSelected(
                    plan: planName(for: selectedPlan),
                    productID: selectedProductID,
                    selectionSource: "primary_cta"
                )
                await purchase(productID: selectedProductID)
            }
        }
        .opacity(canPurchaseSelectedPlan ? 1 : 0.55)
        .disabled(!canPurchaseSelectedPlan)
        .overlay(
            RoundedRectangle(cornerRadius: 16)
                .stroke(Color.white.opacity(0.95), lineWidth: 2.5)
        )
    }

    /// Always visible above the home indicator: primary CTA + legal / dismiss affordances.
    @ViewBuilder
    private var paywallStickyChrome: some View {
        VStack(spacing: 12) {
            if isRestoring {
                ProgressView()
                    .accessibilityHidden(true)
                Text("Checking purchases…")
                    .font(.headline)
            } else if showEmptyRestore {
                // Keep the result in the pinned area until it is acknowledged.
                Text(restoreTimedOut
                    ? "We couldn't finish checking your purchases."
                    : "No previous purchase was found for this Apple ID.")
                    .font(.headline)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                Text(restoreTimedOut
                    ? "Check your connection, then tap Restore purchase again."
                    : "If you bought Pro with a different Apple ID, sign in with it and try again.")
                    .font(.footnote)
                    .foregroundColor(.textSecondary)
                    .multilineTextAlignment(.center)
                    .fixedSize(horizontal: false, vertical: true)
                Button("OK") { showEmptyRestore = false }
                    .buttonStyle(.borderedProminent)
            } else {
                purchaseControls
            }

            Button("Not now") {
                trackDismiss(method: "footer_not_now")
                dismiss()
            }
            .font(.footnote)
            .foregroundColor(.textSecondary)

            LegalLinks()
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            ScrollView {
                paywallScrollContent
                    .padding(.horizontal, 24)
                    .padding(.top, 8)
                    .padding(.bottom, 28)
            }
            .scrollIndicators(.hidden)

            Rectangle()
                .fill(Color.white.opacity(0.18))
                .frame(height: 1)
                .padding(.horizontal, 12)

            paywallStickyChrome
                .padding(.horizontal, 24)
                .padding(.top, 12)
                .padding(.bottom, 8)
                .frame(maxWidth: .infinity)
                .background(Color.backgroundDark)
                .safeAreaPadding(.bottom, 6)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .top)
        .background(Color.backgroundDark)
        .task {
            let variant = PaywallExperimentVariants.label(defaultAnnual: defaultToAnnualExperiment)
            AnalyticsService.shared.setPaywallSurfaceContext(
                entryPoint: entryPoint.rawValue,
                experimentVariant: variant
            )
            let framing = AnalyticsService.shared.paywallValueFramingVariant()
            AnalyticsService.shared.track(AnalyticsEvents.paywallViewed, properties: [
                AnalyticsProperties.entryPoint: entryPoint.rawValue,
                AnalyticsProperties.paywallExperimentVariant: variant,
                AnalyticsProperties.paywallValueFramingVariant: framing,
            ])
            AnalyticsService.shared.trackSubscriptionFunnelStep(SubscriptionFunnelSteps.paywallViewed)
            await loadPlans()
        }
        .task(id: productsEligibilityKey) {
            await refreshIntroOfferEligibility()
        }
        .onDisappear {
            trackDismiss(method: "system")
        }
        .alert("Purchase Issue", isPresented: Binding(
            get: { purchaseError != nil },
            set: { if !$0 { purchaseError = nil } }
        )) {
            Button("OK") { purchaseError = nil }
        } message: {
            Text(purchaseError ?? "")
        }
    }

    @MainActor
    private func restorePurchaseFromPaywall() async {
        guard !isRestoring && !showEmptyRestore else { return }
        isRestoring = true
        defer { isRestoring = false }
        let result = await proManager.restorePurchases(timeout: .seconds(20))
        AnalyticsService.shared.track(AnalyticsEvents.paywallRestoreResult, properties: [
            AnalyticsProperties.entryPoint: entryPoint.rawValue,
            AnalyticsProperties.result: result.rawValue,
        ])

        if result == .restored || result == .alreadyUnlocked {
            hasTrackedDismiss = true
            dismiss()
        } else {
            restoreTimedOut = result == .timedOut
            showEmptyRestore = true
        }
    }

    @MainActor
    private func purchase(productID: String) async {
        AnalyticsService.shared.track(
            AnalyticsEvents.paywallPurchaseAttempt,
            properties: purchaseProperties(productID: productID)
        )
        AnalyticsService.shared.trackSubscriptionFunnelStep(
            SubscriptionFunnelSteps.purchaseFlowLaunched,
            properties: [
                AnalyticsProperties.productId: productID,
            ]
        )

        let result = await proManager.purchase(productID: productID)

        // Compatibility event for existing dashboards while canonical events roll out.
        AnalyticsService.shared.track(
            AnalyticsEvents.paywallPurchaseResult,
            properties: purchaseProperties(productID: productID, result: result)
        )

        guard result == .success else {
            // Track purchase_failed with categorized reason
            let failReason: String
            switch result {
            case .userCancelled:
                failReason = "user_cancelled"
            case .productUnavailable:
                failReason = "product_unavailable"
            case .failed:
                failReason = "network"
            case .pending:
                failReason = "pending"
            default:
                failReason = "unknown"
            }
            AnalyticsService.shared.track(AnalyticsEvents.purchaseFailed, properties: [
                AnalyticsProperties.reason: failReason,
                AnalyticsProperties.productId: productID,
                AnalyticsProperties.entryPoint: entryPoint.rawValue,
            ])
            if result != .userCancelled {
                AnalyticsService.shared.track(AnalyticsEvents.paywallPurchaseFailReason, properties: [
                    AnalyticsProperties.reason: failReason,
                    AnalyticsProperties.productId: productID,
                    AnalyticsProperties.entryPoint: entryPoint.rawValue,
                ])
            }

            switch result {
            case .productUnavailable:
                purchaseError = "This product is currently unavailable. Please try again later."
            case .failed:
                purchaseError = "Purchase failed. Please check your connection and try again."
            case .pending:
                purchaseError = "Your purchase is pending approval."
            default:
                break
            }
            return
        }

        AnalyticsService.shared.track(
            AnalyticsEvents.paywallPurchaseSuccess,
            properties: purchaseProperties(productID: productID, result: result, includeRevenue: true)
        )
        AnalyticsService.shared.trackSubscriptionFunnelStep(
            SubscriptionFunnelSteps.purchaseSucceeded,
            properties: [AnalyticsProperties.productId: productID]
        )
        hasTrackedDismiss = true
        dismiss()
    }

    @MainActor
    private func loadPlans() async {
        await proManager.fetchProduct()
        selectedPlan = resolvedPaywallPlan(selectedPlan, availableProductIDs: availableProductIDs)
        isLoadingPlans = false
    }

    @MainActor
    private func refreshIntroOfferEligibility() async {
        var eligibleProductIDs: Set<String> = []
        for productID in [ProManager.monthlyProductID, ProManager.annualProductID] {
            guard let product = proManager.products.first(where: { $0.id == productID }),
                  let subscription = product.subscription
            else { continue }
            if await subscription.offersFreeWeek {
                eligibleProductIDs.insert(productID)
            }
        }
        guard !Task.isCancelled else { return }
        introOfferEligibleProductIDs = eligibleProductIDs
    }

    private func purchaseProperties(
        productID: String,
        result: ProPurchaseResult? = nil,
        includeRevenue: Bool = false
    ) -> [String: Any] {
        let experimentVariant = PaywallExperimentVariants.label(defaultAnnual: defaultToAnnualExperiment)
        let framing = valueFramingVariant
        var properties: [String: Any] = [
            AnalyticsProperties.entryPoint: entryPoint.rawValue,
            AnalyticsProperties.productId: productID,
            AnalyticsProperties.paywallExperimentVariant: experimentVariant,
            AnalyticsProperties.paywallValueFramingVariant: framing,
        ]
        if let result {
            properties[AnalyticsProperties.result] = result.rawValue
        }
        // Include numeric price so PostHog can compute actual revenue.
        if includeRevenue,
           let product = proManager.products.first(where: { $0.id == productID }) {
            properties[AnalyticsProperties.revenue] = NSDecimalNumber(decimal: product.price).doubleValue
        }
        return properties
    }

    private func trackDismiss(method: String) {
        guard !hasTrackedDismiss else { return }
        hasTrackedDismiss = true
        AnalyticsService.shared.track(AnalyticsEvents.paywallDismissed, properties: [
            AnalyticsProperties.entryPoint: entryPoint.rawValue,
            AnalyticsProperties.dismissMethod: method,
            AnalyticsProperties.paywallValueFramingVariant: valueFramingVariant,
        ])
    }

    private func trackOfferSelected(plan: String, productID: String, selectionSource: String) {
        let experimentVariant = PaywallExperimentVariants.label(defaultAnnual: defaultToAnnualExperiment)
        let framing = AnalyticsService.shared.paywallValueFramingVariant()
        AnalyticsService.shared.track(AnalyticsEvents.paywallOfferSelect, properties: [
            AnalyticsProperties.entryPoint: entryPoint.rawValue,
            AnalyticsProperties.productId: productID,
            "plan": plan,
            AnalyticsProperties.paywallSelectionSource: selectionSource,
            AnalyticsProperties.paywallExperimentVariant: experimentVariant,
            AnalyticsProperties.paywallValueFramingVariant: framing,
        ])
        AnalyticsService.shared.trackSubscriptionFunnelStep(
            SubscriptionFunnelSteps.paywallPlanSelected,
            properties: [
                AnalyticsProperties.productId: productID,
                "plan": plan,
                AnalyticsProperties.paywallSelectionSource: selectionSource,
            ]
        )
    }

    private func planName(for plan: PaywallPlanSelection) -> String {
        switch plan {
        case .monthly:
            return "monthly"
        case .annual:
            return "annual"
        case .lifetime:
            return "lifetime"
        }
    }

    private func triggerDebugUnlock() async {
        guard await proManager.unlockProForDebug() else { return }
        let generator = UIImpactFeedbackGenerator(style: .heavy)
        generator.impactOccurred()
        hasTrackedDismiss = true
        dismiss()
    }
}

private struct PlanOptionRow: View {
    let title: String
    let priceLabel: String
    let detail: String?
    let badge: String?
    let isSelected: Bool
    let onTap: () -> Void

    var body: some View {
        Button(action: onTap) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 3) {
                    Text(title)
                        .font(.subheadline)
                        .foregroundColor(.textSecondary)
                    Text(priceLabel)
                        .font(.headline.bold())
                        .foregroundColor(.textPrimary)
                    if let detail {
                        Text(detail)
                            .font(.caption)
                            .foregroundColor(.textSecondary)
                    }
                    if let badge {
                        Text(badge)
                            .font(.caption2.bold())
                            .foregroundColor(.accentText)
                    }
                }
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
                Image(systemName: isSelected ? "largecircle.fill.circle" : "circle")
                    .font(.title3)
                    .foregroundColor(isSelected ? .accentText : .textSecondary)
                    .accessibilityHidden(true)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .background(
                RoundedRectangle(cornerRadius: 12)
                    .fill(isSelected ? Color.accentPrimary.opacity(0.08) : Color.clear)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 12)
                    .stroke(isSelected ? Color.accentPrimary : Color.textSecondary.opacity(0.3),
                            lineWidth: isSelected ? 2 : 1)
            )
            // An unselected row has a clear fill, so without this its empty middle ignores taps.
            .contentShape(Rectangle())
            .padding(.horizontal)
        }
        .buttonStyle(.plain)
        .accessibilityAddTraits(isSelected ? .isSelected : [])
    }
}

private struct ProFeatureRow: View {
    let text: String

    var body: some View {
        HStack(spacing: 12) {
            Image(systemName: "checkmark")
                .foregroundColor(.accentText)
                .font(.body)
            Text(text)
                .font(.body)
                .foregroundColor(.textPrimary)
        }
    }
}

/// Required on the Pro screen by App Store Guideline 3.1.2(c). Also in Settings, because Pro owners
/// never see the Pro screen.
struct LegalLinks: View {
    var body: some View {
        // swiftlint:disable force_unwrapping
        HStack(spacing: 16) {
            Link(
                "Privacy Policy",
                destination: URL(string: "https://igorganapolsky.github.io/Random-Timer/privacy-policy/")!
            )
            Link(
                "Terms of Use (EULA)",
                destination: URL(string: "https://igorganapolsky.github.io/Random-Timer/eula/")!
            )
        }
        // swiftlint:enable force_unwrapping
        .font(.caption2)
        .foregroundColor(.textSecondary)
    }
}
