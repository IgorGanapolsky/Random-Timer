package com.iganapolsky.randomtimer.analytics

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class UsageDataChoiceTest {
    @Test
    fun `no stored answer means the user was not asked`() {
        assertEquals(UsageDataChoice.NOT_ASKED, UsageDataChoice.fromStored(null))
        assertEquals(UsageDataChoice.NOT_ASKED, UsageDataChoice.fromStored("something else"))
    }

    @Test
    fun `stored answers are read back`() {
        assertEquals(UsageDataChoice.ALLOWED, UsageDataChoice.fromStored("ALLOWED"))
        assertEquals(UsageDataChoice.DECLINED, UsageDataChoice.fromStored("DECLINED"))
    }

    @Test
    fun `store builds ask until the user answers`() {
        assertTrue(UsageDataChoice.shouldAsk(UsageDataChoice.NOT_ASKED, isDebugBuild = false, requestedByTest = false))
        assertFalse(UsageDataChoice.shouldAsk(UsageDataChoice.ALLOWED, isDebugBuild = false, requestedByTest = false))
        assertFalse(UsageDataChoice.shouldAsk(UsageDataChoice.DECLINED, isDebugBuild = false, requestedByTest = false))
    }

    @Test
    fun `debug builds ask only when a test requests it`() {
        assertFalse(UsageDataChoice.shouldAsk(UsageDataChoice.NOT_ASKED, isDebugBuild = true, requestedByTest = false))
        assertTrue(UsageDataChoice.shouldAsk(UsageDataChoice.NOT_ASKED, isDebugBuild = true, requestedByTest = true))
    }
}
