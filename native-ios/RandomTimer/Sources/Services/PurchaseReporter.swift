import Foundation
import os
import RevenueCat
import StoreKit

@MainActor
protocol PurchaseReportingGateway {
    func record(_ result: Product.PurchaseResult) async throws
    func syncPurchases() async throws
}

/// Tells RevenueCat about purchases. `ProManager` alone decides who has Pro, from StoreKit.
/// RevenueCat is contacted only for people who bought something, and only when a key is set.
@MainActor
final class PurchaseReporter {
    static let shared = PurchaseReporter(gateway: RevenueCatGateway.fromInfoPlist(), defaults: .standard)

    private static let reportedKey = "revenuecat_reported_purchases"
    private static let log = Logger(subsystem: "com.iganapolsky.randomtimer", category: "billing")

    private let gateway: PurchaseReportingGateway?
    private let defaults: UserDefaults

    init(gateway: PurchaseReportingGateway?, defaults: UserDefaults) {
        self.gateway = gateway
        self.defaults = defaults
    }

    func reportPurchase(_ result: Product.PurchaseResult) async {
        guard let gateway else { return }
        do {
            try await gateway.record(result)
        } catch {
            // The next launch reports it through `reportOwned`.
            Self.log.error("PurchaseReporter: purchase not recorded: \(error)")
        }
    }

    /// Reports purchases made before RevenueCat was added, or missed while offline.
    func reportOwned(_ transactionIDs: () async -> Set<UInt64>) async {
        guard let gateway else { return }
        let fingerprint = await transactionIDs().sorted().map(String.init).joined(separator: ",")
        guard !fingerprint.isEmpty, defaults.string(forKey: Self.reportedKey) != fingerprint else { return }
        do {
            try await gateway.syncPurchases()
            defaults.set(fingerprint, forKey: Self.reportedKey)
        } catch {
            Self.log.error("PurchaseReporter: sync failed, will try again: \(error)")
        }
    }
}

@MainActor
private struct RevenueCatGateway: PurchaseReportingGateway {
    let apiKey: String

    static func fromInfoPlist() -> RevenueCatGateway? {
#if DEBUG
        return nil
#else
        guard let key = Bundle.main.object(forInfoDictionaryKey: "REVENUECAT_API_KEY") as? String,
              !key.isEmpty else { return nil }
        return RevenueCatGateway(apiKey: key)
#endif
    }

    func record(_ result: Product.PurchaseResult) async throws {
        _ = try await purchases.recordPurchase(result)
    }

    func syncPurchases() async throws {
        _ = try await purchases.syncPurchases()
    }

    private var purchases: Purchases {
        if Purchases.isConfigured { return Purchases.shared }
        return Purchases.configure(
            with: Configuration.Builder(withAPIKey: apiKey)
                // The app keeps buying and finishing transactions through its own StoreKit code.
                .with(purchasesAreCompletedBy: .myApp, storeKitVersion: .storeKit2)
                .with(automaticDeviceIdentifierCollectionEnabled: false)
                .build()
        )
    }
}
