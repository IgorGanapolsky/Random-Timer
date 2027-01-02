package com.iganapolsky.randomtimer.billing

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ProManagerDebugUnlockGuardTest {
    @Test
    fun `canUseDebugUnlock returns true in debug builds`() {
        assertTrue(ProManager.canUseDebugUnlock(isDebugBuild = true))
    }

    @Test
    fun `canUseDebugUnlock returns false in store builds`() {
        assertFalse(ProManager.canUseDebugUnlock(isDebugBuild = false))
    }

    @Test
    fun `the 8 second hold works in debug and tester builds but never in store builds`() {
        assertTrue(ProManager.canUseTesterUnlock(isDebugBuild = true, isTesterBuild = false))
        assertTrue(ProManager.canUseTesterUnlock(isDebugBuild = false, isTesterBuild = true))
        assertFalse(ProManager.canUseTesterUnlock(isDebugBuild = false, isTesterBuild = false))
    }

    @Test
    fun `auto restore applies when debug override inactive`() {
        assertTrue(ProManager.shouldApplyAutoRestoreEntitlement(debugOverrideActive = false))
    }

    @Test
    fun `auto restore skips when debug override active`() {
        assertFalse(ProManager.shouldApplyAutoRestoreEntitlement(debugOverrideActive = true))
    }
}
