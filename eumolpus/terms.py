"""Terms Kokoro may say wrong: acronyms, product/company names, technical jargon, and math/symbols.

Kokoro reads text with misaki's English G2P (gold/silver dictionaries plus an eSpeak fallback for
out-of-vocabulary words). For acronyms it has to choose between spelling them out (KPI, GDPR) and
saying them as a word (SQL as "sequel", SAP as "sap"), and every company has its own habits. Words
and names that aren't in the dictionary fall back to eSpeak's spelling-to-sound rules and are often
mispronounced (Euler, Cauchy, Vite, Vercel, kubectl, pytest, Node.js, PaaS).

`find_terms` lists those terms with where they occur; `describe` adds how Kokoro actually says each
one in its sentence context plus alternatives ("spell it out", "say it as a word", or a suggested
rewrite), so Studio can offer one-click fixes for this lesson or for all lessons.
"""

from __future__ import annotations

import re
import threading
from dataclasses import asdict, dataclass, field, replace
from typing import Optional

from . import normalize
from .lesson import Lesson
from .narration import NarrationError, Text, parse_narration

# Full alphanumeric tokens (with optional internal apostrophe: MIT's, O'Reilly, don't).
# Keeping leading digits attached prevents "3D", "4K", "1080p", "2FA" from splitting into bogus letters.
TOKEN_RE = re.compile(r"[^\W_]+(?:['’][^\W\d_]+)?")
WORD_RE = re.compile(r"[^\W\d_][^\W_]*(?:['’][^\W\d_]+)?")  # kept for backwards compatibility
POSSESSIVE_RE = re.compile(r"['’]s$")
PRONOUNCED_RE = re.compile(r"\[[^\[\]]+\]\(/[^)]*/\)")  # [word](/phonemes/) is already decided
SENTENCE_RE = re.compile(r"[^.!?\n]*[.!?]?")
ORDINAL_OR_DECADE_RE = re.compile(r"^\d+(?:st|nd|rd|th|s|['’]s)$", re.IGNORECASE)
PLURAL_ACRONYM_RE = re.compile(r"^[A-Z]{2,}s$")
NUMERONYM_RE = re.compile(r"^[A-Za-z]\d+[A-Za-z]+$")  # k8s, i18n, l10n, a11y, W3C

# Dotted abbreviations misaki already pronounces well: protect them from splitting into single letters
# like "e", "g" (e.g.), "i", "e" (i.e.), "U", "S" (U.S.), "a", "m" (a.m.), "D" (Ph.D.).
DOTTED_ABBREV_RE = re.compile(
    r"(?<![\w])(?:(?:[A-Za-z]\.){2,}|Ph\.D\.|et al\.|(?:Dr|Mr|Mrs|Ms|Prof|Jr|Sr|St|vs|etc|Fig|No|Vol|Inc|Ltd|Corp)\.)(?![\w])"
)
# Dot-joined tech names where Kokoro either pauses at the dot (Node.js) or drops it (.NET).
DOT_TECH_RE = re.compile(
    r"(?<![\w.])(?:[A-Za-z][\w]*\.(?:js|ts|py|io|ai|net|NET)|\.NET)(?![\w])"
)
# Glued measurements whose unit misaki already reads cleanly (100MB, 2GB, 4TB, 1080p, 720p, 4K, 3D, 5G).
MEASUREMENT_RE = re.compile(
    r"^\d+(?:\.\d+)?(?:px|pt|em|rem|vh|vw|ms|ns|us|kg|mg|km|cm|mm|ml|dl|cl|gb|mb|kb|tb|pb|hz|khz|mhz|ghz|fps|bps|kbps|mbps|gbps|dpi|ppi|[kmgpdcwvasl])$",
    re.IGNORECASE,
)

# Roman numerals Kokoro spells out as letters ("Phase II" -> "Phase I I", "Level IV" -> "Level I V").
ROMAN_NUMERALS = {
    "II": "two", "III": "three", "VI": "six", "VII": "seven", "VIII": "eight", "IX": "nine",
    "XI": "eleven", "XII": "twelve", "XIII": "thirteen", "XIV": "fourteen", "XV": "fifteen",
    "XVI": "sixteen", "XVII": "seventeen", "XVIII": "eighteen", "XIX": "nineteen", "XX": "twenty",
}
# "IV" is ambiguous with medical "IV" ("I-V"), so only treat it as "four" after an ordinal cue word.
ROMAN_CUE_RE = re.compile(
    r"\b(?:phase|part|level|stage|type|grade|class|tier|step|section|chapter|module|unit|lesson|"
    r"book|volume|vol\.|act|scene|figure|fig\.|table|appendix|article|clause|annex|version|mark|"
    r"series|gen|generation|category|group|war|henry|louis|charles|george|edward|richard|"
    r"elizabeth|pope|john|paul|pius|leo|philip|alexander|peter|frederick|william|james)\s+$",
    re.IGNORECASE,
)

# Common ALL-CAPS English words (UI labels, headings, emphasis) that are almost never acronyms.
_COMMON_UPPER = frozenset({
    "ALL", "ALSO", "ALWAYS", "AN", "AND", "ANY", "ARE", "AS", "AT", "BE", "BEEN", "BEFORE", "BOTH",
    "BUT", "BY", "CAN", "CAUTION", "CHECK", "CLICK", "DANGER", "DO", "DOES", "DONE", "EACH", "END",
    "ENTER", "EVERY", "FALSE", "FAST", "FIVE", "FOR", "FOUR", "FREE", "FROM", "FULL", "GET", "HAS",
    "HAVE", "HE", "HER", "HERE", "HIGH", "HIS", "HOW", "IF", "IMPORTANT", "IN", "INTO", "IS", "ITS",
    "JUST", "KEEP", "LOW", "MAKE", "MAY", "ME", "MORE", "MOST", "MUST", "MY", "NEVER", "NEW", "NEXT",
    "NINE", "NO", "NONE", "NOT", "NOTE", "NOW", "OF", "OFF", "OK", "ON", "ONE", "ONLY", "OR", "OUR",
    "OUT", "OVER", "OWN", "PLEASE", "SAFE", "SEE", "SELECT", "SLOW", "SO", "SOME", "START", "STEP",
    "STOP", "SUCH", "TAKE", "TEN", "THAN", "THAT", "THE", "THEIR", "THEM", "THEN", "THERE", "THEY",
    "THIS", "THREE", "TO", "TOO", "TOP", "TRUE", "TWO", "UNDER", "UP", "USE", "VERY", "WARNING",
    "WAS", "WE", "WERE", "WHAT", "WHEN", "WHY", "WILL", "WITH", "YES", "YET", "YOU", "YOUR", "ZERO",
})

# Common English given names omitted from misaki's dictionary that eSpeak already pronounces well.
_COMMON_GIVEN_NAMES = frozenset({
    "aiden", "allen", "ashley", "ava", "avery", "betsy", "chloe", "dylan", "ethan", "hannah",
    "karl", "kylie", "lauren", "lucas", "megan", "mia", "monty", "nathan", "olivia", "quinn",
    "ryan", "sophia", "toby", "zoe",
})

SUFFIXES = ("'s", "’s", "s", "es", "ies", "ed", "d", "ied", "ing", "er", "ers", "ier", "iest",
            "est", "ly", "ness", "ment", "ments", "ful", "less", "able", "ible", "ity",
            "ize", "ise", "ized", "ised", "izing", "ising", "ist", "ists", "ism")
PREFIXES = ("un", "non", "sub", "pre", "post", "over", "under", "out", "mis", "auto", "multi",
            "anti", "super", "inter", "semi", "counter", "cross", "self", "in", "re")


@dataclass
class Term:
    text: str
    kind: str  # acronym | name | word | symbol (math or a symbol: how it is said, or that it is not said)
    count: int = 0
    slides: list = field(default_factory=list)  # slide numbers
    example: str = ""  # the first sentence it occurs in
    said: Optional[str] = None  # spelled | word | guess (filled by describe)
    phonemes: Optional[str] = None  # how Kokoro says it now, without a lexicon entry
    spelled: Optional[str] = None  # phonemes when spelled out letter by letter
    as_word: Optional[str] = None  # phonemes when read as a word
    entry: Optional[dict] = None  # {"scope": "lesson" | "all", "value": ...} if it is in a pronunciation list
    spoken: Optional[str] = None  # symbol: what the math rules say instead ("1/3" -> "one third")
    issue: Optional[str] = None  # symbol: why it is not spoken well, with a suggestion
    suggested: Optional[str] = None  # one-click suggested pronunciation ("two", "1.5", "dot net", ...)

    def to_json(self) -> dict:
        d = asdict(self)
        d["asWord"] = d.pop("as_word")
        return d


# Letter pairs that are rare in English words: used when misaki's full G2P isn't available.
_UNUSUAL = re.compile(
    r"^(?:ng|bj|tz|ts|ps|kn|pf|zs|sz|cz|dz|hr|vl|zh|kh|dj|eu|py)|bh|dh|kh|zh|jh|cz|sz|zs|ij|aa|ii|uu|yy|"
    r"kk|ww|vv|jj|hh|fk|kt|gm|sg|nh|q(?!u)|[^aeiouy]{4}|(?:oe|ai|ault|ois|ier|iz)$|[iou]$"
)


def looks_english(word: str) -> bool:
    """Plain ASCII, one capital, nothing unusual: Kokoro's spelling rules usually get it right."""
    low = word.lower()
    return word.isascii() and word[1:] == low[1:] and len(word) <= 9 and not _UNUSUAL.search(low)


def is_acronym(w: str, lex=None) -> bool:
    if not w or ORDINAL_OR_DECADE_RE.match(w) or MEASUREMENT_RE.match(w):
        return False
    # Plural acronyms: APIs, KPIs, URLs, PDFs, SLAs, LLMs, IDs, FAQs.
    if PLURAL_ACRONYM_RE.match(w):
        base = w[:-1]
        if base in _COMMON_UPPER or base in ROMAN_NUMERALS:
            return False
        if lex is not None and len(base) >= 5 and base not in lex.golds and _in_english_dict(base.lower(), lex):
            return False
        return True
    letters = [c for c in w if c.isalpha()]
    has_digit = any(c.isdigit() for c in w)
    if has_digit:
        # S3, S4HANA, B2B, MP4, 2FA, OAuth2, SOC2, W3C: either starts with uppercase letter,
        # or has 2+ uppercase letters (so 3D, 4K, 5G, 1080p aren't flagged as acronyms).
        uppers = sum(c.isupper() for c in letters)
        if uppers == 0:
            return False
        if w[0].isdigit():
            return uppers >= 2 and all(c.isupper() for c in letters)
        return True
    if len(letters) < 2 or not all(c.isupper() for c in letters):
        return False
    if w in _COMMON_UPPER or w in ROMAN_NUMERALS:
        return False
    # Long ALL-CAPS ordinary English words (IMPORTANT, WARNING, SUMMARY, SAFETY): not acronyms
    # unless explicitly listed as uppercase acronyms in misaki's gold dictionary (CRISPR, HIPAA, UNESCO).
    if lex is not None and len(w) >= 5 and w not in lex.golds and _in_english_dict(w.lower(), lex):
        return False
    return True


_lexicons: dict[bool, object] = {}
_g2ps: dict[bool, object] = {}
_lock = threading.Lock()
G2P_LOCK = threading.RLock()
_phoneme_cache: dict[tuple[int, str], Optional[str]] = {}
_terms_cache: dict[tuple, list[Term]] = {}
_desc_cache: dict[tuple, tuple[Optional[str], Optional[str], Optional[str], Optional[str]]] = {}


def _is_british(voice: Optional[str]) -> bool:
    return bool(voice and voice.strip().lower().startswith("b"))


def register_g2p(british: bool, instance) -> None:
    """Share an already-initialized misaki English G2P instance (e.g. from KokoroEngine)."""
    if instance is None:
        return
    with _lock:
        if british not in _g2ps or not _g2ps[british]:
            _g2ps[british] = instance
        if british not in _lexicons and getattr(instance, "lexicon", None) is not None:
            _lexicons[british] = instance.lexicon


def dictionary(british: bool = False):
    """misaki's English dictionary (gold and silver words), or None without misaki."""
    with _lock:
        if british not in _lexicons:
            existing = _g2ps.get(british)
            if existing and getattr(existing, "lexicon", None) is not None:
                _lexicons[british] = existing.lexicon
            else:
                try:
                    from misaki import en

                    _lexicons[british] = en.Lexicon(british=british)
                except Exception:  # noqa: BLE001 - no misaki (tests, Copilot skill): no name detection
                    _lexicons[british] = False
        return _lexicons[british] or None


def g2p(british: bool = False):
    """misaki's G2P set up the way Kokoro's pipeline sets it up, or None."""
    with _lock:
        if british not in _g2ps:
            try:
                import warnings

                warnings.filterwarnings("ignore", category=FutureWarning)
                from misaki import en, espeak

                try:
                    fallback = espeak.EspeakFallback(british=british)
                except Exception:  # noqa: BLE001
                    fallback = None
                inst = en.G2P(trf=False, british=british, fallback=fallback, unk="")
                _g2ps[british] = inst
                if british not in _lexicons and getattr(inst, "lexicon", None) is not None:
                    _lexicons[british] = inst.lexicon
            except Exception:  # noqa: BLE001
                _g2ps[british] = False
        return _g2ps[british] or None


def _in_english_dict(low: str, lex) -> bool:
    return low in lex.golds or low in lex.silvers


def _is_gold_word(low: str, lex) -> bool:
    return len(low) >= 2 and low in lex.golds and low.islower()


def _is_known_base(low: str, lex) -> bool:
    if _is_gold_word(low, lex):
        return True
    for suf in ("s", "es", "ed", "d", "ing"):
        if low.endswith(suf) and len(low) > len(suf) + 2:
            b = low[: -len(suf)]
            if _is_gold_word(b, lex) or _is_gold_word(b + "e", lex):
                return True
    return False


def is_english_derivation(word: str, lex) -> bool:
    """True for regular English prefix/suffix derivations or compounds of known dictionary words
    (diverter, keyframes, playhead, unreviewed, inline, copied), so eSpeak fallbacks on them don't
    clutter the Words tab."""
    if not word or any(c.isupper() for c in word[1:]):
        return False
    low = word.lower()
    if not low.isascii() or not low.isalpha():
        return False
    for suf in SUFFIXES:
        if suf in ("'s", "’s"):
            continue
        if low.endswith(suf) and len(low) > len(suf) + 2:
            base = low[: -len(suf)]
            cands = [base, base + "e"]
            if suf in ("ies", "ied", "ier", "iest"):
                cands.append(base + "y")
            if suf in ("ed", "ing", "er", "ers", "est") and len(base) >= 2 and base[-1] == base[-2] and base[-1] not in "aeiouy":
                cands.append(base[:-1])
            if any(_is_gold_word(c, lex) for c in cands):
                return True
    for pre in PREFIXES:
        min_rest = 4 if len(pre) <= 2 else 3
        if low.startswith(pre) and len(low) >= len(pre) + min_rest:
            rest = low[len(pre):]
            if pre == "re" and rest[0] in "aeiou":
                continue  # "reupload" -> eSpeak merges "reu" into "roo"
            if _is_known_base(rest, lex):
                return True
    for i in range(3, len(low) - 2):
        if _is_gold_word(low[:i], lex) and _is_known_base(low[i:], lex):
            return True
    return False


def known(word: str, lex) -> bool:
    words = lex.golds, lex.silvers
    low = word.lower()
    for c in (word, low, word.capitalize()):
        if any(c in d for d in words):
            return True
    for suf in SUFFIXES:
        if low.endswith(suf) and len(low) > len(suf) + 2:
            base = low[: -len(suf)]
            cands = [base, base + "e"]
            if suf in ("ies", "ied", "ier", "iest"):
                cands.append(base + "y")
            if any(cand in d for cand in cands for d in words):
                return True
    return False


def _overlaps(a: int, b: int, spans: list[tuple[int, int]]) -> bool:
    return any(a < y and x < b for x, y in spans)


def _token_rating(tk) -> Optional[int]:
    r = tk._.rating
    return r if r is not None else getattr(tk, "rating", None)


def _shouted_spans(text: str, lex) -> list[tuple[int, int]]:
    """Runs of 3+ consecutive ALL-CAPS English words ("DO NOT CROSS THE LINE"): headings/emphasis,
    not a string of acronyms."""
    tokens = list(TOKEN_RE.finditer(text))
    spans: list[tuple[int, int]] = []
    run: list[re.Match[str]] = []

    def flush() -> None:
        if len(run) >= 3:
            if lex is not None:
                spans.append((run[0].start(), run[-1].end()))
            else:
                # Without misaki's dictionary, treat a 3+ word ALL-CAPS run as shouted prose only
                # when at least half the words are common English words and the rest look like
                # ordinary words (4+ letters with a vowel), not short/vowelless acronyms (SAP, GDPR).
                words = [m.group(0) for m in run]
                common = sum(w in _COMMON_UPPER for w in words)
                if common * 2 >= len(words) and all(
                    w in _COMMON_UPPER or (len(w) >= 4 and any(c in "AEIOUY" for c in w))
                    for w in words
                ):
                    spans.append((run[0].start(), run[-1].end()))
        run.clear()

    for m in tokens:
        w = m.group(0)
        is_shout = (
            w.isalpha()
            and w.isupper()
            and (
                lex is None
                or w in _COMMON_UPPER
                or (w not in lex.golds and _in_english_dict(w.lower(), lex))
            )
        )
        if is_shout:
            if run and re.search(r"[.!?\n]", text[run[-1].end(): m.start()]):
                flush()
            run.append(m)
        else:
            flush()
    flush()
    return spans


def _roman_numeral(w: str, text: str, start: int) -> Optional[str]:
    if w in ROMAN_NUMERALS:
        return ROMAN_NUMERALS[w]
    if w == "IV" and ROMAN_CUE_RE.search(text[:start]):
        return "four"
    return None


def _term_key(w: str, kind: str) -> str:
    """Case-insensitive key for multi-char words/names (matches timeline.lexicon_pattern);
    case-sensitive for single letters (B vs b) and symbols."""
    return w if len(w) <= 1 or kind == "symbol" else w.lower()


def _dot_tech_suggestion(w: str) -> Optional[str]:
    if w.upper() == ".NET":
        return "dot net"
    if "." in w:
        head, tail = w.rsplit(".", 1)
        if tail.lower() == "js":
            return f"{head} J S"
    return None


def find_terms(lesson: Lesson, *, voice: Optional[str] = None, acronyms_only: bool = False) -> list[Term]:
    british = _is_british(voice or lesson.setting(None, "voice"))
    lex = dictionary(british=british)
    g = None if acronyms_only else g2p(british=british)
    if g is not None and lex is None:
        lex = g.lexicon
    slide_sig = tuple(
        (s.number, lesson.narration_raw(s), "," if lesson.setting(s, "decimal", ".") == "," else ".")
        for s in lesson.slides
    )
    cache_key = (id(lex), id(g), acronyms_only, slide_sig)
    with _lock:
        cached = _terms_cache.get(cache_key)
    if cached is not None:
        return [replace(t, slides=list(t.slides)) for t in cached]

    found: dict[str, Term] = {}
    ctx_phonemes: dict[str, str] = {}

    for slide in lesson.slides:
        try:
            narr = parse_narration(lesson.narration_raw(slide))
        except NarrationError:
            continue
        decimal = "," if lesson.setting(slide, "decimal", ".") == "," else "."
        for it in narr.items:
            if not isinstance(it, Text):
                continue
            text = PRONOUNCED_RE.sub(lambda m: " " * len(m.group(0)), it.text)

            def add(w: str, kind: str, pos: int, **extra) -> Term:
                key = _term_key(w, kind)
                t = found.get(key)
                if t is None:
                    t = found[key] = Term(w, kind, example=_sentence(text, pos), **extra)
                else:
                    # Prefer acronym > symbol > name > word if the same token appears in multiple forms,
                    # and prefer the capitalized form as display text ("Postgres" over "postgres").
                    if kind == "acronym" and t.kind != "acronym":
                        t.kind, t.text = kind, w
                    elif t.text.islower() and w[:1].isupper():
                        t.text = w
                    for k, v in extra.items():
                        if v is not None and getattr(t, k) is None:
                            setattr(t, k, v)
                t.count += 1
                if slide.number not in t.slides:
                    t.slides.append(slide.number)
                return t

            covered: list[tuple[int, int]] = []
            if not acronyms_only:
                # 1. Math & symbols first, so inner tokens ("P", "B" in "P(A|B)", "x" in "x²") aren't duplicated.
                for a, b, said, rule in normalize.explain(text, decimal=decimal):
                    if rule not in ("letter", "emphasis", "footnote"):
                        covered.append((a, b))
                        spoken = re.sub(r"\[([^\]]+)\]\(/[^)]*/\)", r"\1", said).strip()
                        t = add(text[a:b].strip(), "symbol", a, spoken=spoken)
                        if g is not None and t.phonemes is None:
                            t.phonemes = _phonemes(g, said.strip())
                for a, b, msg in normalize.find_issues(text, decimal=decimal):
                    covered.append((a, b))
                    raw_tok = text[a:b]
                    add(raw_tok, "symbol", a, issue=msg, suggested=normalize.fix_for(raw_tok))

            # 2. Protect dotted abbreviations (e.g., i.e., U.S., a.m., Ph.D.) from shattering into single letters.
            abbrev_spans = [m.span() for m in DOTTED_ABBREV_RE.finditer(text)]
            shout_spans = _shouted_spans(text, lex)

            # 3. Dot-joined tech names (.NET, Node.js, Next.js, Vue.js).
            if not acronyms_only:
                for m in DOT_TECH_RE.finditer(text):
                    if _overlaps(m.start(), m.end(), covered):
                        continue
                    w = m.group(0)
                    covered.append(m.span())
                    kind = "name" if w[:1].isupper() else "word"
                    add(w, kind, m.start(), suggested=_dot_tech_suggestion(w))

            # 4. Scan tokens for acronyms, Roman numerals, numeronyms, and standalone single-letter variables.
            handled_spans = list(covered)
            for m in TOKEN_RE.finditer(text):
                a, b = m.span()
                if _overlaps(a, b, covered) or _overlaps(a, b, abbrev_spans):
                    continue
                raw = m.group(0)
                if raw.isdigit() or ORDINAL_OR_DECADE_RE.match(raw):
                    continue
                w = POSSESSIVE_RE.sub("", raw)
                if not w or w.isdigit():
                    continue
                # Roman numerals (II, III, VI, ..., and IV after Phase/Level/Part/etc.).
                if not acronyms_only:
                    rom = _roman_numeral(w, text, a)
                    if rom is not None:
                        handled_spans.append((a, b))
                        add(
                            w, "symbol", a,
                            issue=f"'{w}' is read as letters instead of '{rom}'. Write '{rom}' or set it here.",
                            suggested=rom,
                        )
                        continue
                if not _overlaps(a, b, shout_spans) and is_acronym(w, lex):
                    handled_spans.append((a, b))
                    add(w, "acronym", a)
                elif not acronyms_only and NUMERONYM_RE.match(w) and not MEASUREMENT_RE.match(w):
                    handled_spans.append((a, b))
                    add(w, "name" if w[:1].isupper() else "word", a)
                elif not acronyms_only and len(w) == 1 and w not in "aAI":
                    # Only standalone single letters (variables like x, n, B, or Greek α, β, Δ, π):
                    # skip letters glued to hyphens (x-axis, e-mail), dots, slashes, &, +, or apostrophes.
                    before = text[a - 1] if a > 0 else " "
                    after = text[b] if b < len(text) else " "
                    if before not in "-.'’&+/" and after not in "-.'’&+/":
                        handled_spans.append((a, b))
                        add(w, "symbol", a, spoken=w)
                elif (
                    not acronyms_only
                    and g is None
                    and lex is not None
                    and len(w) >= 3
                    and w[:1].isupper()
                    and not known(w, lex)
                    and not looks_english(w)
                    and w.lower() not in _COMMON_GIVEN_NAMES
                ):
                    add(w, "name", a)

            # 5. G2P-powered OOV & silent-token detection in actual sentence context.
            if g is not None:
                _scan_g2p(g, lex, text, decimal, covered, abbrev_spans, handled_spans, add, ctx_phonemes)

    for key, t in found.items():
        if t.phonemes is None and key in ctx_phonemes:
            t.phonemes = ctx_phonemes[key]

    order = {"acronym": 0, "symbol": 1, "name": 2, "word": 3}
    result = sorted(found.values(), key=lambda t: (order.get(t.kind, 9), t.text.lower()))
    with _lock:
        if len(_terms_cache) >= 64:
            _terms_cache.pop(next(iter(_terms_cache)))
        _terms_cache[cache_key] = [replace(t, slides=list(t.slides)) for t in result]
    return result


def _scan_g2p(g, lex, text: str, decimal: str, covered: list[tuple[int, int]], abbrev_spans: list[tuple[int, int]],
              handled_spans: list[tuple[int, int]], add, ctx_phonemes: dict[str, str]) -> None:
    """Run misaki's real G2P over `text` (after normalize) to catch every out-of-vocabulary word
    (eSpeak fallback rating == 2), silent/dropped token, and record real in-context phonemes."""
    # Replace covered spans? Keep full normalized text so spaCy POS tags match actual TTS synthesis.
    flat = re.sub(r"[\s\xa0]+", " ", normalize.spoken(text, decimal=decimal)).strip()
    if not flat:
        return
    try:
        with G2P_LOCK:
            _, toks = g(flat)
    except Exception:  # noqa: BLE001
        return

    cursor = 0
    for tk in toks:
        raw_tok = tk.text.strip()
        if not raw_tok:
            continue
        pos = text.find(raw_tok, cursor)
        if pos >= 0:
            cursor = pos + len(raw_tok)
        clean = raw_tok.strip(".,;:!?\"'“”‘’()[]{}—–")
        if not clean:
            continue
        base = POSSESSIVE_RE.sub("", clean)
        ph = (tk.phonemes or "").strip()

        # Record real in-context phonemes for non-possessive tokens (MIT's has a trailing 'z'/'s' that
        # shouldn't overwrite MIT's base phonemes).
        if base and ph and clean == base:
            k = _term_key(base, "word")
            ctx_phonemes.setdefault(k, ph)

        # Skip spans already covered by normalize, abbreviations, acronyms, or single-letter symbols.
        if pos >= 0 and (_overlaps(pos, pos + len(raw_tok), handled_spans) or _overlaps(pos, pos + len(raw_tok), abbrev_spans)):
            continue
        if not any(c.isalnum() for c in base):
            continue
        if base.isdigit() or ORDINAL_OR_DECADE_RE.match(base) or len(base) < 2:
            continue

        rating = _token_rating(tk)
        if not ph:
            add(base, "symbol", max(pos, 0), issue=f"'{base}' is not spoken at all. Write it in words.")
            continue
        if rating != 2:
            continue

        # Rating == 2: misaki didn't know this token and fell back to eSpeak's spelling guess.
        if base.lower() in _COMMON_GIVEN_NAMES:
            continue
        # Filter regular English derivations & compounds unless it's a capitalized proper noun (NNP).
        is_proper = tk.tag in ("NNP", "NNPS") and base[:1].isupper()
        if not is_proper and lex is not None and is_english_derivation(base, lex):
            continue
        # Don't duplicate a token already registered as an acronym or symbol via another spelling.
        if _term_key(base, "word") in ctx_phonemes and pos < 0:
            continue
        kind = "name" if base[:1].isupper() else "word"
        t = add(base, kind, max(pos, 0))
        if t.phonemes is None:
            t.phonemes = ph


def _sentence(text: str, pos: int) -> str:
    for m in SENTENCE_RE.finditer(text):
        if m.start() <= pos < max(m.end(), m.start() + 1):
            return " ".join(m.group(0).split())[:240]
    return " ".join(text.split())[:240]


def lookup(term: str, lexicon: dict[str, str]) -> Optional[str]:
    low = term.lower()
    return next((v for k, v in lexicon.items() if k.lower() == low), None)


def _spelled(g, text: str) -> Optional[str]:
    """Phonemes when an acronym is spelled out letter by letter.
    Handles plural acronyms (KPIs -> K P I's) and alphanumeric acronyms (S4HANA, 2FA, B2B) without
    turning bare 'A' into the indefinite article 'uh'."""
    if PLURAL_ACRONYM_RE.match(text):
        base, _ = g.lexicon.get_NNP(text[:-1])
        return g.lexicon._s(base) if base else None
    if any(c.isdigit() for c in text):
        parts = []
        for chunk in re.findall(r"[A-Za-z]+|\d+", text):
            if chunk.isalpha():
                p, _ = g.lexicon.get_NNP(chunk)
            else:
                p = _phonemes(g, chunk)
            if not p:
                return None
            parts.append(p)
        return " ".join(parts) or None
    letters = "".join(c for c in text if c.isalpha())
    spelled, _ = g.lexicon.get_NNP(letters) if letters else (None, None)
    return spelled


def _context_phonemes(g, term_text: str, example: str) -> Optional[str]:
    """Phonemes of `term_text` inside its actual `example` sentence (spaCy POS tags depend on context,
    e.g. 'AWS' is 'ˌAdˌʌbᵊljuˈɛs' in a sentence but 'ˈɔz' in isolation)."""
    if example:
        flat = re.sub(r"[\s\xa0]+", " ", example).strip()
        try:
            with G2P_LOCK:
                _, toks = g(flat)
            low = term_text.lower()
            for tk in toks:
                raw = tk.text.strip(".,;:!?\"'“”‘’()[]{}—–")
                if raw == term_text or raw.lower() == low:
                    ph = (tk.phonemes or "").strip()
                    if ph:
                        return ph
        except Exception:  # noqa: BLE001
            pass
    return _phonemes(g, term_text)


def describe(
    terms: list[Term],
    lesson_lex: dict[str, str],
    global_lex: dict[str, str],
    *,
    voice: Optional[str] = None,
    decimal: str = ".",
) -> list[Term]:
    """Add how Kokoro says each term in context, the alternatives, and the current pronunciation entry."""
    g = g2p(british=_is_british(voice))
    lesson_low = {k.lower(): v for k, v in lesson_lex.items()}
    global_low = {k.lower(): v for k, v in global_lex.items()}
    gid = id(g) if g is not None else 0
    for t in terms:
        low = t.text.lower()
        v = lesson_low.get(low)
        if v is not None:
            t.entry = {"scope": "lesson", "value": v}
        else:
            v = global_low.get(low)
            if v is not None:
                t.entry = {"scope": "all", "value": v}
        if g is None:
            continue
        dkey = (gid, t.kind, t.text, t.example, t.spoken, t.issue, t.phonemes, decimal)
        with _lock:
            dc = _desc_cache.get(dkey)
        if dc is not None:
            t.phonemes, t.spelled, t.as_word, t.said = dc
            continue
        if t.kind == "symbol":  # how Kokoro says it now: after the math rules
            if t.phonemes is None:
                norm = normalize.spoken(t.text, decimal=decimal)
                spoken_text = norm if norm != t.text or t.issue else (t.spoken or norm)
                t.phonemes = _phonemes(g, spoken_text)
        else:
            if t.phonemes is None:
                t.phonemes = _context_phonemes(g, t.text, t.example)
            if t.kind == "acronym":
                t.spelled = _spelled(g, t.text)
                # Only offer "as a word" when reading it as a word actually sounds different from spelling it out.
                aw = _phonemes(g, low)
                if aw and t.spelled and _plain(aw) == _plain(t.spelled):
                    aw = None
                t.as_word = aw
                if t.spelled and _plain(t.phonemes) == _plain(t.spelled):
                    t.said = "spelled"
                else:
                    t.said = "word"
            else:
                t.said = "guess"
        with _lock:
            if len(_desc_cache) >= 1024:
                _desc_cache.pop(next(iter(_desc_cache)))
            _desc_cache[dkey] = (t.phonemes, t.spelled, t.as_word, t.said)
    return terms


def _phonemes(g, text: str) -> Optional[str]:
    key = (id(g), text)
    with G2P_LOCK:
        if key in _phoneme_cache:
            return _phoneme_cache[key]
        try:
            ps, _ = g(text)
            res = ps.strip() or None
        except Exception:  # noqa: BLE001
            res = None
        if len(_phoneme_cache) >= 4096:
            _phoneme_cache.pop(next(iter(_phoneme_cache)))
        _phoneme_cache[key] = res
        return res


def _plain(ps: Optional[str]) -> str:
    return re.sub(r"[ˈˌ\s]", "", ps or "")


def unreviewed(terms: list[Term], lexicon: dict[str, str]) -> list[Term]:
    """Acronyms without a pronunciation entry (the ones that most often go wrong)."""
    return [t for t in terms if t.kind == "acronym" and lookup(t.text, lexicon) is None]
