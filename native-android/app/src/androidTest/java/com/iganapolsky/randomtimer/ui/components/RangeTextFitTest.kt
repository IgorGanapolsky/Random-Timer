package com.iganapolsky.randomtimer.ui.components

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.width
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsNode
import androidx.compose.ui.semantics.getOrNull
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.test.ext.junit.runners.AndroidJUnit4
import com.iganapolsky.randomtimer.ui.theme.RandomTimerTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith

@RunWith(AndroidJUnit4::class)
class RangeTextFitTest {
    @get:Rule
    val composeRule = createComposeRule()

    private val ranges = listOf("5s - 30s", "15s - 1m", "30s - 2m", "1:30 - 4:45", "12:30 - 45:15", "10m - 1h")

    @Test
    fun wholeRangeIsReadableInTheSmallestCircle() {
        // The smallest circle is 120 dp: 96 dp inside its padding, of which the text gets 82%.
        show(width = 78.dp)

        ranges.forEach { range ->
            val layout = layoutOf(range)
            assertFalse("\"$range\" is cut off", layout.isLineEllipsized(0) || layout.hasVisualOverflow)
        }
    }

    @Test
    fun rangeKeepsItsFullSizeInTheUprightCircle() {
        show(width = 210.dp)

        assertEquals(32.sp, layoutOf("5s - 30s").layoutInput.style.fontSize)
    }

    private fun show(width: Dp) {
        composeRule.setContent {
            RandomTimerTheme {
                Column(modifier = Modifier.width(width)) {
                    ranges.forEach { RangeText(text = it, color = Color.White) }
                }
            }
        }
    }

    private fun layoutOf(text: String): TextLayoutResult {
        val node: SemanticsNode = composeRule.onNodeWithText(text).fetchSemanticsNode()
        val results = mutableListOf<TextLayoutResult>()
        composeRule.runOnUiThread {
            node.config.getOrNull(SemanticsActions.GetTextLayoutResult)?.action?.invoke(results)
        }
        return results.first()
    }
}
