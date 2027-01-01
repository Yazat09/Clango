import Foundation

/// Shared Clango X name, surname, punctuation & cleanup helper across both iOS App and Keyboard Extension.
final class ClangoNameEngine {
    static let shared = ClangoNameEngine()
    static let appGroup = "group.com.yajatbhavsar.clango"

    private var loaded = false
    private var indianNames: [String: String] = [:]
    private var indianPhonetic: [String: String] = [:]
    private let lock = NSLock()

    private let commonEnglish: Set<String> = [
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
    ]

    private let directMap: [String: String] = [
        "clengo": "Clango", "clongo": "Clango", "klango": "Clango", "clanga": "Clango",
        "bavsar": "Bhavsar", "bhasvar": "Bhavsar", "bhavsr": "Bhavsar",
        "bawsaer": "Bhavsar", "boaser": "Bhavsar", "yashat": "Yajat", "yajath": "Yajat",
        "koolkarni": "Kulkarni", "culkarni": "Kulkarni", "dashmukh": "Deshmukh",
        "deshpandey": "Deshpande", "chaudhari": "Choudhary", "chaterjee": "Chatterjee",
        "mukerji": "Mukherjee", "banerji": "Banerjee", "subramanyan": "Subramanian",
        "shrivastav": "Srivastava", "pria": "Priya", "preeya": "Priya",
        "rohn": "Rohan", "arav": "Aarav", "arhav": "Aarav"
    ]

    func ensureLoaded() {
        lock.lock()
        defer { lock.unlock() }
        if loaded { return }

        let names = ["names_first_male", "names_first_female", "names_first_unisex", "names_last"]
        for file in names {
            let url = Bundle.main.url(forResource: file, withExtension: "txt", subdirectory: "indian_names")
                ?? Bundle.main.url(forResource: file, withExtension: "txt")
            guard let u = url, let txt = try? String(contentsOf: u, encoding: .utf8) else { continue }
            for line in txt.split(whereSeparator: \.isNewline) {
                let raw = line.trimmingCharacters(in: .whitespacesAndNewlines)
                if raw.isEmpty { continue }
                let low = raw.lowercased()
                let disp = raw.contains(where: \.isUppercase) ? raw : raw.capitalized
                if indianNames[low] == nil { indianNames[low] = disp }
                if low.count >= 4 && !commonEnglish.contains(low) {
                    let pk = phoneticKey(low)
                    if !pk.isEmpty && indianPhonetic[pk] == nil { indianPhonetic[pk] = disp }
                }
            }
        }
        loaded = true
    }

    private func sharedDefaults() -> UserDefaults {
        UserDefaults(suiteName: ClangoNameEngine.appGroup) ?? UserDefaults.standard
    }

    func saveSettings(userName: String, model: String, theme: String, apiKey: String, words: [String]) {
        let ud = sharedDefaults()
        ud.set(userName, forKey: "user_name")
        ud.set(model, forKey: "model")
        ud.set(theme, forKey: "theme")
        ud.set(apiKey, forKey: "api_key")
        ud.set(words, forKey: "words")
    }

    func loadSettings() -> [String: Any] {
        let ud = sharedDefaults()
        return [
            "user_name": ud.string(forKey: "user_name") ?? "",
            "model": ud.string(forKey: "model") ?? "clango-x2",
            "theme": ud.string(forKey: "theme") ?? "dark",
            "api_key": ud.string(forKey: "api_key") ?? "",
            "words": ud.stringArray(forKey: "words") ?? ["Clango"]
        ]
    }

    private func phoneticKey(_ word: String) -> String {
        var s = word.trimmingCharacters(in: .whitespaces).lowercased()
        if s.count < 4 { return "" }
        let pairs = [("bh","b"),("dh","d"),("gh","g"),("kh","k"),("ph","f"),
                     ("th","t"),("sh","s"),("chh","ch"),("zh","j"),
                     ("aa","a"),("ee","i"),("ii","i"),("oo","u"),("uu","u"),
                     ("ay","e"),("ey","e"),("w","v"),("y","i")]
        for (a, b) in pairs { s = s.replacingOccurrences(of: a, with: b) }
        var out = ""
        for ch in s where out.last != ch { out.append(ch) }
        return out
    }

    private func skeleton(_ word: String) -> String {
        let fk = phoneticKey(word).replacingOccurrences(of: "z", with: "j").replacingOccurrences(of: "d", with: "t")
        guard let first = fk.first else { return "" }
        let vowels: Set<Character> = ["a","e","i","o","u"]
        return String(first) + String(fk.dropFirst().filter { !vowels.contains($0) })
    }

    private func similarity(_ a: String, _ b: String) -> Double {
        if a == b { return 1.0 }
        let ac = Array(a), bc = Array(b)
        if ac.isEmpty || bc.isEmpty { return 0.0 }
        var dp = Array(0...bc.count)
        for i in 1...ac.count {
            var prev = i - 1
            dp[0] = i
            for j in 1...bc.count {
                let cur = dp[j]
                let cost = ac[i - 1] == bc[j - 1] ? 0 : 1
                dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
                prev = cur
            }
        }
        return 1.0 - Double(dp[bc.count]) / Double(max(ac.count, bc.count))
    }

    func cleanAndApply(_ raw: String) -> String {
        ensureLoaded()
        var text = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if text.isEmpty { return "" }

        text = text.replacingOccurrences(of: #"\b(um+|uh+|er+|ah+|hmm+)\b[,\s]*"#, with: " ", options: [.regularExpression, .caseInsensitive])
        text = text.replacingOccurrences(of: #"\s{2,}"#, with: " ", options: .regularExpression).trimmingCharacters(in: .whitespaces)

        let ud = sharedDefaults()
        let userName = (ud.string(forKey: "user_name") ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let words = ud.stringArray(forKey: "words") ?? ["Clango"]
        var customMap: [String: String] = [:]
        var pri: [(String, String, String)] = []
        for item in words + [userName] {
            for part in item.split(whereSeparator: { !$0.isLetter && !$0.isNumber }) {
                let w = String(part)
                let low = w.lowercased()
                let disp = w.contains(where: \.isUppercase) ? w : w.capitalized
                if customMap[low] == nil { customMap[low] = disp }
                if low.count >= 4 && !commonEnglish.contains(low) {
                    pri.append((low, phoneticKey(low), disp))
                }
            }
        }

        let ns = text as NSString
        if let rx = try? NSRegularExpression(pattern: #"\b[A-Za-z][A-Za-z0-9_]*\b"#) {
            var pieces: [String] = []
            var cursor = 0
            for m in rx.matches(in: text, range: NSRange(location: 0, length: ns.length)) {
                if m.range.location > cursor {
                    pieces.append(ns.substring(with: NSRange(location: cursor, length: m.range.location - cursor)))
                }
                let tok = ns.substring(with: m.range)
                let low = tok.lowercased()
                var repl = tok
                if let c = customMap[low] {
                    repl = c
                } else if let d = directMap[low] {
                    repl = d
                } else if low.count >= 3 && !commonEnglish.contains(low) {
                    if let ind = indianNames[low] {
                        repl = ind
                    } else if low.count >= 4 {
                        let pk = phoneticKey(low)
                        let sk = skeleton(low)
                        var bestScore = 0.0
                        var bestVal: String?
                        for (pLow, pPk, pDisp) in pri where abs(pLow.count - low.count) <= 2 {
                            let skSim = (sk.count >= 3 && pk.first == pPk.first) ? similarity(sk, skeleton(pLow)) * 0.92 : 0.0
                            let sc = max(similarity(low, pLow), max(similarity(pk, pPk), skSim))
                            if sc > bestScore { bestScore = sc; bestVal = pDisp }
                        }
                        if let bv = bestVal, bestScore >= 0.70 {
                            repl = bv
                        } else if let ip = indianPhonetic[pk] {
                            repl = ip
                        }
                    }
                }
                pieces.append(repl)
                cursor = m.range.location + m.range.length
            }
            if cursor < ns.length { pieces.append(ns.substring(from: cursor)) }
            text = pieces.joined()
        }

        // Paired user_name recovery
        let parts = userName.split(whereSeparator: { !$0.isLetter }).map { String($0) }.filter { $0.count >= 3 }
        if parts.count >= 2, let fn = parts.first?.capitalized, let ln = parts.last?.capitalized {
            let fnFk = phoneticKey(fn)
            let lnSk = skeleton(ln)
            let escapedLn = NSRegularExpression.escapedPattern(for: ln)
            let escapedFn = NSRegularExpression.escapedPattern(for: fn)
            if let rxA = try? NSRegularExpression(pattern: "\\b([A-Za-z]{4,})\\s+(\(escapedLn))\\b", options: .caseInsensitive) {
                let s = text as NSString
                for m in rxA.matches(in: text, range: NSRange(location: 0, length: s.length)).reversed() {
                    let w1 = s.substring(with: m.range(at: 1)).lowercased()
                    if w1 != fn.lowercased() && !commonEnglish.contains(w1) {
                        let fk = phoneticKey(w1)
                        let glides: Set<Character> = ["j","i","y","e"]
                        if similarity(fk, fnFk) >= 0.44 || (fk.first.map { glides.contains($0) } == true && fnFk.first.map { glides.contains($0) } == true) {
                            text = (text as NSString).replacingCharacters(in: m.range, with: "\(fn) \(ln)")
                        }
                    }
                }
            }
            if let rxB = try? NSRegularExpression(pattern: "\\b(\(escapedFn))\\s+([A-Za-z]{4,})\\b", options: .caseInsensitive) {
                let s = text as NSString
                for m in rxB.matches(in: text, range: NSRange(location: 0, length: s.length)).reversed() {
                    let w2 = s.substring(with: m.range(at: 2)).lowercased()
                    if w2 != ln.lowercased() && !commonEnglish.contains(w2) && similarity(skeleton(w2), lnSk) >= 0.66 {
                        text = (text as NSString).replacingCharacters(in: m.range, with: "\(fn) \(ln)")
                    }
                }
            }
        }

        if let first = text.first {
            text = String(first).uppercased() + text.dropFirst()
        }
        if let last = text.last, !".!?".contains(last) {
            text += "."
        }
        return text
    }
}
