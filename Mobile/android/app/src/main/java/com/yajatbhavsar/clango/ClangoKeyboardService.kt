package com.yajatbhavsar.clango

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.GradientDrawable
import android.inputmethodservice.InputMethodService
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.core.content.ContextCompat
import java.util.Locale

/**
 * Native Android System Keyboard (InputMethodService) providing a clean, high-DPI UI keyboard
 * with one-tap Voice Dictation + Indian Name & Grammar Polish for freeform typing in ANY app.
 */
class ClangoKeyboardService : InputMethodService() {
    private var recognizer: SpeechRecognizer? = null
    private var listening = false
    private var shifted = false
    private var numericMode = false
    private var micBtn: Button? = null
    private var statusText: TextView? = null
    private lateinit var rowsHost: LinearLayout

    private val alphaRows = listOf(
        listOf("q", "w", "e", "r", "t", "y", "u", "i", "o", "p"),
        listOf("a", "s", "d", "f", "g", "h", "j", "k", "l"),
        listOf("SHIFT", "z", "x", "c", "v", "b", "n", "m", "DEL"),
        listOf("?123", "GLOBE", ",", "SPACE", ".", "ENTER")
    )

    private val numRows = listOf(
        listOf("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"),
        listOf("@", "#", "$", "_", "&", "-", "+", "(", ")", "/"),
        listOf("ABC", "*", "\"", "'", ":", ";", "!", "?", "DEL"),
        listOf("ABC", "GLOBE", ",", "SPACE", ".", "ENTER")
    )

    override fun onCreateInputView(): View {
        ClangoNameEngine.ensureLoaded(this)
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(Color.parseColor("#0E1012"))
            setPadding(dp(6), dp(8), dp(6), dp(10))
        }

        // Top Voice Dictation Toolbar
        val topBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(4), 0, dp(4), dp(8))
        }
        val mic = Button(this).apply {
            text = "🎙 Tap to Dictate (Clango X)"
            setTextColor(Color.WHITE)
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 13.5f)
            isAllCaps = false
            background = pillDrawable("#10B981", 14)
            setPadding(dp(12), dp(8), dp(12), dp(8))
            setOnClickListener { toggleDictation() }
        }
        micBtn = mic
        topBar.addView(mic, LinearLayout.LayoutParams(0, dp(40), 1.6f))

        val st = TextView(this).apply {
            text = "Ready"
            setTextColor(Color.parseColor("#94A0AB"))
            setTextSize(TypedValue.COMPLEX_UNIT_SP, 11.5f)
            gravity = Gravity.END or Gravity.CENTER_VERTICAL
            setPadding(dp(8), 0, dp(4), 0)
        }
        statusText = st
        topBar.addView(st, LinearLayout.LayoutParams(0, dp(40), 1f))
        root.addView(topBar)

        rowsHost = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        root.addView(rowsHost)
        rebuildKeys()
        return root
    }

    private fun rebuildKeys() {
        rowsHost.removeAllViews()
        val rows = if (numericMode) numRows else alphaRows
        for (rowKeys in rows) {
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER
            }
            for (rawKey in rowKeys) {
                val weight = when (rawKey) {
                    "SPACE" -> 3.6f
                    "SHIFT", "DEL", "ENTER", "?123", "ABC" -> 1.4f
                    else -> 1f
                }
                val disp = when (rawKey) {
                    "SHIFT" -> if (shifted) "⇧ ON" else "⇧"
                    "DEL" -> "⌫"
                    "GLOBE" -> "🌐"
                    "SPACE" -> "space"
                    "ENTER" -> "↵"
                    else -> if (!numericMode && shifted && rawKey.length == 1) rawKey.uppercase(Locale.ROOT) else rawKey
                }
                val isAccent = rawKey == "ENTER"
                val keyBtn = Button(this).apply {
                    text = disp
                    isAllCaps = false
                    setTextColor(if (isAccent) Color.WHITE else Color.parseColor("#F2F4F5"))
                    setTextSize(TypedValue.COMPLEX_UNIT_SP, if (rawKey.length > 2) 12f else 15.5f)
                    background = pillDrawable(if (isAccent) "#034F46" else "#1C2024", 10)
                    setPadding(0, 0, 0, 0)
                    minWidth = 0
                    minimumWidth = 0
                    setOnClickListener { handleKeyPress(rawKey) }
                }
                val lp = LinearLayout.LayoutParams(0, dp(44), weight).apply {
                    setMargins(dp(3), dp(3), dp(3), dp(3))
                }
                row.addView(keyBtn, lp)
            }
            rowsHost.addView(row)
        }
    }

    private fun handleKeyPress(key: String) {
        val ic = currentInputConnection ?: return
        when (key) {
            "SHIFT" -> { shifted = !shifted; rebuildKeys() }
            "?123" -> { numericMode = true; rebuildKeys() }
            "ABC" -> { numericMode = false; rebuildKeys() }
            "DEL" -> ic.deleteSurroundingText(1, 0)
            "SPACE" -> ic.commitText(" ", 1)
            "ENTER" -> {
                val ime = currentInputEditorInfo?.imeOptions ?: 0
                if ((ime and EditorInfo.IME_FLAG_NO_ENTER_ACTION) == 0 && (ime and EditorInfo.IME_MASK_ACTION) != EditorInfo.IME_ACTION_NONE) {
                    ic.performEditorAction(ime and EditorInfo.IME_MASK_ACTION)
                } else {
                    ic.commitText("\n", 1)
                }
            }
            "GLOBE" -> (getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager)?.showInputMethodPicker()
            else -> {
                val out = if (!numericMode && shifted && key.length == 1) key.uppercase(Locale.ROOT) else key
                ic.commitText(out, 1)
                if (shifted) { shifted = false; rebuildKeys() }
            }
        }
    }

    private fun toggleDictation() {
        if (listening) {
            listening = false
            recognizer?.stopListening()
            micBtn?.text = "🎙 Tap to Dictate (Clango X)"
            micBtn?.background = pillDrawable("#10B981", 14)
            statusText?.text = "Polishing..."
            return
        }
        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            statusText?.text = "Grant mic in Clango"
            return
        }
        recognizer?.destroy()
        val sr = SpeechRecognizer.createSpeechRecognizer(this)
        recognizer = sr
        sr.setRecognitionListener(object : RecognitionListener {
            override fun onReadyForSpeech(params: Bundle?) { statusText?.text = "Listening..." }
            override fun onBeginningOfSpeech() {}
            override fun onRmsChanged(rmsdB: Float) {}
            override fun onBufferReceived(buffer: ByteArray?) {}
            override fun onEndOfSpeech() { statusText?.text = "Polishing..." }
            override fun onError(error: Int) {
                listening = false
                micBtn?.text = "🎙 Tap to Dictate (Clango X)"
                micBtn?.background = pillDrawable("#10B981", 14)
                statusText?.text = "Tap to retry ($error)"
            }
            override fun onResults(results: Bundle?) {
                listening = false
                micBtn?.text = "🎙 Tap to Dictate (Clango X)"
                micBtn?.background = pillDrawable("#10B981", 14)
                val raw = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()
                if (raw.isNotBlank()) {
                    val polished = ClangoNameEngine.cleanAndApply(this@ClangoKeyboardService, raw)
                    currentInputConnection?.commitText("$polished ", 1)
                    statusText?.text = "Inserted ✓"
                } else {
                    statusText?.text = "Ready"
                }
            }
            override fun onPartialResults(partialResults: Bundle?) {}
            override fun onEvent(eventType: Int, params: Bundle?) {}
        })
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
            putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale("en", "IN").toLanguageTag())
            putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
        }
        listening = true
        micBtn?.text = "⏹ Finish Dictation"
        micBtn?.background = pillDrawable("#EF4444", 14)
        sr.startListening(intent)
    }

    private fun pillDrawable(hex: String, radiusDp: Int) = GradientDrawable().apply {
        setColor(Color.parseColor(hex))
        cornerRadius = dp(radiusDp).toFloat()
    }

    private fun dp(v: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, v.toFloat(), resources.displayMetrics).toInt()

    override fun onDestroy() {
        recognizer?.destroy()
        super.onDestroy()
    }
}
