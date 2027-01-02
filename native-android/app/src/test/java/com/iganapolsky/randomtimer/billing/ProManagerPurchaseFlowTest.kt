package com.iganapolsky.randomtimer.billing

import android.app.Activity
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import com.android.billingclient.api.AcknowledgePurchaseResponseListener
import com.android.billingclient.api.BillingClient
import com.android.billingclient.api.BillingClient.BillingResponseCode
import com.android.billingclient.api.BillingClientStateListener
import com.android.billingclient.api.BillingResult
import com.android.billingclient.api.ProductDetails
import com.android.billingclient.api.ProductDetailsResponseListener
import com.android.billingclient.api.Purchase
import com.android.billingclient.api.PurchasesResponseListener
import com.android.billingclient.api.PurchasesUpdatedListener
import com.android.billingclient.api.QueryProductDetailsResult
import com.android.billingclient.api.QueryPurchasesParams
import com.iganapolsky.randomtimer.BuildConfig
import com.iganapolsky.randomtimer.analytics.AnalyticsService
import com.iganapolsky.randomtimer.domain.model.EntitlementLevel
import com.iganapolsky.randomtimer.service.ProAudioPackStore
import io.mockk.coVerify
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkAll
import io.mockk.verify
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import org.json.JSONArray
import org.json.JSONObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/**
 * Buys, restores and loses Pro against a stand-in for Google Play (no real store, no money).
 * These prove the app's own purchase code. They say nothing about the products in Play Console.
 */
@RunWith(RobolectricTestRunner::class)
class ProManagerPurchaseFlowTest {
    private val context: Context = ApplicationProvider.getApplicationContext()
    private val client = mockk<BillingClient>(relaxed = true)
    private var ownedInApp = listOf<Purchase>()
    private var ownedSubs = listOf<Purchase>()
    private var queryCode = BillingResponseCode.OK
    private val acknowledged = mutableListOf<String>()
    private val reporter = mockk<PurchaseReporter>(relaxed = true)
    private lateinit var updates: PurchasesUpdatedListener

    @Before
    fun setUp() {
        context.getSharedPreferences("pro_prefs", Context.MODE_PRIVATE).edit().clear().commit()
        mockkStatic(BillingClient::class)
        val builder = mockk<BillingClient.Builder>()
        every { BillingClient.newBuilder(any()) } returns builder
        every { builder.setListener(any()) } answers {
            updates = firstArg()
            builder
        }
        every { builder.enablePendingPurchases(any()) } returns builder
        every { builder.build() } returns client
        every { client.isReady } returns true
        every { client.isFeatureSupported(any()) } returns result(BillingResponseCode.OK)
        every { client.launchBillingFlow(any(), any()) } returns result(BillingResponseCode.OK)
        every { client.startConnection(any()) } answers {
            firstArg<BillingClientStateListener>().onBillingSetupFinished(result(BillingResponseCode.OK))
        }
        every { client.queryPurchasesAsync(any<QueryPurchasesParams>(), any()) } answers {
            val owned = if (productType(firstArg()) == BillingClient.ProductType.INAPP) ownedInApp else ownedSubs
            val answer = if (queryCode == BillingResponseCode.OK) owned else emptyList()
            secondArg<PurchasesResponseListener>().onQueryPurchasesResponse(result(queryCode), answer)
        }
        every { client.acknowledgePurchase(any(), any()) } answers {
            acknowledged += firstArg<com.android.billingclient.api.AcknowledgePurchaseParams>().purchaseToken
            secondArg<AcknowledgePurchaseResponseListener>().onAcknowledgePurchaseResponse(result(BillingResponseCode.OK))
        }
        val catalog = catalog()
        every { client.queryProductDetailsAsync(any(), any()) } answers {
            secondArg<ProductDetailsResponseListener>().onProductDetailsResponse(result(BillingResponseCode.OK), catalog)
        }
    }

    @After
    fun tearDown() = unmockkAll()

    @Test
    fun `every plan loads with its store price`() =
        runBlocking {
            val manager = launchApp()
            assertEquals(
                setOf(ProManager.BASE_PRODUCT_ID, ProManager.ELITE_PRODUCT_ID, ProManager.MONTHLY_PRODUCT_ID),
                manager.availablePaywallProductIds(),
            )
            assertEquals("US$4.98", manager.getFormattedPrice(ProManager.BASE_PRODUCT_ID))
            assertEquals("US$29.98", manager.getFormattedPrice(ProManager.ELITE_PRODUCT_ID))
            assertEquals("US$3.98", manager.getFormattedMonthlyPrice())
        }

    @Test
    fun `prices fall back to the US store prices when Play sends none`() =
        runBlocking {
            every { client.queryProductDetailsAsync(any(), any()) } answers {
                val empty =
                    mockk<QueryProductDetailsResult> {
                        every { productDetailsList } returns emptyList()
                        every { unfetchedProductList } returns emptyList()
                    }
                secondArg<ProductDetailsResponseListener>().onProductDetailsResponse(result(BillingResponseCode.OK), empty)
            }
            val manager = launchApp()
            assertEquals("$59.99", manager.getFormattedPrice(ProManager.BASE_PRODUCT_ID))
            assertEquals("$29.99", manager.getFormattedPrice(ProManager.ELITE_PRODUCT_ID))
            assertEquals("$3.99", manager.getFormattedMonthlyPrice())
        }

    @Test
    fun `buying lifetime unlocks Pro, is acknowledged and survives a restart`() =
        buyAndRestart(ProManager.BASE_PRODUCT_ID, EntitlementLevel.BASE)

    @Test
    fun `buying annual unlocks Pro, is acknowledged and survives a restart`() =
        buyAndRestart(ProManager.ELITE_PRODUCT_ID, EntitlementLevel.ELITE)

    @Test
    fun `buying monthly unlocks Pro, is acknowledged and survives a restart`() =
        buyAndRestart(ProManager.MONTHLY_PRODUCT_ID, EntitlementLevel.ELITE)

    @Test
    fun `cancelled and failed purchases keep Pro locked`() {
        val manager = launchApp()
        for (code in listOf(BillingResponseCode.USER_CANCELED, BillingResponseCode.ERROR, BillingResponseCode.NETWORK_ERROR)) {
            updates.onPurchasesUpdated(result(code), null)
            assertEquals(EntitlementLevel.NONE, manager.entitlementLevel.value)
        }
    }

    @Test
    fun `a pending payment keeps Pro locked`() {
        val manager = launchApp()
        updates.onPurchasesUpdated(
            result(BillingResponseCode.OK),
            mutableListOf(purchase(ProManager.BASE_PRODUCT_ID, pending = true)),
        )
        assertEquals(EntitlementLevel.NONE, manager.entitlementLevel.value)
        assertTrue(acknowledged.isEmpty())
    }

    @Test
    fun `restore finds an earlier purchase, and nothing when there is none`() =
        runBlocking {
            val manager = launchApp()
            assertEquals(ProRestoreResult.NOT_FOUND, manager.restorePurchasesFromPaywall("test"))
            ownedInApp = listOf(purchase(ProManager.BASE_PRODUCT_ID, acknowledged = true))
            assertEquals(ProRestoreResult.RESTORED, manager.restorePurchasesFromPaywall("test"))
            assertEquals(EntitlementLevel.BASE, manager.entitlementLevel.value)
        }

    @Test
    fun `a payment that finished while the app was closed is acknowledged on the next launch`() {
        // Google refunds a purchase that is not acknowledged within three days.
        ownedInApp = listOf(purchase(ProManager.BASE_PRODUCT_ID, acknowledged = false))
        val manager = launchApp()
        assertEquals(EntitlementLevel.BASE, manager.entitlementLevel.value)
        assertEquals(listOf("token-${ProManager.BASE_PRODUCT_ID}"), acknowledged)
    }

    @Test
    fun `a Play error during restore does not take Pro away`() =
        runBlocking {
            ownedInApp = listOf(purchase(ProManager.BASE_PRODUCT_ID, acknowledged = true))
            val manager = launchApp()
            assertEquals(EntitlementLevel.BASE, manager.entitlementLevel.value)
            queryCode = BillingResponseCode.NETWORK_ERROR
            assertEquals(ProRestoreResult.FAILED, manager.restorePurchasesFromPaywall("test"))
            assertEquals(EntitlementLevel.BASE, manager.entitlementLevel.value)
        }

    @Test
    fun `a paying user keeps Pro when Play cannot answer at launch`() {
        ownedSubs = listOf(purchase(ProManager.ELITE_PRODUCT_ID, acknowledged = true))
        assertEquals(EntitlementLevel.ELITE, launchApp().entitlementLevel.value)
        queryCode = BillingResponseCode.SERVICE_UNAVAILABLE
        assertEquals(EntitlementLevel.ELITE, launchApp().entitlementLevel.value)
    }

    @Test
    fun `buying something already owned unlocks it`() {
        val manager = launchApp()
        ownedInApp = listOf(purchase(ProManager.BASE_PRODUCT_ID, acknowledged = true))
        updates.onPurchasesUpdated(result(BillingResponseCode.ITEM_ALREADY_OWNED), null)
        assertEquals(EntitlementLevel.BASE, manager.entitlementLevel.value)
    }

    @Test
    fun `the hidden holds unlock Pro in debug builds only`() {
        val manager = launchApp()
        manager.forcePro()
        assertEquals(BuildConfig.DEBUG, manager.entitlementLevel.value.isPro)
        assertEquals(BuildConfig.DEBUG, manager.unlockProForDebug("test"))
        assertEquals(BuildConfig.DEBUG, manager.entitlementLevel.value.isPro)
    }

    @Test
    fun `the 8 second hold is not saved as a purchase`() {
        val manager = launchApp()
        assertTrue(manager.unlockProForDebug("test"))
        assertEquals(EntitlementLevel.ELITE, manager.entitlementLevel.value)
        assertEquals(EntitlementLevel.NONE, ProEntitlementSnapshot.readLevel(context))
    }

    @Test
    fun `a refund or an ended subscription removes Pro on the next launch`() {
        ownedSubs = listOf(purchase(ProManager.ELITE_PRODUCT_ID, acknowledged = true))
        launchApp()
        ownedSubs = emptyList()
        assertEquals(EntitlementLevel.NONE, launchApp().entitlementLevel.value)
    }

    @Test
    fun `purchases are reported, and the 8 second hold is not`() {
        val manager = launchApp()
        manager.unlockProForDebug("test")
        coVerify(exactly = 0) { reporter.report(match { it.isNotEmpty() }) }
        updates.onPurchasesUpdated(result(BillingResponseCode.OK), mutableListOf(purchase(ProManager.BASE_PRODUCT_ID)))
        coVerify(exactly = 1) { reporter.report(listOf("token-${ProManager.BASE_PRODUCT_ID}")) }
    }

    @Test
    fun `a past buyer is reported on launch`() {
        ownedInApp = listOf(purchase(ProManager.BASE_PRODUCT_ID, acknowledged = true))
        launchApp()
        coVerify(exactly = 1) { reporter.report(listOf("token-${ProManager.BASE_PRODUCT_ID}")) }
    }

    private fun buyAndRestart(
        productId: String,
        level: EntitlementLevel,
    ) = runBlocking {
        val manager = launchApp()
        assertTrue(manager.launchPurchase(mockk<Activity>(relaxed = true), productId, "test"))
        verify { client.launchBillingFlow(any(), any()) }
        updates.onPurchasesUpdated(result(BillingResponseCode.OK), mutableListOf(purchase(productId)))
        assertEquals(level, manager.entitlementLevel.value)
        assertEquals(listOf("token-$productId"), acknowledged)

        val owned = listOf(purchase(productId, acknowledged = true))
        if (productId == ProManager.BASE_PRODUCT_ID) ownedInApp = owned else ownedSubs = owned
        assertEquals(level, launchApp().entitlementLevel.value)
    }

    private fun launchApp() =
        ProManager(
            context,
            mockk<AnalyticsService>(relaxed = true),
            mockk<ProAudioPackStore>(relaxed = true),
            CoroutineScope(Dispatchers.Unconfined),
            reporter,
        )

    private fun result(code: Int): BillingResult = BillingResult.newBuilder().setResponseCode(code).setDebugMessage("").build()

    private fun purchase(
        productId: String,
        acknowledged: Boolean = false,
        pending: Boolean = false,
    ) = Purchase(
        JSONObject()
            .put("productIds", JSONArray(listOf(productId)))
            .put("purchaseToken", "token-$productId")
            .put("purchaseState", if (pending) 4 else 0)
            .put("acknowledged", acknowledged)
            .toString(),
        "signature",
    )

    /** The params class has no public getter for the type; it holds it in its only text field. */
    private fun productType(params: QueryPurchasesParams): String =
        params.javaClass.declaredFields
            .first { it.type == String::class.java }
            .apply { isAccessible = true }
            .get(params) as String

    private fun catalog(): QueryProductDetailsResult {
        val lifetime = mockk<ProductDetails>(relaxed = true)
        every { lifetime.productId } returns ProManager.BASE_PRODUCT_ID
        every { lifetime.productType } returns BillingClient.ProductType.INAPP
        every { lifetime.oneTimePurchaseOfferDetails!!.formattedPrice } returns "US$4.98"
        val details =
            listOf(
                lifetime,
                subscription(ProManager.ELITE_PRODUCT_ID, "P1Y", "US$29.98"),
                subscription(ProManager.MONTHLY_PRODUCT_ID, "P1M", "US$3.98"),
            )
        return mockk {
            every { productDetailsList } returns details
            every { unfetchedProductList } returns emptyList()
        }
    }

    private fun subscription(
        id: String,
        period: String,
        price: String,
    ): ProductDetails {
        val phase = mockk<ProductDetails.PricingPhase>(relaxed = true)
        every { phase.billingPeriod } returns period
        every { phase.formattedPrice } returns price
        every { phase.priceAmountMicros } returns 1_000_000L
        val offer = mockk<ProductDetails.SubscriptionOfferDetails>(relaxed = true)
        every { offer.offerToken } returns "offer-$id"
        every { offer.pricingPhases.pricingPhaseList } returns listOf(phase)
        return mockk(relaxed = true) {
            every { productId } returns id
            every { productType } returns BillingClient.ProductType.SUBS
            every { subscriptionOfferDetails } returns listOf(offer)
        }
    }
}
