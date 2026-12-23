package com.iganapolsky.randomtimer.ui.screens

/** Sizes the timer circle from the space left over, so the buttons and text below it always fit. */
internal object ActiveTimerLayoutPolicy {
    const val PORTRAIT_CIRCLE_DP = 280f
    const val LANDSCAPE_CIRCLE_DP = 220f
    private const val MIN_CIRCLE_DP = 120f
    private const val COMPACT_HEIGHT_DP = 600f

    fun usesCompactSpacing(availableHeightDp: Float): Boolean = availableHeightDp < COMPACT_HEIGHT_DP

    fun circleSizeDp(
        availableHeightDp: Float,
        reservedHeightDp: Float,
        preferredDp: Float,
    ): Float = (availableHeightDp - reservedHeightDp).coerceIn(MIN_CIRCLE_DP, preferredDp)
}
