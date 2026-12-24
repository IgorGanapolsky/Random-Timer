import StoreKit
import StoreKitTest
import XCTest
@testable import RandomTimer

/// Buys, restores and loses Pro against Apple's local test store (no real store, no money).
/// These prove the app's own purchase code. They say nothing about the products in App Store Connect.
@MainActor
final class StoreKitPurchaseTests: XCTestCase {
    private var session: SKTestSession!

    override func setUp() async throws {
        let config = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("RandomTimer/StoreKit/RandomTimer.storekit")
        session = try SKTestSession(contentsOf: config)
        session.resetToDefaultState()
        session.disableDialogs = true
        session.clearTransactions()
        // The test store clears the last test's purchases a moment later.
        for _ in 0..<100 where await hasEntitlement() { try await Task.sleep(for: .milliseconds(100)) }
    }

    override func tearDown() async throws {
        session?.resetToDefaultState()
        session?.clearTransactions()
        session = nil
    }

    func testEveryPlanLoadsWithItsStorePrice() async {
        let manager = ProManager()
        await manager.fetchProduct()
        XCTAssertEqual(Set(manager.products.map(\.id)), ProManager.productIDs)
        XCTAssertEqual(manager.formattedPrice(for: ProManager.baseProductID), "$4.99")
        XCTAssertEqual(manager.formattedPrice(for: ProManager.monthlyProductID), "$3.99")
        XCTAssertEqual(manager.formattedPrice(for: ProManager.annualProductID), "$29.99")
    }

    func testAPlanWithoutAFreeTrialIsNotSoldAsOne() async throws {
        let products = try await Product.products(for: [ProManager.annualProductID, ProManager.monthlyProductID])
        XCTAssertEqual(products.count, 2)
        for product in products {
            let offersFreeWeek = await product.subscription?.offersFreeWeek
            XCTAssertEqual(offersFreeWeek, false, product.id)
        }
    }

    func testBuyingLifetimeUnlocksProAndSurvivesRestart() async {
        await assertPurchaseUnlocksAndSurvivesRestart(ProManager.baseProductID, level: .base)
    }

    func testBuyingAnnualUnlocksProAndSurvivesRestart() async {
        await assertPurchaseUnlocksAndSurvivesRestart(ProManager.annualProductID, level: .elite)
    }

    func testBuyingMonthlyUnlocksProAndSurvivesRestart() async {
        await assertPurchaseUnlocksAndSurvivesRestart(ProManager.monthlyProductID, level: .elite)
    }

    func testRestoreWithoutAPurchaseFindsNothing() async {
        let manager = ProManager()
        let result = await manager.restorePurchases(timeout: .seconds(20))
        XCTAssertEqual(result, .notFound)
        XCTAssertFalse(manager.isPro)
    }

    func testFailedPurchaseKeepsProLockedAndCanBeRetried() async throws {
        let manager = ProManager()
        await manager.fetchProduct()
        try await session.setSimulatedError(.generic(.networkError(URLError(.notConnectedToInternet))), forAPI: .purchase)
        let failed = await manager.purchase(productID: ProManager.baseProductID)
        XCTAssertEqual(failed, .failed)
        XCTAssertFalse(manager.isPro)

        // Clearing the simulated error isn't enough: the test store keeps failing until it is reset.
        session.resetToDefaultState()
        session.disableDialogs = true
        let retried = await manager.purchase(productID: ProManager.baseProductID)
        XCTAssertEqual(retried, .success)
        XCTAssertTrue(manager.isPro)
    }

    func testPendingPurchaseUnlocksOnlyAfterApproval() async throws {
        session.askToBuyEnabled = true
        let manager = ProManager()
        await manager.fetchProduct()
        let result = await manager.purchase(productID: ProManager.baseProductID)
        XCTAssertEqual(result, .pending)
        XCTAssertFalse(manager.isPro)

        let pending = try XCTUnwrap(session.allTransactions().first { $0.pendingAskToBuyConfirmation })
        try session.approveAskToBuyTransaction(identifier: pending.identifier)
        let unlocked = await waitUntil { manager.isPro }
        XCTAssertTrue(unlocked, "Approving the purchase must unlock Pro without a restart")
    }

    func testRefundRemovesPro() async throws {
        let manager = ProManager()
        _ = await manager.purchase(productID: ProManager.baseProductID)
        XCTAssertTrue(manager.isPro)

        let bought = try XCTUnwrap(session.allTransactions().first)
        try session.refundTransaction(identifier: bought.identifier)
        let locked = await waitUntil { !manager.isPro }
        XCTAssertTrue(locked, "A refund must lock Pro again")
    }

    func testExpiredSubscriptionIsNotRestored() async throws {
        let manager = ProManager()
        _ = await manager.purchase(productID: ProManager.annualProductID)
        XCTAssertTrue(manager.isElite)

        let bought = try XCTUnwrap(session.allTransactions().first)
        try session.disableAutoRenewForTransaction(identifier: bought.identifier)
        try session.expireSubscription(productIdentifier: ProManager.annualProductID)
        // The test store needs a moment to pass the change on to the app.
        for _ in 0..<100 where await hasEntitlement() { try await Task.sleep(for: .milliseconds(100)) }
        let relaunched = ProManager()
        let result = await relaunched.restorePurchases(timeout: .seconds(20))
        XCTAssertEqual(result, .notFound)
        XCTAssertFalse(relaunched.isPro)
    }

    // MARK: - Helpers

    private func assertPurchaseUnlocksAndSurvivesRestart(
        _ productID: String,
        level: RandomTimer.EntitlementLevel,
        file: StaticString = #filePath,
        line: UInt = #line
    ) async {
        let manager = ProManager()
        let result = await manager.purchase(productID: productID)
        XCTAssertEqual(result, .success, file: file, line: line)
        XCTAssertEqual(manager.entitlementLevel, level, file: file, line: line)

        // A new manager starts locked and reads StoreKit, as the app does when it is opened again.
        let relaunched = ProManager()
        let restored = await waitUntil { relaunched.isPro }
        XCTAssertTrue(restored, "Pro must come back by itself after a restart", file: file, line: line)
        XCTAssertEqual(relaunched.entitlementLevel, level, file: file, line: line)
        let tapped = await relaunched.restorePurchases(timeout: .seconds(20))
        XCTAssertEqual(tapped, .alreadyUnlocked, file: file, line: line)
    }

    private func hasEntitlement() async -> Bool {
        for await _ in Transaction.currentEntitlements { return true }
        return false
    }

    private func waitUntil(_ condition: () -> Bool) async -> Bool {
        for _ in 0..<100 {
            if condition() { return true }
            try? await Task.sleep(for: .milliseconds(100))
        }
        return condition()
    }
}

/// Scratch only: finds what lets a purchase through again after a simulated failure.
@MainActor
final class RetryDiag: XCTestCase {
    private func make() throws -> SKTestSession {
        let config = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("RandomTimer/StoreKit/RandomTimer.storekit")
        let s = try SKTestSession(contentsOf: config)
        s.resetToDefaultState(); s.disableDialogs = true; s.clearTransactions()
        return s
    }
    private func buy(_ tag: String) async {
        do {
            let p = try await Product.products(for: [ProManager.baseProductID])
            guard let p = p.first else { print("DIAG \(tag) no product"); return }
            let r = try await p.purchase()
            print("DIAG \(tag) result", String(describing: r).prefix(60))
        } catch { print("DIAG \(tag) error", String(reflecting: error).prefix(500)) }
    }
    func testNetworkError() async throws {
        var s = try make()
        await buy("net0-clean"); s.clearTransactions()
        try await s.setSimulatedError(.generic(.networkError(URLError(.notConnectedToInternet))), forAPI: .purchase)
        await buy("net1-failing")
        try await s.setSimulatedError(nil, forAPI: .purchase)
        print("DIAG simulated now", String(describing: await s.simulatedError(forAPI: .purchase)))
        await buy("net2-cleared")
        try await Task.sleep(for: .seconds(3)); await buy("net3-after3s")
        s.resetToDefaultState(); s.disableDialogs = true; await buy("net4-reset")
        s = try make(); await buy("net5-newsession")
    }
    func testPurchaseError() async throws {
        let s = try make()
        try await s.setSimulatedError(.purchase(.productUnavailable), forAPI: .purchase)
        await buy("pur1-failing")
        try await s.setSimulatedError(nil, forAPI: .purchase)
        await buy("pur2-cleared")
    }
    func testUnknownError() async throws {
        let s = try make()
        try await s.setSimulatedError(.generic(.unknown), forAPI: .purchase)
        await buy("unk1-failing")
        try await s.setSimulatedError(nil, forAPI: .purchase)
        await buy("unk2-cleared")
    }
}
