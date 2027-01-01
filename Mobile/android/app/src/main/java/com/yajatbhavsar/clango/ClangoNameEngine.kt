package com.yajatbhavsar.clango

import android.content.Context
import org.json.JSONArray
import java.util.Locale
import kotlin.math.abs
import kotlin.math.max
import kotlin.math.min

/**
 * Shared mobile name, surname, punctuation & cleanup engine tuned for Indian names
 * (5,040 Indian first/last names from assets/indian_names) and user-defined Words.
 */
object ClangoNameEngine {
    @Volatile
    private var loaded = false
    private val indianNames = HashMap<String, String>(6000)
    private val indianPhonetic = HashMap<String, String>(6000)

    private val commonEnglish = hashSetOf(
        "the", "a", "an", "and", "or", "but", "not", "no", "yes", "i", "me", "my", "you",
        "your", "he", "him", "his", "she", "her", "we", "our", "they", "them", "their", "it",
        "its", "is", "are", "was", "were", "am", "be", "been", "to", "for", "of", "in", "on",
        "at", "by", "with", "from", "this", "that", "these", "those", "will", "would", "can",
        "could", "should", "have", "has", "had", "do", "does", "did", "go", "going", "say",
        "said", "send", "make", "take", "get", "see", "know", "think", "good", "new", "time",
        "day", "work", "home", "name", "miss", "dash", "park", "faith", "may", "june", "april",
        "august", "mark", "john", "paul", "peter", "sam", "tom", "ben", "dan", "max", "leo",
        "rose", "lily", "daisy", "iris", "pearl", "amber", "dawn", "pal", "ram", "man", "son",
        "pat", "sen", "dev", "om", "sun", "king", "hope", "grace", "joy", "love", "star", "moon"
    )

    private val directCorrections = mapOf(
        "clengo" to "Clango", "clongo" to "Clango", "klango" to "Clango",
        "clanga" to "Clango", "bavsar" to "Bhavsar", "bhasvar" to "Bhavsar",
        "bhavsr" to "Bhavsar", "bawsaer" to "Bhavsar", "boaser" to "Bhavsar",
        "yashat" to "Yajat", "yajath" to "Yajat", "yajat" to "Yajat",
        "koolkarni" to "Kulkarni", "culkarni" to "Kulkarni",
        "dashmukh" to "Deshmukh", "dishmukh" to "Deshmukh",
        "deshpandey" to "Deshpande", "chaudhari" to "Choudhary",
        "chaterjee" to "Chatterjee", "mukerji" to "Mukherjee",
        "banerji" to "Banerjee", "subramanyan" to "Subramanian",
        "shrivastav" to "Srivastava", "pria" to "Priya", "preeya" to "Priya",
        "rohn" to "Rohan", "arav" to "Aarav", "arhav" to "Aarav"
    )

    fun ensureLoaded(context: Context) {
        if (loaded) return
        synchronized(this) {
            if (loaded) return
            val files = listOf(
                "indian_names/names_first_male.txt",
                "indian_names/names_first_female.txt",
                "indian_names/names_first_unisex.txt",
                "indian_names/names_last.txt"
            )
            for (path in files) {
                try {
                    context.assets.open(path).bufferedReader().useLines { lines ->
                        for (line in lines) {
                            val raw = line.trim()
                            if (raw.isEmpty()) continue
                            val low = raw.lowercase(Locale.ROOT)
                            val disp = if (raw.any { it.isUpperCase() }) raw else raw.replaceFirstChar { it.titlecase(Locale.ROOT) }
                            indianNames.putIfAbsent(low, disp)
                            if (low.length >= 4 && !commonEnglish.contains(low)) {
                                val pk = phoneticKey(low)
                                if (pk.isNotEmpty()) indianPhonetic.putIfAbsent(pk, disp)
                            }
                        }
                    }
                } catch (_: Exception) {
                }
            }
            loaded = true
        }
    }

    private fun phoneticKey(word: String): String {
        var s = word.trim().lowercase(Locale.ROOT)
        if (s.length < 4 || !s.all { it.isLetter() }) return ""
        val reps = arrayOf(
            "bh" to "b", "dh" to "d", "gh" to "g", "kh" to "k", "ph" to "f",
            "th" to "t", "sh" to "s", "chh" to "ch", "zh" to "j",
            "aa" to "a", "ee" to "i", "ii" to "i", "oo" to "u", "uu" to "u",
            "ay" to "e", "ey" to "e", "w" to "v", "y" to "i"
        )
        for ((a, b) in reps) s = s.replace(a, b)
        val out = StringBuilder()
        for (ch in s) {
            if (out.isEmpty() || out.last() != ch) out.append(ch)
        }
        return out.toString()
    }

    private fun skeleton(word: String): String {
        val fk = phoneticKey(word).replace("z", "j").replace("d", "t")
        if (fk.isEmpty()) return ""
        return fk.first() + fk.drop(1).filter { it !in "aeiou" }
    }

    private fun similarity(a: String, b: String): Double {
        if (a == b) return 1.0
        if (a.isEmpty() || b.isEmpty()) return 0.0
        val dp = IntArray(b.length + 1) { it }
        for (i in 1..a.length) {
            var prev = i - 1
            dp[0] = i
            for (j in 1..b.length) {
                val cur = dp[j]
                val cost = if (a[i - 1] == b[j - 1]) 0 else 1
                dp[j] = min(min(dp[j] + 1, dp[j - 1] + 1), prev + cost)
                prev = cur
            }
        }
        val dist = dp[b.length]
        return 1.0 - dist.toDouble() / max(a.length, b.length).toDouble()
    }

    fun getUserName(context: Context): String =
        context.getSharedPreferences("clango_prefs", Context.MODE_PRIVATE)
            .getString("user_name", "")?.trim() ?: ""

    fun getWords(context: Context): List<String> {
        val raw = context.getSharedPreferences("clango_prefs", Context.MODE_PRIVATE)
            .getString("words_json", "[\"Clango\"]") ?: "[\"Clango\"]"
        return try {
            val arr = JSONArray(raw)
            List(arr.length()) { arr.optString(it) }.filter { it.isNotBlank() }
        } catch (_: Exception) {
            listOf("Clango")
        }
    }

    fun cleanAndApply(context: Context, rawText: String): String {
        ensureLoaded(context)
        var t = rawText.trim()
        if (t.isEmpty()) return ""

        // Remove common hesitation fillers & stuttered duplicate words
        t = t.replace(Regex("\\b(um+|uh+|er+|ah+|hmm+)\\b[,\\s]*", RegexOption.IGNORE_CASE), " ")
        t = t.replace(Regex("\\b(you know|basically|literally)\\b[,\\s]*", RegexOption.IGNORE_CASE), " ")
        t = t.replace(Regex("\\s{2,}"), " ").trim()

        val userName = getUserName(context)
        val vocab = getWords(context)
        val customMap = HashMap<String, String>()
        val pri = mutableListOf<Triple<String, String, String>>()
        for (item in vocab + listOf(userName)) {
            for (m in Regex("[A-Za-z][A-Za-z0-9_]*").findAll(item)) {
                val low = m.value.lowercase(Locale.ROOT)
                val disp = if (m.value.any { it.isUpperCase() }) m.value else m.value.replaceFirstChar { it.titlecase(Locale.ROOT) }
                customMap.putIfAbsent(low, disp)
                if (low.length >= 4 && !commonEnglish.contains(low)) {
                    pri.add(Triple(low, phoneticKey(low), disp))
                }
            }
        }

        // Single token Indian name & custom vocabulary pass
        t = Regex("\\b[A-Za-z][A-Za-z0-9_]*\\b").replace(t) { m ->
            val tok = m.value
            val low = tok.lowercase(Locale.ROOT)
            customMap[low]?.let { return@replace it }
            directCorrections[low]?.let { return@replace it }
            if (low.length >= 3 && !commonEnglish.contains(low)) {
                indianNames[low]?.let { return@replace it }
                if (low.length >= 4) {
                    val pk = phoneticKey(low)
                    val sk = skeleton(low)
                    var best: String? = null
                    var bestScore = 0.0
                    for ((pLow, pPk, pDisp) in pri) {
                        if (abs(pLow.length - low.length) > 2) continue
                        val s = max(similarity(low, pLow), max(similarity(pk, pPk), if (sk.length >= 3 && pPk.take(1) == pk.take(1)) similarity(sk, skeleton(pLow)) * 0.92 else 0.0))
                        if (s > bestScore) { bestScore = s; best = pDisp }
                    }
                    if (best != null && bestScore >= 0.70) return@replace best
                    indianPhonetic[pk]?.let { return@replace it }
                }
            }
            tok
        }

        // Paired user_name recovery (e.g. "yezey Bhavsar" / "Yajat Bowser" -> "Yajat Bhavsar")
        val parts = Regex("[A-Za-z]{3,}").findAll(userName).map { it.value }.toList()
        if (parts.size >= 2) {
            val fn = parts.first().replaceFirstChar { it.titlecase(Locale.ROOT) }
            val ln = parts.last().replaceFirstChar { it.titlecase(Locale.ROOT) }
            val fnFk = phoneticKey(fn)
            val lnSk = skeleton(ln)
            t = Regex("\\b([A-Za-z]{4,})\\s+(${Regex.escape(ln)})\\b", RegexOption.IGNORE_CASE).replace(t) { m ->
                val w1 = m.groupValues[1].lowercase(Locale.ROOT)
                if (w1 != fn.lowercase(Locale.ROOT) && !commonEnglish.contains(w1)) {
                    val fk = phoneticKey(w1)
                    if (similarity(fk, fnFk) >= 0.44 || (fk.take(1) in listOf("j", "i", "y", "e") && fnFk.take(1) in listOf("j", "i", "y", "e"))) {
                        return@replace "$fn $ln"
                    }
                }
                m.value
            }
            t = Regex("\\b(${Regex.escape(fn)})\\s+([A-Za-z]{4,})\\b", RegexOption.IGNORE_CASE).replace(t) { m ->
                val w2 = m.groupValues[2].lowercase(Locale.ROOT)
                if (w2 != ln.lowercase(Locale.ROOT) && !commonEnglish.contains(w2)) {
                    if (similarity(skeleton(w2), lnSk) >= 0.66) {
                        return@replace "$fn $ln"
                    }
                }
                m.value
            }
        }

        if (t.isNotEmpty()) {
            t = t.replaceFirstChar { it.titlecase(Locale.ROOT) }
            if (t.last() !in ".!?") t += "."
        }
        return t
    }
}
