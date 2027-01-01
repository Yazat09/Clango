package com.yajatbhavsar.clango

import android.Manifest
import android.annotation.SuppressLint
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Bundle
import android.provider.Settings
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.view.inputmethod.InputMethodManager
import android.webkit.JavascriptInterface
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.appcompat.app.AppCompatActivity
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import org.json.JSONArray
import org.json.JSONObject
import java.util.Locale

class MainActivity : AppCompatActivity() {
    private lateinit var webView: WebView
    private var recognizer: SpeechRecognizer? = null

    @SuppressLint("SetJavaScriptEnabled")
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ClangoNameEngine.ensureLoaded(this)

        webView = WebView(this)
        setContentView(webView)
        webView.settings.javaScriptEnabled = true
        webView.settings.domStorageEnabled = true
        webView.addJavascriptInterface(ClangoBridge(), "ClangoAndroid")
        webView.webViewClient = WebViewClient()
        webView.loadUrl("file:///android_asset/www/clango-mobile.html")

        if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.RECORD_AUDIO), 101)
        }
    }

    private fun evalJs(js: String) {
        runOnUiThread { webView.evaluateJavascript(js, null) }
    }

    private fun startAndroidDictation() {
        runOnUiThread {
            if (ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) != PackageManager.PERMISSION_GRANTED) {
                ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.RECORD_AUDIO), 101)
                evalJs("window.onNativeDictation(${JSONObject(mapOf("error" to "Allow Microphone permission"))})")
                return@runOnUiThread
            }
            recognizer?.destroy()
            val sr = SpeechRecognizer.createSpeechRecognizer(this)
            recognizer = sr
            sr.setRecognitionListener(object : RecognitionListener {
                override fun onReadyForSpeech(params: Bundle?) {}
                override fun onBeginningOfSpeech() {}
                override fun onRmsChanged(rmsdB: Float) {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onError(error: Int) {
                    evalJs("window.onNativeDictation(${JSONObject(mapOf("error" to "Speech retry ($error)"))})")
                }
                override fun onResults(results: Bundle?) {
                    val list = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                    val raw = list?.firstOrNull().orEmpty()
                    val polished = ClangoNameEngine.cleanAndApply(this@MainActivity, raw)
                    val out = JSONObject(mapOf("raw" to raw, "polished" to polished, "engine" to "Clango X Mobile"))
                    evalJs("window.onNativeDictation($out)")
                }
                override fun onPartialResults(partialResults: Bundle?) {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
            })
            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, Locale("en", "IN").toLanguageTag())
                putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
            }
            sr.startListening(intent)
        }
    }

    private fun stopAndroidDictation() {
        runOnUiThread { recognizer?.stopListening() }
    }

    inner class ClangoBridge {
        @JavascriptInterface
        fun postMessage(rawJson: String) {
            val obj = try { JSONObject(rawJson) } catch (_: Exception) { return }
            val action = obj.optString("action")
            val payload = obj.optJSONObject("payload") ?: JSONObject()
            when (action) {
                "ready" -> {
                    val prefs = getSharedPreferences("clango_prefs", Context.MODE_PRIVATE)
                    val cfg = JSONObject().apply {
                        put("user_name", prefs.getString("user_name", ""))
                        put("model", prefs.getString("model", "clango-x2"))
                        put("theme", prefs.getString("theme", "dark"))
                        put("api_key", prefs.getString("api_key", ""))
                        put("words", try { JSONArray(prefs.getString("words_json", "[\"Clango\"]")) } catch (_: Exception) { JSONArray() })
                    }
                    evalJs("window.onNativeConfig($cfg)")
                }
                "start_dictation" -> startAndroidDictation()
                "stop_dictation" -> stopAndroidDictation()
                "save_settings" -> {
                    getSharedPreferences("clango_prefs", Context.MODE_PRIVATE).edit()
                        .putString("user_name", payload.optString("user_name"))
                        .putString("model", payload.optString("model", "clango-x2"))
                        .putString("theme", payload.optString("theme", "dark"))
                        .putString("api_key", payload.optString("api_key"))
                        .putString("words_json", payload.optJSONArray("words")?.toString() ?: "[\"Clango\"]")
                        .apply()
                }
                "polish_text" -> {
                    val out = ClangoNameEngine.cleanAndApply(this@MainActivity, payload.optString("text"))
                    evalJs("window.onNativeDictation(${JSONObject(mapOf("polished" to out, "engine" to "Clango X Polish"))})")
                }
                "copy_text" -> {
                    val cm = getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager
                    cm.setPrimaryClip(ClipData.newPlainText("Clango", payload.optString("text")))
                }
                "open_keyboard_settings" -> {
                    runOnUiThread {
                        startActivity(Intent(Settings.ACTION_INPUT_METHOD_SETTINGS))
                        (getSystemService(Context.INPUT_METHOD_SERVICE) as? InputMethodManager)?.showInputMethodPicker()
                    }
                }
            }
        }
    }

    override fun onDestroy() {
        recognizer?.destroy()
        super.onDestroy()
    }
}
