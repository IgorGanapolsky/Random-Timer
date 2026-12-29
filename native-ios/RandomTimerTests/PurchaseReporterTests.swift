import StoreKit
import XCTest
@testable import RandomTimer

@MainActor
final class PurchaseReporterTests: XCTestCase {
    private let suite = "PurchaseReporterTests"
    private var defaults: UserDefaults!
    private var gateway: FakeGateway!

    override func setUp() async throws {
        defaults = UserDefaults(suiteName: suite)
        defaults.removePersistentDomain(forName: suite)
        gateway = FakeGateway()
    }

    private func makeReporter() -> PurchaseReporter {
        PurchaseReporter(gateway: gateway, defaults: defaults)
    }

    func testPastBuyerIsReportedOnceAlsoAfterARestart() async {
        await makeReporter().reportOwned { [1, 2] }
        await makeReporter().reportOwned { [2, 1] }
        XCTAssertEqual(gateway.syncs, 1)
    }

    func testNewPurchaseIsReportedAgain() async {
        let reporter = makeReporter()
        await reporter.reportOwned { [1] }
        await reporter.reportOwned { [1, 2] }
        XCTAssertEqual(gateway.syncs, 2)
    }

    func testSomeoneWhoBoughtNothingIsNeverReported() async {
        await makeReporter().reportOwned { [] }
        XCTAssertEqual(gateway.syncs, 0)
    }

    func testFailedReportIsTriedAgain() async {
        let reporter = makeReporter()
        gateway.isOffline = true
        await reporter.reportOwned { [1] }
        gateway.isOffline = false
        await reporter.reportOwned { [1] }
        XCTAssertEqual(gateway.syncs, 2)
    }

    func testPurchaseResultIsPassedOn() async {
        await makeReporter().reportPurchase(.userCancelled)
        XCTAssertEqual(gateway.records, 1)
    }

    func testNothingIsReadWithoutARevenueCatKey() async {
        let reporter = PurchaseReporter(gateway: nil, defaults: defaults)
        var didRead = false
        await reporter.reportOwned {
            didRead = true
            return [1]
        }
        XCTAssertFalse(didRead)
    }

    func testDeveloperUnlockIsNotReported() async {
        let manager = ProManager(readStoreLevel: { .none }, purchaseReporter: makeReporter())
        _ = await manager.unlockProForDebug()
        _ = await manager.restorePurchases()
        XCTAssertTrue(manager.isPro)
        XCTAssertEqual(gateway.syncs, 0)
    }
}

@MainActor
private final class FakeGateway: PurchaseReportingGateway {
    var syncs = 0
    var records = 0
    var isOffline = false

    func record(_ result: Product.PurchaseResult) async throws {
        records += 1
    }

    func syncPurchases() async throws {
        syncs += 1
        if isOffline { throw URLError(.notConnectedToInternet) }
    }
}
