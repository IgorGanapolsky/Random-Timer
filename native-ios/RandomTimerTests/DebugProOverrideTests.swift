import XCTest
@testable import RandomTimer

final class DebugProOverrideTests: XCTestCase {
    func testOverrideAllowedInDebugBuild() {
        XCTAssertTrue(
            ProManager.isDebugOverrideAllowed(
                isDebugBuild: true,
                receiptName: nil,
                mobileProvisionText: nil
            )
        )
    }

    func testOverrideAllowedWithTestFlightProvision() {
        XCTAssertTrue(
            ProManager.isDebugOverrideAllowed(
                isDebugBuild: false,
                receiptName: "receipt",
                mobileProvisionText: "<key>beta-reports-active</key><true/>"
            )
        )
    }

    func testOverrideAllowedWithSandboxReceipt() {
        XCTAssertTrue(
            ProManager.isDebugOverrideAllowed(
                isDebugBuild: false,
                receiptName: "sandboxReceipt",
                mobileProvisionText: nil
            )
        )
    }

    func testOverrideDeniedInAppStoreProduction() {
        XCTAssertFalse(
            ProManager.isDebugOverrideAllowed(
                isDebugBuild: false,
                receiptName: "receipt",
                mobileProvisionText: "<key>ProvisionedDevices</key>"
            )
        )
        XCTAssertFalse(
            ProManager.isDebugOverrideAllowed(
                isDebugBuild: false,
                receiptName: nil,
                mobileProvisionText: nil
            )
        )
    }
}
