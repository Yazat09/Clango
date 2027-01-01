"""Pre-installed English dictionary (dwyl/english-words) + categorized Indian names dictionary."""

from __future__ import annotations

import difflib
import re
import threading
from pathlib import Path
from typing import Optional

from theme import get_resource_path

_WORD_RE = re.compile(r"[A-Za-z]+(?:'[A-Za-z]+)?")

# Common lowercase English words that also appear in name lists — never force-capitalize mid-sentence
_COMMON_ENGLISH_LOWER = frozenset({
    "a", "an", "am", "as", "at", "be", "by", "do", "go", "he", "hi", "if", "in", "is", "it",
    "me", "my", "no", "of", "on", "or", "so", "to", "up", "us", "we", "all", "and", "are",
    "art", "ash", "bad", "bag", "bar", "bat", "bay", "bed", "bet", "big", "bit", "box", "boy",
    "bud", "bug", "bus", "but", "buy", "can", "cap", "car", "cat", "cup", "cut", "dad", "day",
    "den", "dev", "dew", "die", "dig", "dim", "dip", "dog", "dot", "dry", "due", "ear", "eat",
    "end", "era", "eve", "eye", "fan", "far", "fat", "few", "fin", "fit", "fix", "fly", "for",
    "fun", "gap", "gas", "get", "god", "got", "gun", "guy", "had", "has", "hat", "her", "him",
    "his", "hit", "hot", "how", "ice", "ink", "jam", "jar", "jay", "jet", "job", "joy", "key",
    "kid", "kin", "kit", "lad", "lap", "law", "lay", "led", "leg", "let", "lid", "lie", "lip",
    "lit", "log", "lot", "low", "mad", "man", "map", "mat", "may", "men", "met", "mid", "mix",
    "mom", "mud", "mug", "net", "new", "nil", "nod", "nor", "not", "now", "nut", "oak", "odd",
    "off", "oil", "old", "one", "our", "out", "owe", "own", "pad", "pal", "pan", "pat", "pay",
    "pen", "per", "pet", "pie", "pin", "pit", "pod", "pop", "pot", "pro", "pub", "put", "ram",
    "ran", "rat", "raw", "ray", "red", "rid", "rim", "rob", "rod", "row", "rub", "rug", "run",
    "sad", "sat", "saw", "say", "sea", "see", "set", "she", "shy", "sin", "sip", "sir", "sit",
    "six", "sky", "son", "sow", "spa", "spy", "sub", "sum", "sun", "tab", "tag", "tan", "tap",
    "tax", "tea", "ten", "the", "tie", "tin", "tip", "toe", "ton", "too", "top", "toy", "try",
    "two", "use", "van", "via", "war", "was", "wax", "way", "web", "wed", "wet", "who", "why",
    "win", "wit", "won", "yes", "yet", "you", "zip", "zoo", "rose", "mark", "hope", "grace",
    "love", "rain", "star", "moon", "gold", "bell", "blue", "deep", "fair", "fine", "free",
    "gift", "good", "hero", "jade", "king", "luck", "main", "maya", "mild", "mint", "name",
    "nice", "nova", "opal", "page", "palm", "park", "path", "pear", "pine", "pink", "pure",
    "real", "rich", "rock", "ruby", "sage", "said", "sand", "silk", "snow", "song", "soul",
    "swan", "tall", "team", "time", "tone", "true", "veer", "vest", "view", "warm", "wave",
    "west", "wild", "will", "wind", "wise", "wish", "wood", "word", "work", "zero", "zone",
    # Everyday words that happen to overlap short/ambiguous entries — never force-capitalize mid-sentence
    "miss", "dash", "park", "faith", "may", "june", "april", "august", "john", "paul", "peter",
    "sam", "tom", "ben", "dan", "max", "leo", "lily", "daisy", "iris", "pearl", "amber", "dawn",
    "john", "pal", "ram", "man", "son", "pat", "sen", "dev", "om",
})

# High-frequency grammar/stop words never split-merged into surnames
_SPLIT_STOP_WORDS = frozenset({
    "the", "a", "an", "in", "on", "at", "to", "for", "of", "by", "with", "from", "is", "are",
    "was", "were", "am", "be", "been", "my", "your", "our", "his", "her", "their", "it", "its",
    "this", "that", "these", "those", "and", "or", "but", "not", "no", "yes", "he", "she", "we",
    "they", "you", "i", "me", "him", "us", "them", "do", "did", "does", "have", "has", "had",
    "will", "would", "can", "could", "should", "may", "might", "very", "just", "also", "all",
})

# Top pan-India surnames + given names included in speech decoder context after user_name & Words
_INDIAN_PROMPT_SEED = (
    "Bhavsar, Sharma, Verma, Patel, Singh, Kumar, Gupta, Joshi, Mehta, Shah, Kulkarni, "
    "Deshmukh, Deshpande, Nair, Iyer, Iyengar, Reddy, Rao, Agarwal, Jain, Chatterjee, "
    "Mukherjee, Banerjee, Kapoor, Malhotra, Choudhary, Yadav, Tiwari, Mishra, Pandey, "
    "Dubey, Saxena, Trivedi, Bhatt, Chauhan, Rajput, Rathore, Solanki, Jadeja, Parmar, "
    "Gohil, Aarav, Vihaan, Aditya, Arjun, Priya, Ananya, Rohan, Vikram, Siddharth, "
    "Kavya, Shreya, Ishaan, Kabir, Diya, Aditi, Pooja"
)

INDIAN_NAME_FILES = [
    ("names_first_male.txt", "Male First Name"),
    ("names_first_female.txt", "Female First Name"),
    ("names_first_unisex.txt", "Unisex First Name"),
    ("names_last.txt", "Indian Last Name"),
]

# Common Hindi / Hinglish / Indian English speech-to-text misspellings -> canonical spelling
_HINDI_CANONICAL_WORDS: dict[str, str] = {
    # Indian English & Hinglish vocabulary
    "lack": "lakh",  # handled carefully with numeric/currency context below
    "laks": "lakhs",
    "lac": "lakh",
    "lacs": "lakhs",
    "cror": "crore",
    "crors": "crores",
    "rupe": "rupee",
    "rupes": "rupees",
    "rupies": "rupees",
    "rupy": "rupee",
    "namastey": "namaste",
    "namastay": "namaste",
    "namaskar": "namaskar",
    "dhanyavad": "dhanyawad",
    "dhanyavaad": "dhanyawad",
    "shukria": "shukriya",
    "bhaya": "bhaiya",
    "bhiya": "bhaiya",
    "didee": "didi",
    "paner": "paneer",
    "biriyani": "biryani",
    "chapatis": "chapatis",
    "achha": "accha",
    "acha": "accha",
    "thik": "theek",
    "teek": "theek",
    "bahut": "bahut",
    "bilkul": "bilkul",
    "zaroor": "zaroor",
    "jarur": "zaroor",
    "swagat": "swagat",
    "parivar": "parivar",
    "mandir": "mandir",
    "prasad": "prasad",
    # Indian festivals & places
    "diwali": "Diwali",
    "deepavali": "Deepavali",
    "holi": "Holi",
    "navratri": "Navratri",
    "ganpati": "Ganpati",
    "rakhi": "Rakhi",
    "mumbai": "Mumbai",
    "mumbay": "Mumbai",
    "delhi": "Delhi",
    "pune": "Pune",
    "puna": "Pune",
    "bengaluru": "Bengaluru",
    "bangaluru": "Bengaluru",
    "banglore": "Bengaluru",
    "bangalore": "Bengaluru",
    "hyderabad": "Hyderabad",
    "hydrabad": "Hyderabad",
    "ahmedabad": "Ahmedabad",
    "ahemadabad": "Ahmedabad",
    "ahmadabad": "Ahmedabad",
    "vadodara": "Vadodara",
    "surat": "Surat",
    "jaipur": "Jaipur",
    "kolkata": "Kolkata",
    "chennai": "Chennai",
    "indore": "Indore",
    "bhopal": "Bhopal",
    "lucknow": "Lucknow",
    "gujarat": "Gujarat",
    "gujrat": "Gujarat",
    "maharashtra": "Maharashtra",
    "maharastra": "Maharashtra",
    "rajasthan": "Rajasthan",
    "bharat": "Bharat",
    "india": "India",
    # App name & frequently misheard Hindi / Indian names
    "clengo": "Clango",
    "clongo": "Clango",
    "klango": "Clango",
    "clanga": "Clango",
    "clangu": "Clango",
    "clayngo": "Clango",
    "cleango": "Clango",
    "clango": "Clango",
    "bavsar": "Bhavsar",
    "bhasvar": "Bhavsar",
    "bhavsr": "Bhavsar",
    "bawsaer": "Bhavsar",
    "boaser": "Bhavsar",
    "yashat": "Yajat",
    "yajath": "Yajat",
    "yajat": "Yajat",
    "yazat": "Yazat",
    "koolkarni": "Kulkarni",
    "culkarni": "Kulkarni",
    "dashmukh": "Deshmukh",
    "dishmukh": "Deshmukh",
    "deshmook": "Deshmukh",
    "deshpandey": "Deshpande",
    "chaudhari": "Choudhary",
    "choudhari": "Choudhary",
    "chaterjee": "Chatterjee",
    "mukerji": "Mukherjee",
    "banerji": "Banerjee",
    "subramanyan": "Subramanian",
    "shrivastav": "Srivastava",
    "shrivastava": "Srivastava",
    "pria": "Priya",
    "preeya": "Priya",
    "rohn": "Rohan",
    "arav": "Aarav",
    "arhav": "Aarav",
    "anaya": "Ananya",
    "aditee": "Aditi",
    "dipika": "Deepika",
    "deepeka": "Deepika",
    "vikrm": "Vikram",
    "sidharth": "Siddharth",
    "sharma": "Sharma",
    "sarma": "Sharma",
    "aggarwal": "Agarwal",
    "chaudhary": "Choudhary",
    "puja": "Pooja",
    "ishan": "Ishaan",
    "vihan": "Vihaan",
    "reyans": "Reyansh",
    "shreya": "Shreya",
    "kavya": "Kavya",
    "tanvi": "Tanvi",
    "sneha": "Sneha",
    "arjun": "Arjun",
    "kabir": "Kabir",
}

_HINDI_MULTI_FIXES: list[tuple[str, str]] = [
    (r"\bmyself\s+featured\s+passer\b", "Myself Yajat Bhavsar"),
    (r"\bfeatured\s+passer\b", "Yajat Bhavsar"),
    (r"\bejat\s+bowser\b", "Yajat Bhavsar"),
    (r"\byajat\s+bhasvar\b", "Yajat Bhavsar"),
    (r"\bya\s+jat\b", "Yajat"),
    (r"\bbhav\s+sar\b", "Bhavsar"),
    (r"\b(\d+|one|two|three|four|five|six|seven|eight|nine|ten|twenty|fifty|hundred)\s+lack(s?)\b", r"\1 lakh\2"),
    (r"\black(s?)\s+rupee(s?)\b", r"lakh\1 rupee\2"),
]


def _phonetic_key_indian(word: str) -> str:
    """Normalize Hindi/Indian aspiration & vowel doubling so misheard names match canonically."""
    s = (word or "").strip().lower()
    if len(s) < 4 or not s.isalpha():
        return ""
    for a, b in (
        ("bh", "b"), ("dh", "d"), ("gh", "g"), ("kh", "k"), ("ph", "f"),
        ("th", "t"), ("sh", "s"), ("chh", "ch"), ("zh", "j"),
        ("aa", "a"), ("ee", "i"), ("ii", "i"), ("oo", "u"), ("uu", "u"),
        ("ay", "e"), ("ey", "e"), ("w", "v"), ("y", "i"),
    ):
        s = s.replace(a, b)
    # Collapse consecutive duplicate characters
    out = [s[0]]
    for ch in s[1:]:
        if ch != out[-1]:
            out.append(ch)
    return "".join(out)


def _consonant_skeleton(word: str) -> str:
    """Compact consonant skeleton preserving initial char to match phonetic spellings like bawsaer->bhavsar."""
    fk = _indian_fuzzy_key(word)
    if not fk:
        return ""
    return fk[0] + "".join(ch for ch in fk[1:] if ch not in "aeiou")


def _indian_fuzzy_key(word: str) -> str:
    """Broader phonetic key used strictly for safe fuzzy matching on unknown non-English tokens."""
    s = _phonetic_key_indian(word)
    if not s:
        return ""
    return s.replace("z", "j").replace("d", "t").replace("q", "k")


class EnglishDictionary:
    """Thread-safe English dictionary + categorized Indian names dictionary."""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = path or self._find_dictionary_file()
        self._words: frozenset[str] = frozenset()
        self._english_only: frozenset[str] = frozenset()
        self._sorted_words: list[str] = []
        self._by_prefix2: dict[str, list[str]] = {}
        # Categorized Indian names
        self._indian_names: dict[str, str] = {}            # lowercase -> Title Case display
        self._indian_categories: dict[str, list[str]] = {} # lowercase -> list of category labels
        self._indian_phonetic: dict[str, str] = {}         # phonetic key -> canonical Title Case name
        self._indian_fuzzy_by_len: dict[int, list[tuple[str, str, str]]] = {}  # len(fKey) -> [(low, fKey, display)]
        self._indian_counts: dict[str, int] = {}
        self._loaded = False
        self._lock = threading.Lock()
        self._error = ""

    @staticmethod
    def _find_dictionary_file() -> Path:
        for candidate in (
            get_resource_path("Resources", "words_alpha.txt"),
            get_resource_path("assets", "words_alpha.txt"),
            get_resource_path("Resources", "words.txt"),
        ):
            if candidate.exists():
                return candidate
        return get_resource_path("Resources", "words_alpha.txt")

    def _load_indian_names(self) -> None:
        names_dir = get_resource_path("Resources", "indian_names")
        if not names_dir.exists():
            return
        names_map: dict[str, str] = {}
        cats_map: dict[str, list[str]] = {}
        counts: dict[str, int] = {}

        for fname, label in INDIAN_NAME_FILES:
            fpath = names_dir / fname
            if not fpath.exists():
                continue
            cnt = 0
            try:
                with fpath.open("r", encoding="utf-8", errors="ignore") as fh:
                    for line in fh:
                        raw = line.strip()
                        if not raw:
                            continue
                        low = raw.lower()
                        display = raw if any(ch.isupper() for ch in raw) else raw.title()
                        names_map.setdefault(low, display)
                        bucket = cats_map.setdefault(low, [])
                        if label not in bucket:
                            bucket.append(label)
                        cnt += 1
            except Exception:
                pass
            counts[label] = cnt

        self._indian_names = names_map
        self._indian_categories = cats_map
        self._indian_counts = counts
        # Expanded Indian name fuzzy & phonetic index (do NOT let 370k archaic English words block real surnames!)
        self._indian_names_full = names_map  # includes all 5,040 Indian first + last names
        phon: dict[str, str] = {}
        fuzzy_buckets: dict[int, list[tuple[str, str, str]]] = {}
        seen_fkeys: set[str] = set()
        for low, display in names_map.items():
            if len(low) >= 4 and low not in _COMMON_ENGLISH_LOWER:
                pk = _phonetic_key_indian(low)
                if pk and pk not in phon:
                    phon[pk] = display
                fk = _indian_fuzzy_key(low)
                if fk and len(fk) >= 4 and fk not in seen_fkeys:
                    seen_fkeys.add(fk)
                    fuzzy_buckets.setdefault(len(fk), []).append((low, fk, display))
        self._indian_phonetic = phon
        self._indian_fuzzy_by_len = fuzzy_buckets

    def ensure_loaded(self) -> bool:
        if self._loaded:
            return bool(self._words or self._indian_names)
        with self._lock:
            if self._loaded:
                return bool(self._words or self._indian_names)

            self._load_indian_names()
            raw_set: set[str] = set()
            prefix_map: dict[str, list[str]] = {}

            if self.path.exists():
                try:
                    with self.path.open("r", encoding="utf-8", errors="ignore") as fh:
                        for line in fh:
                            w = line.strip().lower()
                            if not w:
                                continue
                            raw_set.add(w)
                            key = w[:2] if len(w) >= 2 else w
                            bucket = prefix_map.get(key)
                            if bucket is None:
                                prefix_map[key] = [w]
                            else:
                                bucket.append(w)
                except Exception as exc:
                    self._error = str(exc)
            else:
                self._error = f"Dictionary file not found: {self.path}"

            # Keep pure English dictionary set separate so ordinary English words
            # are NEVER auto-capitalized or mistaken for Indian names!
            self._english_only = frozenset(raw_set)

            # Also merge Indian names into fast lookup/prefix index
            for low in self._indian_names:
                if low not in raw_set:
                    raw_set.add(low)
                    key = low[:2] if len(low) >= 2 else low
                    prefix_map.setdefault(key, []).append(low)

            self._words = frozenset(raw_set)
            self._by_prefix2 = prefix_map
            self._sorted_words = sorted(raw_set)
            self._loaded = True
            return bool(self._words)

    def preload_async(self, on_ready=None) -> None:
        def _run() -> None:
            ok = self.ensure_loaded()
            if on_ready:
                try:
                    on_ready(ok, self.count)
                except Exception:
                    pass

        threading.Thread(target=_run, daemon=True).start()

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    @property
    def count(self) -> int:
        return len(self._words)

    @property
    def indian_name_count(self) -> int:
        return len(self._indian_names)

    @property
    def indian_counts(self) -> dict[str, int]:
        return dict(self._indian_counts)

    @property
    def error(self) -> str:
        return self._error

    def contains(self, word: str) -> bool:
        if not word:
            return False
        self.ensure_loaded()
        return word.strip().lower() in self._words

    def indian_name_categories(self, word: str) -> list[str]:
        if not word:
            return []
        self.ensure_loaded()
        return list(self._indian_categories.get(word.strip().lower(), []))

    def prefix_search(self, prefix: str, limit: int = 24) -> list[str]:
        p = (prefix or "").strip().lower()
        if not p:
            return []
        self.ensure_loaded()
        key = p[:2] if len(p) >= 2 else p
        candidates = self._by_prefix2.get(key, []) if len(p) >= 2 else self._sorted_words
        out: list[str] = []
        for w in candidates:
            if w.startswith(p):
                out.append(self._indian_names.get(w, w))
                if len(out) >= limit:
                    break
        return out

    def suggest(self, word: str, limit: int = 6) -> list[str]:
        w = (word or "").strip().lower()
        if not w:
            return []
        self.ensure_loaded()
        key = w[:2] if len(w) >= 2 else w
        pool = self._by_prefix2.get(key, [])
        if not pool:
            return []
        filtered = [cand for cand in pool if abs(len(cand) - len(w)) <= 2]
        if len(filtered) > 12000:
            filtered = filtered[:12000]
        matches = difflib.get_close_matches(w, filtered, n=limit, cutoff=0.72)
        return [self._indian_names.get(m, m) for m in matches]

    def find_unknown_words(self, text: str, custom_vocab: list[str] | None = None) -> list[str]:
        if not text or not self.ensure_loaded():
            return []
        custom_low = {c.strip().lower() for c in (custom_vocab or []) if c.strip()}
        seen: set[str] = set()
        unknown: list[str] = []
        for tok in _WORD_RE.findall(text):
            low = tok.lower()
            if len(low) <= 1 or low in seen:
                continue
            seen.add(low)
            if low in self._words or low in custom_low:
                continue
            base = low.split("'")[0]
            if base in self._words or base in custom_low:
                continue
            unknown.append(tok)
        return unknown

    def _fuzzy_match_priority(
        self,
        tok_low: str,
        priority_entries: list[tuple[str, str, str]],
        cutoff: float = 0.66,
    ) -> str | None:
        """Match an unknown non-English token against user_name tokens & custom Words."""
        if len(tok_low) < 4 or not tok_low.isalpha():
            return None
        tok_fk = _indian_fuzzy_key(tok_low)
        best_disp: str | None = None
        best_score = 0.0
        for p_low, p_fk, p_disp in priority_entries:
            if abs(len(p_low) - len(tok_low)) > 2:
                continue
            r_raw = difflib.SequenceMatcher(None, tok_low, p_low).ratio()
            r_phon = difflib.SequenceMatcher(None, tok_fk, p_fk).ratio() if (tok_fk and p_fk) else 0.0
            t_skel = _consonant_skeleton(tok_low)
            p_skel = _consonant_skeleton(p_low)
            r_skel = difflib.SequenceMatcher(None, t_skel, p_skel).ratio() if (len(t_skel) >= 3 and len(p_skel) >= 3 and tok_fk[0] == p_fk[0]) else 0.0
            score = max(r_raw, r_phon, r_skel * 0.92)
            # Handle initial v/y/e/i vowel-glide confusion (e.g., 'vijad'/'ejat' -> 'Yajat')
            if len(tok_fk) >= 4 and len(p_fk) >= 4 and tok_fk[1:] == p_fk[1:] and (
                tok_fk[0] in ("v", "i", "e", "w", "y") and p_fk[0] in ("v", "i", "e", "w", "y")
            ):
                score = max(score, 0.85)
            # Handle single-consonant-drop/glide mishearings on user's own name (e.g., 'vidad' -> 'Yajat')
            if len(tok_fk) >= 5 and len(p_fk) >= 5 and tok_fk[2] == p_fk[2] and tok_fk[-1] == p_fk[-1]:
                if tok_fk[0] in ("v", "w", "y", "i", "e") and p_fk[0] in ("v", "w", "y", "i", "e"):
                    score = max(score, 0.72)
            if score > best_score:
                best_score = score
                best_disp = p_disp
        return best_disp if best_score >= cutoff else None

    @staticmethod
    def indian_prompt_seed() -> str:
        """Return compact pan-India name & surname bias string for the speech decoder."""
        return _INDIAN_PROMPT_SEED

    def _merge_split_indian_names(self, text: str, user_name: str = "") -> str:
        """Rejoin two-token ASR splits of Indian names/surnames (e.g., 'desh mukh' -> 'Deshmukh', 'bow sir' -> 'Bhavsar')."""
        tokens = re.split(r"(\s+)", text)
        if len(tokens) < 3:
            return text
        user_lows = {p.lower(): p for p in re.findall(r"[A-Za-z]{4,}", user_name or "")}
        out: list[str] = []
        i = 0
        while i < len(tokens):
            if i + 2 < len(tokens) and tokens[i].isalpha() and tokens[i + 1].isspace() and tokens[i + 2].isalpha():
                w1, w2 = tokens[i], tokens[i + 2]
                w1l, w2l = w1.lower(), w2.lower()
                if w1l not in _SPLIT_STOP_WORDS and w2l not in _SPLIT_STOP_WORDS:
                    joined = w1l + w2l
                    if len(joined) >= 6:
                        # 1) Exact match in user_name or 5,040 Indian names
                        if joined in user_lows:
                            disp = user_lows[joined]
                            out.append(disp if any(c.isupper() for c in disp) else disp.title())
                            i += 3
                            continue
                        if joined in self._indian_names and joined not in _COMMON_ENGLISH_LOWER:
                            out.append(self._indian_names[joined])
                            i += 3
                            continue
                        # 2) Phonetic key match across longer Indian surnames (e.g., 'dash mook'->Deshmukh, 'cool carney'->Kulkarni)
                        if len(joined) >= 7:
                            jpk = _phonetic_key_indian(joined)
                            if jpk and jpk in self._indian_phonetic and jpk[0] == joined[0]:
                                out.append(self._indian_phonetic[jpk])
                                i += 3
                                continue
            out.append(tokens[i])
            i += 1
        return "".join(out)
    def _fuzzy_match_indian_list(self, tok_low: str) -> str | None:
        """Safely match an unknown non-English token (>= 4 chars) against all 5,040 Indian names."""
        if len(tok_low) < 4 or not tok_low.isalpha():
            return None
        fk = _indian_fuzzy_key(tok_low)
        if len(fk) < 4:
            return None
        best_disp: str | None = None
        best_score = 0.0
        for blen in (len(fk) - 1, len(fk), len(fk) + 1):
            for cand_low, cand_fk, cand_disp in self._indian_fuzzy_by_len.get(blen, ()):
                # Quick first-letter filter keeps lookup blazing fast (~0.1 ms) and avoids false positives
                if cand_fk[0] != fk[0] and not (
                    {cand_fk[0], fk[0]} <= {"v", "w", "y", "i"}
                    or {cand_fk[0], fk[0]} <= {"s", "c"}
                    or {cand_fk[0], fk[0]} <= {"j", "z"}
                ):
                    continue
                ratio = max(
                    difflib.SequenceMatcher(None, fk, cand_fk).ratio(),
                    difflib.SequenceMatcher(None, tok_low, cand_low).ratio(),
                )
                if ratio > best_score:
                    best_score = ratio
                    best_disp = cand_disp
        return best_disp if best_score >= 0.80 else None

    def apply_custom_casing(
        self,
        text: str,
        custom_vocab: list[str] | None = None,
        user_name: str = "",
    ) -> str:
        """Preserve exact casing of custom vocabulary words & user_name, fix common Hindi/Indian English
        misspellings & phonetic/fuzzy Indian names (5,040 names), while NEVER corrupting English words."""
        if not text:
            return text
        self.ensure_loaded()
        custom_map = {w.strip().lower(): w.strip() for w in (custom_vocab or []) if w.strip()}

        # Build prioritized match entries from the user's configured name + custom Words tab
        priority_entries: list[tuple[str, str, str]] = []
        seen_pri: set[str] = set()
        for src in list(custom_vocab or []) + ([user_name] if user_name else []):
            for piece in re.findall(r"[A-Za-z][A-Za-z0-9_]*", str(src or "")):
                pl = piece.lower()
                if len(pl) >= 4 and pl not in seen_pri and pl not in _COMMON_ENGLISH_LOWER:
                    seen_pri.add(pl)
                    disp = piece if any(c.isupper() for c in piece) else piece.title()
                    priority_entries.append((pl, _indian_fuzzy_key(pl), disp))
                    custom_map.setdefault(pl, disp)

        # Merge split Indian surnames/first names first (e.g., "desh mukh" -> "Deshmukh")
        text = self._merge_split_indian_names(text, user_name=user_name)

        # Context-aware multi-word Hindi / Indian English fixes
        for pat, repl in _HINDI_MULTI_FIXES:
            text = re.sub(pat, repl, text, flags=re.IGNORECASE)

        # Intro-phrase recovery for the user's configured name (e.g., "my name is yajor" -> "my name is Yajat")
        if priority_entries:
            _intro_re = re.compile(
                r"\b(my name is|myself|i am|i'm|this is|call me)\s+([A-Za-z]{4,})",
                flags=re.IGNORECASE,
            )

            def _intro_repl(m: re.Match[str]) -> str:
                prefix, name_tok = m.group(1), m.group(2)
                nl = name_tok.lower()
                if nl in self._english_only or nl in _COMMON_ENGLISH_LOWER:
                    return m.group(0)
                pm = self._fuzzy_match_priority(nl, priority_entries, cutoff=0.58)
                return f"{prefix} {pm}" if pm else m.group(0)

            text = _intro_re.sub(_intro_repl, text)

            # Paired-name recovery when user_name has 2+ words (e.g. "yezey Bhavsar" / "hello Yajat Bowser")
            name_parts = [p for p in re.findall(r"[A-Za-z]{3,}", user_name or "")]

            def _apply_pair(txt: str) -> str:
                if len(name_parts) < 2:
                    return txt
                fn_disp = name_parts[0] if any(c.isupper() for c in name_parts[0]) else name_parts[0].title()
                ln_disp = name_parts[-1] if any(c.isupper() for c in name_parts[-1]) else name_parts[-1].title()
                fn_fk, ln_fk = _indian_fuzzy_key(fn_disp), _indian_fuzzy_key(ln_disp)

                # Case A: "<misheard-first> <Surname>" anywhere (avoids non-overlapping regex skip)
                def _repl_a(m: re.Match[str]) -> str:
                    w1 = m.group(1)
                    w1l = w1.lower()
                    if w1l != fn_disp.lower() and w1l not in _COMMON_ENGLISH_LOWER:
                        w1fk = _indian_fuzzy_key(w1l)
                        if (
                            difflib.SequenceMatcher(None, w1fk, fn_fk).ratio() >= 0.44
                            or {w1fk[:1], fn_fk[:1]} <= {"j", "i", "y", "e"}
                        ):
                            return f"{fn_disp} {ln_disp}"
                    return m.group(0)

                # Case B: "<First> <misheard-surname>" anywhere
                def _repl_b(m: re.Match[str]) -> str:
                    w2 = m.group(2)
                    w2l = w2.lower()
                    if w2l != ln_disp.lower() and w2l not in _COMMON_ENGLISH_LOWER:
                        w2fk = _indian_fuzzy_key(w2l)
                        if (
                            difflib.SequenceMatcher(None, _consonant_skeleton(w2l), _consonant_skeleton(ln_disp)).ratio() >= 0.66
                            or difflib.SequenceMatcher(None, w2fk, ln_fk).ratio() >= 0.55
                        ):
                            return f"{fn_disp} {ln_disp}"
                    return m.group(0)

                txt = re.sub(rf"\b([A-Za-z]{{4,}})\s+({re.escape(ln_disp)})\b", _repl_a, txt, flags=re.IGNORECASE)
                txt = re.sub(rf"\b({re.escape(fn_disp)})\s+([A-Za-z]{{4,}})\b", _repl_b, txt, flags=re.IGNORECASE)
                return txt

            text = _apply_pair(text)
        else:
            _apply_pair = lambda s: s  # noqa: E731

        def _repl(m: re.Match[str]) -> str:
            tok = m.group(0)
            low = tok.lower()
            if low in custom_map:
                return custom_map[low]
            # Curated Hindi / Indian English & city/name corrections (skip bare 'lack' unless multi-rule hit)
            if low in _HINDI_CANONICAL_WORDS and low != "lack":
                return _HINDI_CANONICAL_WORDS[low]
            # Exact Indian name / surname match (never let 370k Scrabble words block real Indian surnames
            # like Patel, Kulkarni, Joshi, Shah, Reddy, Nair, Agarwal, Singh, Rohan — guard only true common English words!)
            if (
                low in self._indian_names
                and low not in _COMMON_ENGLISH_LOWER
                and len(low) >= 3
            ):
                return self._indian_names[low]
            # Context check for short ambiguous names ("Mr. Sen", "Mrs. Das", "Dr. Rao")
            # Only run phonetic / fuzzy name recovery on NON-COMMON tokens (>= 4 chars)
            if (
                len(low) >= 4
                and tok.isalpha()
                and low not in _COMMON_ENGLISH_LOWER
                and low not in self._english_only
            ):
                # 1) Prioritize the user's own configured name + custom Words tab
                if priority_entries:
                    pm = self._fuzzy_match_priority(low, priority_entries)
                    if pm:
                        return pm
                # 2) Exact phonetic key match across all 5,040 Indian names
                pk = _phonetic_key_indian(low)
                if pk and pk in self._indian_phonetic:
                    return self._indian_phonetic[pk]
                # 3) Safe high-threshold fuzzy phonetic match across all 5,040 Indian names
                fm = self._fuzzy_match_indian_list(low)
                if fm:
                    return fm
            return tok

        out = re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", _repl, text)
        return _apply_pair(out)


_SINGLETON: Optional[EnglishDictionary] = None


def get_dictionary() -> EnglishDictionary:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = EnglishDictionary()
    return _SINGLETON
