package com.iganapolsky.randomtimer.analytics

import android.content.Context

/** What the user decided about sending usage data and crash reports. Nothing is sent until they agree. */
enum class UsageDataChoice {
    NOT_ASKED,
    ALLOWED,
    DECLINED,
    ;

    companion object {
        internal const val KEY = "usage_data_choice"
        const val EXTRA_SHOW_QUESTION = "show_usage_data_question"

        fun fromStored(value: String?): UsageDataChoice = entries.firstOrNull { it.name == value } ?: NOT_ASKED

        fun load(context: Context): UsageDataChoice = fromStored(prefs(context).getString(KEY, null))

        fun save(
            context: Context,
            choice: UsageDataChoice,
        ) {
            prefs(context).edit().putString(KEY, choice.name).apply()
        }

        /** Debug builds skip the question so that UI tests start on the home screen; [EXTRA_SHOW_QUESTION] brings it back. */
        fun shouldAsk(
            choice: UsageDataChoice,
            isDebugBuild: Boolean,
            requestedByTest: Boolean,
        ): Boolean = choice == NOT_ASKED && (!isDebugBuild || requestedByTest)

        private fun prefs(context: Context) =
            context.getSharedPreferences(AnalyticsService.PREFS_NAME, Context.MODE_PRIVATE)
    }
}
