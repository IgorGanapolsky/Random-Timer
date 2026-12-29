import os
import StoreKit

@MainActor
final class ProManager: ObservableObject { // swiftlint:disable:this no_observable_object
    static let shared = ProManager()

    static nonisolated let baseProductID = "com.iganapolsky.randomtimer.pro"
    /// Legacy / future SKU — not guaranteed to exist in App Store Connect; keep for restore if ever shipped.
    static nonisolated let eliteProductID = "com.iganapolsky.randomtimer.elite"
    /// Monthly subscription — $3.99/month. Must be created in App Store Connect as an auto-renewable
    /// subscription before the paywall can complete a live purchase.
    static nonisolated let monthlyProductID = "com.iganapolsky.randomtimer.pro.monthly"
    /// Annual subscription — $29.99/year. App Store Connect currently exposes this as the elite SKU.
    static nonisolated let annualProductID = eliteProductID
    /// In-app paywall default product — one-time non-consumable Pro Upgrade.
    static nonisolated let paywallProductID = baseProductID
    static nonisolated var productIDs: Set<String> {
        [baseProductID, eliteProductID, monthlyProductID, annualProductID]
    }

    /// P2 scaffold — not fetched until App Store Connect products exist.
    static nonisolated var disciplinePackProductIDs: Set<String> {
        Set(DisciplinePackCatalog.iosProductIds)
    }

    @Published private(set) var entitlementLevel: EntitlementLevel = .none
    @Published private(set) var products: [Product] = []
    private var debugOverrideActive = false

    var isPro: Bool { entitlementLevel.isPro }
    var isElite: Bool { entitlementLevel == .elite }

    private static let log = Logger(subsystem: "com.iganapolsky.randomtimer", category: "billing")

    private let restoreLookup = PurchaseRestoreLookup()
    private var latestReadID = 0
    private let readStoreLevel: @MainActor () async -> EntitlementLevel
    private var transactionListener: Task<Void, Never>?
    private let launchOverrideEntitlementLevel: EntitlementLevel?
    private let purchaseReporter: PurchaseReporter

    /// The app uses `shared`. Tests create more to act out a restart or a slow store.
    init(
        readStoreLevel: @escaping @MainActor () async -> EntitlementLevel = ProManager.currentStoreLevel,
        purchaseReporter: PurchaseReporter? = nil
    ) {
        self.readStoreLevel = readStoreLevel
        self.purchaseReporter = purchaseReporter ?? .shared
        let args = ProcessInfo.processInfo.arguments
        launchOverrideEntitlementLevel = Self.entitlementOverride(forLaunchArguments: args)
        if let launchOverrideEntitlementLevel {
            entitlementLevel = launchOverrideEntitlementLevel
        }

        if launchOverrideEntitlementLevel == nil {
            transactionListener = listenForTransactions()
            Task { await restorePurchases() }
        }
    }

    deinit {
        transactionListener?.cancel()
    }

    // MARK: - Fetch Product

    func fetchProduct() async {
        do {
            products = try await Product.products(for: Self.productIDs)
                .sorted(by: { $0.price < $1.price })
            if products.isEmpty {
                let ids = Self.productIDs
                Self.log.error("ProManager: products EMPTY for IDs: \(ids). Check ASC config.")
            }
            trackProductCatalogStatus()
        } catch {
            Self.log.error("ProManager: failed to fetch products: \(error)")
            AnalyticsService.shared.track(AnalyticsEvents.billingProductCatalogStatus, properties: [
                AnalyticsProperties.status: "fetch_failed",
                AnalyticsProperties.reason: String(describing: error),
                AnalyticsProperties.productCount: 0,
            ])
        }
    }

    private func trackProductCatalogStatus() {
        let availableProductIDs = Set(products.map(\.id))
        let missingProductIDs = Self.productIDs.subtracting(availableProductIDs).sorted()
        let status: String
        if availableProductIDs.isEmpty {
            status = "empty"
        } else if missingProductIDs.isEmpty == false {
            status = "missing_required_products"
        } else {
            status = "ok"
        }
        AnalyticsService.shared.track(AnalyticsEvents.billingProductCatalogStatus, properties: [
            AnalyticsProperties.status: status,
            AnalyticsProperties.availableProductIds: availableProductIDs.sorted(),
            AnalyticsProperties.missingProductIds: missingProductIDs,
            AnalyticsProperties.productCount: availableProductIDs.count,
        ])
    }

    func formattedPrice(for productID: String) -> String {
        if let match = products.first(where: { $0.id == productID }) {
            return match.displayPrice
        }
        // Fallback prices when store hasn't been configured yet
        switch productID {
        case Self.monthlyProductID: return "$3.99"
        case Self.annualProductID: return "$29.99"
        case Self.eliteProductID: return "$29.99"
        default: return "$59.99"
        }
    }

    // MARK: - Purchase

    @discardableResult
    func purchase(productID: String) async -> ProPurchaseResult {
        if products.isEmpty {
            await fetchProduct()
        }

        guard let product = products.first(where: { $0.id == productID }) else {
            return .productUnavailable
        }

        return await doPurchase(product)
    }

    private func doPurchase(_ product: Product) async -> ProPurchaseResult {
        // Capture StoreKit's user-specific trial eligibility before purchase.
        let isEligibleForTrial = await product.subscription?.offersFreeWeek ?? false
        do {
            let result = try await product.purchase()
            switch result {
            case .success(let verification):
                let transaction = try Self.checkVerified(verification)
                updateEntitlement(for: transaction.productID)
                await transaction.finish()
                Task { await purchaseReporter.reportPurchase(result) }
                // Track only user-eligible trial purchases; configured intro offers are not enough.
                if isEligibleForTrial && transaction.productID == product.id {
                    AnalyticsService.shared.track(
                        AnalyticsEvents.freeTrialStarted,
                        properties: [
                            AnalyticsProperties.productId: product.id,
                            AnalyticsProperties.trialVerificationSource: "storekit_intro_offer_eligibility",
                            AnalyticsProperties.trialVerified: true,
                        ]
                    )
                    AnalyticsService.shared.trackSubscriptionFunnelStep(
                        SubscriptionFunnelSteps.trialStarted,
                        properties: [AnalyticsProperties.productId: product.id]
                    )
                }
                return .success
            case .userCancelled:
                return .userCancelled
            case .pending:
                return .pending
            @unknown default:
                return .failed
            }
        } catch {
            Self.log.error("ProManager: purchase failed: \(error)")
            return .failed
        }
    }

    // MARK: - Restore

    @discardableResult
    func restorePurchases() async -> ProRestoreResult {
        await restoreLookup.start { await self.readCurrentEntitlements() }.value
    }

    /// Restore for a waiting user. StoreKit can take minutes or never answer, so this gives up after `timeout`.
    func restorePurchases(timeout: Duration) async -> ProRestoreResult {
        await restoreLookup.result(within: timeout) { await self.readCurrentEntitlements() }
    }

    private func readCurrentEntitlements() async -> ProRestoreResult {
        if let launchOverrideEntitlementLevel {
            entitlementLevel = launchOverrideEntitlementLevel
            return .alreadyUnlocked
        }

        latestReadID += 1
        let readID = latestReadID
        let highestLevel = await readStoreLevel()
        if highestLevel.isPro {
            Task { await purchaseReporter.reportOwned(Self.ownedTransactionIDs) }
        }

        // A slow read that a newer read or a purchase replaced may still unlock Pro, but must not downgrade it.
        guard readID == latestReadID || !isPro else { return .alreadyUnlocked }

        let wasPro = isPro
        guard !debugOverrideActive else { return wasPro ? .alreadyUnlocked : .notFound }
        entitlementLevel = highestLevel

        if entitlementLevel.isPro {
            Task {
                await ProAudioPackStore.shared.refreshIfNeeded(isPro: true)
            }
        }

        if isPro && !wasPro {
            return .restored
        } else if isPro {
            return .alreadyUnlocked
        }

        return .notFound
    }

    static func currentStoreLevel() async -> EntitlementLevel {
        var highestLevel: EntitlementLevel = .none
        for await result in Transaction.currentEntitlements {
            guard let transaction = try? checkVerified(result) else { continue }
            let level = levelFor(productID: transaction.productID)
            if level == .elite || highestLevel == .none { highestLevel = level }
        }
        return highestLevel
    }

    private static func ownedTransactionIDs() async -> Set<UInt64> {
        var ids: Set<UInt64> = []
        for await result in Transaction.currentEntitlements {
            if let transaction = try? checkVerified(result) { ids.insert(transaction.originalID) }
        }
        return ids
    }

    // MARK: - Transaction Listener

    private func listenForTransactions() -> Task<Void, Never> {
        Task.detached { [weak self] in
            for await result in Transaction.updates {
                if let transaction = try? Self.checkVerified(result) {
                    await self?.apply(transaction)
                    await transaction.finish()
                }
            }
        }
    }

    /// Refunds and ended subscriptions arrive here too, and those must not unlock Pro.
    private func apply(_ transaction: Transaction) async {
        guard !debugOverrideActive else { return }
        let isExpired = transaction.expirationDate.map { $0 <= Date() } ?? false
        if transaction.revocationDate == nil, !isExpired {
            updateEntitlement(for: transaction.productID)
        } else {
            _ = await readCurrentEntitlements()
        }
    }

    private func updateEntitlement(for productID: String) {
        // Any read still running started before this purchase, so its answer is out of date.
        latestReadID += 1
        let newLevel = Self.levelFor(productID: productID)
        // Only upgrade, don't downgrade via this path (downgrades handled by restore/currentEntitlements)
        if newLevel == .elite {
            entitlementLevel = .elite
        } else if newLevel == .base && entitlementLevel == .none {
            entitlementLevel = .base
        }

        if entitlementLevel.isPro {
            Task {
                await ProAudioPackStore.shared.refreshIfNeeded(isPro: true)
            }
        }
    }

    private static func levelFor(productID: String) -> EntitlementLevel {
        switch productID {
        case Self.eliteProductID: return .elite
        case Self.monthlyProductID: return .elite
        case Self.annualProductID: return .elite
        case Self.baseProductID: return .base
        default: return .none
        }
    }

    nonisolated static func entitlementOverride(forLaunchArguments args: [String]) -> EntitlementLevel? {
        if args.contains("-ui-test-elite") {
            return .elite
        }
        if args.contains("-ui-test-pro") {
            return .base
        }
        return nil
    }

    private nonisolated static func checkVerified<T>(_ result: VerificationResult<T>) throws -> T {
        switch result {
        case .unverified:
            throw StoreError.failedVerification
        case .verified(let safe):
            return safe
        }
    }

    // MARK: - Feature Gates

    static let maxSecondsFree = 300
    static let maxSecondsPro = 3600

    var maxSecondsLimit: Int {
        isPro ? Self.maxSecondsPro : Self.maxSecondsFree
    }

    var availableSounds: [SoundType] {
        isPro ? SoundType.allCases : SoundType.freeSounds
    }

    /// Hidden 8-second hold on the Pro screen headline. Works in debug and TestFlight builds, never in the App Store.
    func unlockProForDebug() async -> Bool {
#if !DEBUG
        guard await Self.isTestFlightInstall() else { return false }
#endif
        debugOverrideActive = true
        entitlementLevel = .elite
        Self.log.notice("Developer override enabled: Pro unlocked via hidden hold gesture")
        AnalyticsService.shared.markAsInternalUser()
        Task {
            await ProAudioPackStore.shared.refreshIfNeeded(isPro: true)
        }
        return true
    }

    private static func isTestFlightInstall() async -> Bool {
        let transaction = try? await checkVerified(AppTransaction.shared)
        return allowsTesterUnlock(
            environment: transaction?.environment,
            receiptName: Bundle.main.appStoreReceiptURL?.lastPathComponent
        )
    }

    /// Apple signs the environment: TestFlight installs are `.sandbox`, App Store installs are `.production`.
    /// The receipt name counts only when Apple's answer can't be read, for example offline.
    nonisolated static func allowsTesterUnlock(environment: AppStore.Environment?, receiptName: String?) -> Bool {
        if let environment { return environment == .sandbox }
        return receiptName == "sandboxReceipt"
    }
}

enum StoreError: Error {
    case failedVerification
}

enum ProPurchaseResult: String {
    case success = "success"
    case userCancelled = "user_cancelled"
    case pending = "pending"
    case productUnavailable = "product_unavailable"
    case failed = "failed"
}

enum ProRestoreResult: String {
    case restored = "restored"
    case alreadyUnlocked = "already_unlocked"
    case notFound = "not_found"
    case timedOut = "timed_out"
}

/// A tap during the launch check shares that check. A later tap always reads StoreKit again.
@MainActor
final class PurchaseRestoreLookup {
    private var active: Task<ProRestoreResult, Never>?
    private var activeID = 0
    private var pendingIDs: Set<Int> = []

    func start(_ operation: @escaping @MainActor () async -> ProRestoreResult) -> Task<ProRestoreResult, Never> {
        if let active { return active }
        activeID += 1
        let id = activeID
        pendingIDs.insert(id)
        let lookup = Task {
            let result = await operation()
            self.pendingIDs.remove(id)
            self.clear(id)
            return result
        }
        active = lookup
        return lookup
    }

    /// Waits for the shared check, but never longer than `timeout`.
    /// On timeout the next tap asks StoreKit again. The slow check keeps running, so a late answer still unlocks Pro.
    func result(
        within timeout: Duration,
        _ operation: @escaping @MainActor () async -> ProRestoreResult
    ) async -> ProRestoreResult {
        let lookup = start(operation)
        let id = activeID
        return await withCheckedContinuation { continuation in
            let answer = FirstRestoreAnswer(continuation)
            let timer = Task {
                try? await Task.sleep(for: timeout)
                // A finished check always reports its own result, even if the deadline passes right after.
                guard !Task.isCancelled, self.pendingIDs.contains(id) else { return }
                self.clear(id)
                answer.send(.timedOut)
            }
            Task {
                let result = await lookup.value
                timer.cancel()
                answer.send(result)
            }
        }
    }

    private func clear(_ id: Int) {
        if id == activeID { active = nil }
    }
}

extension Product.SubscriptionInfo {
    /// True when the store gives this buyer the first week free.
    /// StoreKit can call a buyer eligible for a plan that has no offer, so the offer itself is checked first.
    var offersFreeWeek: Bool {
        get async {
            guard let offer = introductoryOffer, offer.paymentMode == .freeTrial else { return false }
            let isOneWeek = (offer.period.unit == .day && offer.period.value == 7)
                || (offer.period.unit == .week && offer.period.value == 1)
            guard isOneWeek else { return false }
            return await isEligibleForIntroOffer
        }
    }
}

/// Resumes a continuation once, with whichever answer arrives first.
@MainActor
private final class FirstRestoreAnswer {
    private var continuation: CheckedContinuation<ProRestoreResult, Never>?

    init(_ continuation: CheckedContinuation<ProRestoreResult, Never>) {
        self.continuation = continuation
    }

    func send(_ result: ProRestoreResult) {
        continuation?.resume(returning: result)
        continuation = nil
    }
}
