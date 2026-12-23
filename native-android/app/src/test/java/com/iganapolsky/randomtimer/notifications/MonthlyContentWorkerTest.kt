package com.iganapolsky.randomtimer.notifications

import android.app.NotificationManager
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import androidx.work.ListenableWorker
import androidx.work.WorkerParameters
import androidx.work.testing.TestListenableWorkerBuilder
import io.mockk.every
import io.mockk.mockk
import io.mockk.mockkStatic
import io.mockk.unmockkStatic
import kotlinx.coroutines.runBlocking
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import java.util.Calendar
import java.util.GregorianCalendar

@RunWith(RobolectricTestRunner::class)
class MonthlyContentWorkerTest {

    private lateinit var context: Context

    @Before
    fun setup() {
        context = ApplicationProvider.getApplicationContext()
    }

    @After
    fun tearDown() {
        unmockkStatic(Calendar::class)
    }

    @Test
    fun `Android can create the worker by itself`() = runBlocking {
        // WorkManager only looks for a (Context, WorkerParameters) constructor.
        val worker = TestListenableWorkerBuilder.from(context, MonthlyContentWorker::class.java).build()

        assertEquals(ListenableWorker.Result.success(), worker.doWork())
    }

    @Test
    fun `a pack from this month is announced on the 1st`() = runBlocking {
        runWorkerOn(GregorianCalendar(2026, Calendar.MAY, 1), releaseMonth = "2026-05")

        assertEquals(listOf("New Audio Drops for May 2026"), shownTitles())
    }

    @Test
    fun `a pack from an earlier month is not announced as new`() = runBlocking {
        runWorkerOn(GregorianCalendar(2027, Calendar.JANUARY, 1), releaseMonth = "2026-07")

        assertEquals(emptyList<String>(), shownTitles())
    }

    @Test
    fun `a pack from the same month a year ago is not announced as new`() = runBlocking {
        runWorkerOn(GregorianCalendar(2027, Calendar.JULY, 1), releaseMonth = "2026-07")

        assertEquals(emptyList<String>(), shownTitles())
    }

    @Test
    fun `doWork skips notification when not Pro`() = runBlocking {
        mockkStatic(Calendar::class)
        val calendar = mockk<Calendar>()
        every { Calendar.getInstance() } returns calendar
        every { calendar.get(Calendar.DAY_OF_MONTH) } returns 1

        val worker =
            MonthlyContentWorker(
                context,
                mockk(relaxed = true),
                isProProvider = { false },
                releaseMonthProvider = { "2026-05" },
            )
        val result = worker.doWork()

        assertEquals(ListenableWorker.Result.success(), result)
        val notificationManager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        assertEquals(0, Shadows.shadowOf(notificationManager).size())
    }

    @Test
    fun `doWork does not notify on non-first day`() = runBlocking {
        mockkStatic(Calendar::class)
        val calendar = mockk<Calendar>()
        every { Calendar.getInstance() } returns calendar
        every { calendar.get(Calendar.DAY_OF_MONTH) } returns 15

        val worker =
            MonthlyContentWorker(
                context,
                mockk(relaxed = true),
                isProProvider = { true },
                releaseMonthProvider = { "2026-05" },
            )
        val result = worker.doWork()

        assertEquals(ListenableWorker.Result.success(), result)
        val notificationManager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        assertEquals(0, Shadows.shadowOf(notificationManager).size())
    }

    private suspend fun runWorkerOn(
        today: Calendar,
        releaseMonth: String,
    ) {
        val worker =
            MonthlyContentWorker(
                context,
                mockk(relaxed = true),
                calendarProvider = { today },
                isProProvider = { true },
                releaseMonthProvider = { releaseMonth },
            )

        assertEquals(ListenableWorker.Result.success(), worker.doWork())
    }

    private fun shownTitles(): List<String?> {
        val manager = context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        return Shadows.shadowOf(manager).allNotifications.map { it.extras.getString("android.title") }
    }
}
