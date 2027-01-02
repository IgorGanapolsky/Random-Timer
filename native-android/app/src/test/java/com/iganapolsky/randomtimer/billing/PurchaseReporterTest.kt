package com.iganapolsky.randomtimer.billing

import android.content.Context
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.runBlocking
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

@RunWith(RobolectricTestRunner::class)
class PurchaseReporterTest {
    private lateinit var prefs: SharedPreferences
    private var syncs = 0
    private var offline = false
    private val gateway =
        PurchaseReportingGateway {
            syncs++
            if (offline) error("offline")
        }

    @Before
    fun setUp() {
        prefs = ApplicationProvider.getApplicationContext<Context>().getSharedPreferences("reporter_test", Context.MODE_PRIVATE)
        prefs.edit().clear().commit()
    }

    @Test
    fun `a past buyer is reported once, also after a restart`() =
        runBlocking {
            PurchaseReporter(prefs, gateway).report(listOf("a", "b"))
            PurchaseReporter(prefs, gateway).report(listOf("b", "a"))
            assertEquals(1, syncs)
        }

    @Test
    fun `a new purchase is reported again`() =
        runBlocking {
            val reporter = PurchaseReporter(prefs, gateway)
            reporter.report(listOf("a"))
            reporter.report(listOf("a", "b"))
            assertEquals(2, syncs)
        }

    @Test
    fun `someone who bought nothing is never reported`() =
        runBlocking {
            PurchaseReporter(prefs, gateway).report(emptyList())
            assertEquals(0, syncs)
        }

    @Test
    fun `a failed report does not throw and is tried again`() =
        runBlocking {
            val reporter = PurchaseReporter(prefs, gateway)
            offline = true
            reporter.report(listOf("a"))
            offline = false
            reporter.report(listOf("a"))
            assertEquals(2, syncs)
        }

    @Test
    fun `nothing happens without a RevenueCat key`() =
        runBlocking {
            PurchaseReporter(prefs, gateway = null).report(listOf("a"))
            assertEquals(0, syncs)
        }
}
