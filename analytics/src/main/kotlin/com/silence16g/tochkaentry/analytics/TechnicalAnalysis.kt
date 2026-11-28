package com.silence16g.tochkaentry.analytics

import kotlin.math.abs
import kotlin.math.sqrt

data class Candle(
    val timestampSeconds: Long,
    val open: Double,
    val high: Double,
    val low: Double,
    val close: Double,
)

enum class CandlePattern {
    DOJI,
    BULLISH_ENGULFING,
    BEARISH_ENGULFING,
}

enum class Trend {
    BULLISH,
    BEARISH,
    SIDEWAYS,
}

data class PriceLevels(val support: Double, val resistance: Double)

data class AnalysisSnapshot(
    val rsi: Double?,
    val macd: Double?,
    val macdSignal: Double?,
    val ema: Double?,
    val sma: Double?,
    val bollingerLower: Double?,
    val bollingerMiddle: Double?,
    val bollingerUpper: Double?,
    val stochasticK: Double?,
    val stochasticD: Double?,
    val atr: Double?,
    val trend: Trend?,
    val candlePattern: CandlePattern?,
    val priceLevels: PriceLevels?,
    val unavailable: Map<String, String>,
)

object TechnicalAnalysis {
    fun analyze(candles: List<Candle>): AnalysisSnapshot {
        validate(candles)
        val closes = candles.map(Candle::close)
        val unavailable = linkedMapOf<String, String>()

        fun <T> record(name: String, result: T?): T? {
            if (result == null) unavailable[name] = "Недостаточно исторических свечей"
            return result
        }

        val emaSeries = emaSeries(closes, EMA_PERIOD)
        val ema = record("EMA", emaSeries.lastOrNull())
        val sma = record("SMA", average(closes, SMA_PERIOD))
        val rsi = record("RSI", rsi(closes, RSI_PERIOD))
        val macdSeries = macdSeries(closes)
        val macd = record("MACD", macdSeries.lastOrNull())
        val macdSignal = record("MACD signal", emaSeries(macdSeries, MACD_SIGNAL_PERIOD).lastOrNull())
        val bollinger = record("Bollinger Bands", bollinger(closes, BOLLINGER_PERIOD))
        val stochastic = record("Stochastic", stochastic(candles, STOCHASTIC_PERIOD, STOCHASTIC_SIGNAL_PERIOD))
        val atr = record("ATR", atr(candles, ATR_PERIOD))
        val trend = record("Trend", trend(closes, emaSeries(closes, TREND_PERIOD)))
        val pattern = candlePattern(candles)
        if (pattern == null) unavailable["Свечные модели"] = "Недостаточно или нет распознаваемой модели"
        val levels = record("Поддержка / сопротивление", priceLevels(candles, LEVELS_PERIOD))

        return AnalysisSnapshot(
            rsi = rsi,
            macd = macd,
            macdSignal = macdSignal,
            ema = ema,
            sma = sma,
            bollingerLower = bollinger?.first,
            bollingerMiddle = bollinger?.second,
            bollingerUpper = bollinger?.third,
            stochasticK = stochastic?.first,
            stochasticD = stochastic?.second,
            atr = atr,
            trend = trend,
            candlePattern = pattern,
            priceLevels = levels,
            unavailable = unavailable,
        )
    }

    private fun validate(candles: List<Candle>) {
        require(candles.zipWithNext().all { (left, right) -> left.timestampSeconds < right.timestampSeconds }) {
            "Candles must be strictly ordered by timestamp."
        }
        require(candles.all { candle ->
            listOf(candle.open, candle.high, candle.low, candle.close).all(Double::isFinite) &&
                candle.low <= candle.open && candle.low <= candle.close &&
                candle.high >= candle.open && candle.high >= candle.close &&
                candle.low <= candle.high
        }) {
            "Candles contain invalid OHLC values."
        }
    }

    private fun average(values: List<Double>, period: Int): Double? {
        if (values.size < period) return null
        return values.takeLast(period).average()
    }

    private fun emaSeries(values: List<Double>, period: Int): List<Double> {
        if (values.size < period) return emptyList()
        val multiplier = 2.0 / (period + 1)
        val result = ArrayList<Double>(values.size - period + 1)
        var current = values.take(period).average()
        result += current
        for (value in values.drop(period)) {
            current = (value - current) * multiplier + current
            result += current
        }
        return result
    }

    private fun rsi(closes: List<Double>, period: Int): Double? {
        if (closes.size <= period) return null
        val changes = closes.zipWithNext { previous, current -> current - previous }
        var averageGain = changes.take(period).sumOf { it.coerceAtLeast(0.0) } / period
        var averageLoss = changes.take(period).sumOf { (-it).coerceAtLeast(0.0) } / period
        for (change in changes.drop(period)) {
            averageGain = (averageGain * (period - 1) + change.coerceAtLeast(0.0)) / period
            averageLoss = (averageLoss * (period - 1) + (-change).coerceAtLeast(0.0)) / period
        }
        if (averageLoss == 0.0) return if (averageGain == 0.0) 50.0 else 100.0
        val relativeStrength = averageGain / averageLoss
        return 100.0 - 100.0 / (1.0 + relativeStrength)
    }

    private fun macdSeries(closes: List<Double>): List<Double> {
        val fast = emaSeries(closes, MACD_FAST_PERIOD)
        val slow = emaSeries(closes, MACD_SLOW_PERIOD)
        if (slow.isEmpty()) return emptyList()
        val offset = MACD_SLOW_PERIOD - MACD_FAST_PERIOD
        return slow.indices.map { index -> fast[index + offset] - slow[index] }
    }

    private fun bollinger(closes: List<Double>, period: Int): Triple<Double, Double, Double>? {
        if (closes.size < period) return null
        val sample = closes.takeLast(period)
        val middle = sample.average()
        val deviation = sqrt(sample.sumOf { (it - middle) * (it - middle) } / period)
        return Triple(middle - 2 * deviation, middle, middle + 2 * deviation)
    }

    private fun stochastic(
        candles: List<Candle>,
        period: Int,
        signalPeriod: Int,
    ): Pair<Double, Double>? {
        if (candles.size < period + signalPeriod - 1) return null
        val kSeries = (period - 1 until candles.size).map { index ->
            val window = candles.subList(index - period + 1, index + 1)
            val lowest = window.minOf(Candle::low)
            val highest = window.maxOf(Candle::high)
            if (highest == lowest) 50.0 else 100.0 * (candles[index].close - lowest) / (highest - lowest)
        }
        return kSeries.last() to kSeries.takeLast(signalPeriod).average()
    }

    private fun atr(candles: List<Candle>, period: Int): Double? {
        if (candles.size <= period) return null
        val ranges = candles.zipWithNext().map { (previous, current) ->
            maxOf(
                current.high - current.low,
                abs(current.high - previous.close),
                abs(current.low - previous.close),
            )
        }
        var result = ranges.take(period).average()
        for (range in ranges.drop(period)) {
            result = (result * (period - 1) + range) / period
        }
        return result
    }

    private fun trend(closes: List<Double>, emaValues: List<Double>): Trend? {
        if (emaValues.size < 2 || closes.isEmpty()) return null
        val currentEma = emaValues.last()
        val previousEma = emaValues[emaValues.lastIndex - 1]
        val currentClose = closes.last()
        val deadBand = abs(currentEma) * 0.001
        return when {
            currentClose > currentEma && currentEma - previousEma > deadBand -> Trend.BULLISH
            currentClose < currentEma && previousEma - currentEma > deadBand -> Trend.BEARISH
            else -> Trend.SIDEWAYS
        }
    }

    private fun candlePattern(candles: List<Candle>): CandlePattern? {
        val current = candles.lastOrNull() ?: return null
        val range = current.high - current.low
        if (range > 0 && abs(current.close - current.open) / range <= 0.1) return CandlePattern.DOJI
        val previous = candles.getOrNull(candles.lastIndex - 1) ?: return null
        val previousBearish = previous.close < previous.open
        val previousBullish = previous.close > previous.open
        val currentBullish = current.close > current.open
        val currentBearish = current.close < current.open
        return when {
            previousBearish && currentBullish &&
                current.open <= previous.close && current.close >= previous.open -> CandlePattern.BULLISH_ENGULFING
            previousBullish && currentBearish &&
                current.open >= previous.close && current.close <= previous.open -> CandlePattern.BEARISH_ENGULFING
            else -> null
        }
    }

    private fun priceLevels(candles: List<Candle>, period: Int): PriceLevels? {
        if (candles.size < period) return null
        val window = candles.takeLast(period)
        return PriceLevels(
            support = window.minOf(Candle::low),
            resistance = window.maxOf(Candle::high),
        )
    }

    private const val RSI_PERIOD = 14
    private const val EMA_PERIOD = 20
    private const val SMA_PERIOD = 20
    private const val MACD_FAST_PERIOD = 12
    private const val MACD_SLOW_PERIOD = 26
    private const val MACD_SIGNAL_PERIOD = 9
    private const val BOLLINGER_PERIOD = 20
    private const val STOCHASTIC_PERIOD = 14
    private const val STOCHASTIC_SIGNAL_PERIOD = 3
    private const val ATR_PERIOD = 14
    private const val TREND_PERIOD = 20
    private const val LEVELS_PERIOD = 20
}
