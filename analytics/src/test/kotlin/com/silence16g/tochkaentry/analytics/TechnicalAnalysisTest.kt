package com.silence16g.tochkaentry.analytics

import kotlin.test.Test
import kotlin.test.assertEquals
import kotlin.test.assertNotNull
import kotlin.test.assertNull
import kotlin.test.assertTrue

class TechnicalAnalysisTest {
    @Test
    fun insufficientHistoryDoesNotInventValues() {
        val result = TechnicalAnalysis.analyze(listOf(candle(1, 1.0, 1.1, 0.9, 1.0)))

        assertNull(result.rsi)
        assertNull(result.macd)
        assertNull(result.ema)
        assertNull(result.atr)
        assertTrue(result.unavailable.containsKey("RSI"))
    }

    @Test
    fun indicatorsUseProvidedOhlcHistory() {
        val history = (0 until 40).map { index ->
            val close = 1.0 + index * 0.01
            candle(index.toLong(), close - 0.005, close + 0.01, close - 0.01, close)
        }

        val result = TechnicalAnalysis.analyze(history)

        assertNotNull(result.rsi)
        assertEquals(100.0, result.rsi)
        assertNotNull(result.ema)
        assertTrue(result.ema > history.first().close)
        assertNotNull(result.macd)
        assertNotNull(result.macdSignal)
        assertNotNull(result.atr)
        assertNotNull(result.priceLevels)
        assertEquals(1.295, result.sma!!, 1e-9)
        assertEquals(1.19, result.priceLevels!!.support, 1e-9)
        assertEquals(1.40, result.priceLevels.resistance, 1e-9)
        assertTrue(result.stochasticK!! in 0.0..100.0)
        assertTrue(result.bollingerLower!! < result.bollingerMiddle!!)
        assertTrue(result.bollingerMiddle!! < result.bollingerUpper!!)
        assertEquals(Trend.BULLISH, result.trend)
    }

    @Test
    fun detectsDojiFromActualOhlcShape() {
        val result = TechnicalAnalysis.analyze(listOf(candle(1, 1.0, 1.1, 0.9, 1.005)))

        assertEquals(CandlePattern.DOJI, result.candlePattern)
    }

    @Test
    fun rejectsOutOfOrderOrInvalidCandles() {
        val outOfOrder = listOf(candle(2, 1.0, 1.1, 0.9, 1.0), candle(1, 1.0, 1.1, 0.9, 1.0))
        val invalidOhlc = listOf(candle(1, 1.0, 0.8, 0.9, 1.0))

        kotlin.test.assertFailsWith<IllegalArgumentException> { TechnicalAnalysis.analyze(outOfOrder) }
        kotlin.test.assertFailsWith<IllegalArgumentException> { TechnicalAnalysis.analyze(invalidOhlc) }
    }

    private fun candle(time: Long, open: Double, high: Double, low: Double, close: Double) =
        Candle(time, open, high, low, close)
}
