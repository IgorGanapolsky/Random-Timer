package com.iganapolsky.randomtimer.ui.screens

internal object TimerSetupLayoutPolicy {
    // Compact-height policy for modern tall phones where dense controls can exceed the viewport.
    const val COMPACT_HEIGHT_THRESHOLD_DP = 780

    // Below this (a phone on its side), the title would leave no room between it and the Start button.
    const val TITLE_BAR_MIN_HEIGHT_DP = 480

    fun isCompactHeightViewport(heightDp: Int): Boolean = heightDp in 1 until COMPACT_HEIGHT_THRESHOLD_DP

    fun showsTitleBar(heightDp: Int): Boolean = heightDp >= TITLE_BAR_MIN_HEIGHT_DP
}
