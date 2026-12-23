package com.iganapolsky.randomtimer.ui.screens

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ActiveTimerLayoutPolicyTest {
    private fun circle(available: Float) =
        ActiveTimerLayoutPolicy.circleSizeDp(
            availableHeightDp = available,
            reservedHeightDp = 180f,
            preferredDp = ActiveTimerLayoutPolicy.PORTRAIT_CIRCLE_DP,
        )

    @Test
    fun `circle keeps its full size when there is room`() {
        assertEquals(280f, circle(available = 700f), 0f)
    }

    @Test
    fun `circle shrinks to what is left on a short screen`() {
        assertEquals(200f, circle(available = 380f), 0f)
    }

    @Test
    fun `circle never shrinks below a readable size`() {
        assertEquals(120f, circle(available = 200f), 0f)
    }

    @Test
    fun `only short screens use compact spacing`() {
        assertTrue(ActiveTimerLayoutPolicy.usesCompactSpacing(520f))
        assertFalse(ActiveTimerLayoutPolicy.usesCompactSpacing(780f))
    }
}
