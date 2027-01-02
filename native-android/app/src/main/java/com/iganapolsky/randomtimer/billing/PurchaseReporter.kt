package com.iganapolsky.randomtimer.billing

import android.content.Context
import android.content.SharedPreferences
import android.util.Log
import com.iganapolsky.randomtimer.BuildConfig
import com.revenuecat.purchases.Purchases
import com.revenuecat.purchases.PurchasesAreCompletedBy
import com.revenuecat.purchases.PurchasesConfiguration
import com.revenuecat.purchases.awaitSyncPurchases
import dagger.hilt.android.qualifiers.ApplicationContext
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.security.MessageDigest
import javax.inject.Inject
import javax.inject.Singleton

fun interface PurchaseReportingGateway {
    suspend fun syncPurchases()
}

/**
 * Tells RevenueCat about purchases. [ProManager] alone decides who has Pro, from Google Play.
 * RevenueCat is contacted only for people who bought something, and only when a key is set.
 */
@Singleton
class PurchaseReporter internal constructor(
    private val prefs: SharedPreferences,
    private val gateway: PurchaseReportingGateway?,
) {
    @Inject
    constructor(
        @ApplicationContext context: Context,
    ) : this(
        context.getSharedPreferences("purchase_reporter", Context.MODE_PRIVATE),
        BuildConfig.REVENUECAT_API_KEY
            .takeIf { it.isNotBlank() && !BuildConfig.DEBUG }
            ?.let { RevenueCatGateway(context, it) },
    )

    private val mutex = Mutex()

    suspend fun report(purchaseTokens: List<String>) {
        if (gateway == null || purchaseTokens.isEmpty()) return
        mutex.withLock {
            val fingerprint = fingerprint(purchaseTokens)
            if (prefs.getString(KEY_REPORTED, null) == fingerprint) return
            try {
                gateway.syncPurchases()
                prefs.edit().putString(KEY_REPORTED, fingerprint).apply()
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                Log.w("PurchaseReporter", "RevenueCat sync failed, will try again: ${e.message}")
            }
        }
    }

    private fun fingerprint(tokens: List<String>): String =
        MessageDigest
            .getInstance("SHA-256")
            .digest(tokens.sorted().joinToString("\n").toByteArray())
            .joinToString("") { "%02x".format(it) }

    private companion object {
        const val KEY_REPORTED = "reported_purchases"
    }
}

private class RevenueCatGateway(
    private val context: Context,
    private val apiKey: String,
) : PurchaseReportingGateway {
    override suspend fun syncPurchases() {
        if (!Purchases.isConfigured) {
            Purchases.configure(
                PurchasesConfiguration
                    .Builder(context, apiKey)
                    // The app keeps buying and acknowledging through its own Google Play code.
                    .purchasesAreCompletedBy(PurchasesAreCompletedBy.MY_APP)
                    .automaticDeviceIdentifierCollectionEnabled(false)
                    .build(),
            )
        }
        Purchases.sharedInstance.awaitSyncPurchases()
    }
}
