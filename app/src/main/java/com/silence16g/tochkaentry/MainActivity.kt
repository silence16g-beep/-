package com.silence16g.tochkaentry

import android.app.Activity
import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import com.silence16g.tochkaentry.analytics.CandlePattern
import com.silence16g.tochkaentry.analytics.TechnicalAnalysis
import com.silence16g.tochkaentry.analytics.Trend

class MainActivity : Activity() {
    private val rootBackground = Color.rgb(16, 21, 29)
    private val panel = Color.rgb(25, 33, 44)
    private val primaryText = Color.rgb(231, 237, 244)
    private val secondaryText = Color.rgb(158, 171, 187)
    private val accent = Color.rgb(76, 201, 163)
    private var selectedPage = Page.CONNECTION

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        selectedPage = savedInstanceState?.getString(STATE_PAGE)?.let(Page::valueOf)
            ?: getPreferences(MODE_PRIVATE).getString(STATE_PAGE, null)?.let(Page::valueOf)
            ?: Page.CONNECTION
        render()
    }

    override fun onSaveInstanceState(outState: Bundle) {
        outState.putString(STATE_PAGE, selectedPage.name)
        super.onSaveInstanceState(outState)
    }

    private fun render() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(rootBackground)
            setPadding(dp(18), dp(18), dp(18), dp(12))
        }
        root.addView(
            label("ТОЧКА ВХОДА", 22f, primaryText, bold = true),
            LinearLayout.LayoutParams(MATCH, WRAP),
        )
        root.addView(
            label("АНАЛИЗ РЫНКА · ТОЛЬКО ЧТЕНИЕ", 11f, secondaryText, bold = true).apply {
                setPadding(0, dp(5), 0, dp(16))
            },
        )

        val body = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        val scroller = ScrollView(this).apply { addView(body) }
        root.addView(scroller, LinearLayout.LayoutParams(MATCH, 0, 1f))
        root.addView(navigation(), LinearLayout.LayoutParams(MATCH, WRAP))
        setContentView(root)

        when (selectedPage) {
            Page.CONNECTION -> renderConnection(body)
            Page.ASSETS -> renderAssets(body)
            Page.MARKET -> renderMarket(body)
            Page.ANALYSIS -> renderAnalysis(body)
        }
    }

    private fun renderConnection(parent: LinearLayout) {
        parent.addView(card("СОСТОЯНИЕ СОЕДИНЕНИЯ", "Не подключено", accent))
        parent.addView(card("АВТОРИЗАЦИЯ", "Не выполнена · демо-режим не подтверждён", secondaryText))
        parent.addView(
            card(
                "ИСТОЧНИК",
                "Встроенного разрешённого Android-источника сейчас нет. Имеющийся Python SDK использует недокументированный Socket.IO-протокол и зависимости, не проверенные для Android. Его successauth не подтверждает демо-счёт.",
                secondaryText,
            ),
        )
        parent.addView(Button(this).apply {
            text = "ПОВТОРНОЕ ПОДКЛЮЧЕНИЕ НЕДОСТУПНО"
            isAllCaps = false
            isEnabled = false
        })
        parent.addView(
            label(
                "Никакие сетевые запросы или авторизация не выполняются. Требуется документированный и разрешённый Pocket Option read-only API с серверным подтверждением демо-режима.",
                13f,
                secondaryText,
            ).apply { setPadding(0, dp(14), 0, 0) },
        )
    }

    private fun renderAssets(parent: LinearLayout) {
        parent.addView(card("OTC-ИНСТРУМЕНТЫ", "Каталог не получен", secondaryText))
        parent.addView(label("Список не загружается из статических данных. Для выбора пары нужен реальный каталог источника.", 14f, secondaryText))
    }

    private fun renderMarket(parent: LinearLayout) {
        parent.addView(card("ВАЛЮТНАЯ ПАРА", "Нет выбранной пары", secondaryText))
        parent.addView(card("ТЕКУЩАЯ ЦЕНА", "Нет данных", primaryText))
        parent.addView(card("ПОСЛЕДНИЙ ТИК", "Поток не подключён", secondaryText))
        parent.addView(card("ТИКИ", "0", secondaryText))
        parent.addView(card("СВЕЖЕСТЬ", "ДАННЫЕ ОТСУТСТВУЮТ · котировки не запрашиваются", Color.rgb(255, 181, 71)))
        parent.addView(label("График и OHLC свечи появятся только из полученных данных площадки.", 14f, secondaryText))
    }

    private fun renderAnalysis(parent: LinearLayout) {
        val result = TechnicalAnalysis.analyze(emptyList())
        val macdDisplay = result.macd?.let { macd ->
            result.macdSignal?.let { signal -> "${macd.format()} / ${signal.format()}" }
        }
        val stochasticDisplay = result.stochasticK?.let { k ->
            result.stochasticD?.let { d -> "${k.format()} / ${d.format()}" }
        }
        parent.addView(card("АНАЛИТИКА", "Реальных свечей нет", accent))
        val values = listOf(
            "RSI" to result.rsi?.format(),
            "MACD / signal" to macdDisplay,
            "EMA (20)" to result.ema?.format(),
            "SMA (20)" to result.sma?.format(),
            "Bollinger lower / mid / upper" to listOfNotNull(
                result.bollingerLower,
                result.bollingerMiddle,
                result.bollingerUpper,
            ).takeIf { it.size == 3 }?.joinToString(" / ") { it.format() },
            "Stochastic %K / %D" to stochasticDisplay,
            "ATR" to result.atr?.format(),
            "Тренд" to result.trend?.toRussian(),
            "Свечная модель" to result.candlePattern?.toRussian(),
            "Поддержка / сопротивление" to result.priceLevels?.let {
                "${it.support.format()} / ${it.resistance.format()}"
            },
        )
        values.forEach { (name, value) ->
            val unavailableKey = when (name) {
                "MACD / signal" -> "MACD signal"
                "Bollinger lower / mid / upper" -> "Bollinger Bands"
                "Stochastic %K / %D" -> "Stochastic"
                "Поддержка / сопротивление" -> "Поддержка / сопротивление"
                else -> name
            }
            val explanation = result.unavailable[unavailableKey] ?: "Недостаточно подтверждённых исторических свечей"
            parent.addView(card(name, value ?: explanation, secondaryText))
        }
        parent.addView(label("Сигнал не формируется без достоверной истории и работающего источника. Индикаторы не являются гарантией результата.", 13f, secondaryText))
    }

    private fun navigation(): View = LinearLayout(this).apply {
        orientation = LinearLayout.HORIZONTAL
        gravity = Gravity.CENTER
        Page.entries.forEach { page ->
            addView(
                Button(this@MainActivity).apply {
                    text = page.title
                    isAllCaps = false
                    setTextColor(if (selectedPage == page) accent else secondaryText)
                    setBackgroundColor(Color.TRANSPARENT)
                    setOnClickListener {
                        selectedPage = page
                        getPreferences(MODE_PRIVATE).edit().putString(STATE_PAGE, page.name).apply()
                        render()
                    }
                },
                LinearLayout.LayoutParams(0, WRAP, 1f),
            )
        }
    }

    private fun card(title: String, value: String, color: Int): View =
        LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(panel)
            setPadding(dp(16), dp(13), dp(16), dp(13))
            addView(label(title, 11f, secondaryText, bold = true))
            addView(label(value, 15f, color, bold = true).apply { setPadding(0, dp(7), 0, 0) })
        }.also { view ->
            view.layoutParams = LinearLayout.LayoutParams(MATCH, WRAP).apply {
                bottomMargin = dp(10)
            }
        }

    private fun label(text: String, size: Float, color: Int, bold: Boolean = false) =
        TextView(this).apply {
            this.text = text
            textSize = size
            setTextColor(color)
            if (bold) setTypeface(typeface, android.graphics.Typeface.BOLD)
        }

    private fun Double.format(): String = "%.5f".format(this)
    private fun Trend.toRussian(): String = when (this) {
        Trend.BULLISH -> "Восходящий"
        Trend.BEARISH -> "Нисходящий"
        Trend.SIDEWAYS -> "Боковой"
    }

    private fun CandlePattern.toRussian(): String = when (this) {
        CandlePattern.DOJI -> "Доджи"
        CandlePattern.BULLISH_ENGULFING -> "Бычье поглощение"
        CandlePattern.BEARISH_ENGULFING -> "Медвежье поглощение"
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private enum class Page(val title: String) {
        CONNECTION("Подключение"),
        ASSETS("Пары"),
        MARKET("Рынок"),
        ANALYSIS("Анализ"),
    }

    companion object {
        private const val MATCH = LinearLayout.LayoutParams.MATCH_PARENT
        private const val WRAP = LinearLayout.LayoutParams.WRAP_CONTENT
        private const val STATE_PAGE = "selected_page"
    }
}
