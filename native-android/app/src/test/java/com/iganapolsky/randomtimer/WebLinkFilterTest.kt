package com.iganapolsky.randomtimer

import android.content.Context
import android.content.Intent
import android.net.Uri
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/** Which website links Android may open in the app instead of a browser. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [30], application = android.app.Application::class)
class WebLinkFilterTest {
    private fun appOpens(path: String): Boolean {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val intent =
            Intent(Intent.ACTION_VIEW, Uri.parse("https://igorganapolsky.github.io/Random-Timer$path"))
                .addCategory(Intent.CATEGORY_BROWSABLE)
        return context.packageManager
            .queryIntentActivities(intent, 0)
            .any { it.activityInfo.packageName == context.packageName }
    }

    @Test
    fun `privacy and terms pages open in a browser`() {
        listOf("/privacy-policy/", "/eula/", "/support/").forEach { assertFalse(it, appOpens(it)) }
    }

    @Test
    fun `campaign links still open the app`() {
        listOf("", "/", "/download", "/download/?utm_source=site").forEach { assertTrue(it, appOpens(it)) }
    }
}
