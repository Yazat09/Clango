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
})

INDIAN_NAME_FILES = [
    ("names_first_male.txt", "Male First Name"),
    ("names_first_female.txt", "Female First Name"),
    ("names_first_unisex.txt", "Unisex First Name"),
    ("names_last.txt", "Indian Last Name"),
]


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

    def apply_custom_casing(self, text: str, custom_vocab: list[str] | None = None) -> str:
        """Preserve exact casing of custom vocabulary words AND capitalize ONLY pure Indian names
        (never force-capitalize words that exist in the standard English dictionary!)."""
        if not text:
            return text
        self.ensure_loaded()
        custom_map = {w.strip().lower(): w.strip() for w in (custom_vocab or []) if w.strip()}

        def _repl(m: re.Match[str]) -> str:
            tok = m.group(0)
            low = tok.lower()
            if low in custom_map:
                return custom_map[low]
            # Only auto-capitalize if it is a pure Indian name NOT present in standard English words
            if (
                low in self._indian_names
                and low not in self._english_only
                and low not in _COMMON_ENGLISH_LOWER
                and len(low) >= 3
            ):
                return self._indian_names[low]
            return tok

        return re.sub(r"\b[A-Za-z][A-Za-z0-9_]*\b", _repl, text)


_SINGLETON: Optional[EnglishDictionary] = None


def get_dictionary() -> EnglishDictionary:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = EnglishDictionary()
    return _SINGLETON
