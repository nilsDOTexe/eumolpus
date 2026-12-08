"""Terms Kokoro may say wrong: acronyms, product and company names.

Kokoro reads text with misaki's English dictionary. For acronyms it has to choose between spelling
them out (KPI, GDPR) and saying them as a word (SQL as "sequel", SAP as "sap"), and every company
has its own habits. Names that aren't in the dictionary at all are guessed from their spelling.

`find_terms` lists those terms with where they occur; `describe` adds how Kokoro says each one now
and the phonemes for "spell it out" and "say it as a word", so Studio can offer one-click fixes that
go into the pronunciation list (lexicon) for this lesson or for all lessons.
"""

from __future__ import annotations

import re
import threading
from dataclasses import asdict, dataclass, field
from typing import Optional

from . import normalize
from .lesson import Lesson
from .narration import NarrationError, Text, parse_narration

WORD_RE = re.compile(r"[^\W\d_][^\W_]*(?:['’][^\W\d_]+)?")  # any script: Müller, Zoë
POSSESSIVE_RE = re.compile(r"['’]s$")
PRONOUNCED_RE = re.compile(r"\[[^\[\]]+\]\(/[^)]*/\)")  # [word](/phonemes/) is already decided
SENTENCE_RE = re.compile(r"[^.!?\n]*[.!?]?")
SUFFIXES = ("'s", "’s", "s", "es", "ed", "d", "ing", "er", "ers")


@dataclass
class Term:
    text: str
    kind: str  # acronym | name | symbol (math or a symbol: how it is said, or that it is not said)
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

    def to_json(self) -> dict:
        d = asdict(self)
        d["asWord"] = d.pop("as_word")
        return d


# Letter pairs that are rare in English words: a name with one of them is likely said wrong by
# Kokoro's spelling rules (Siobhan, Nguyen, Bjorn, Szabo). Plain-looking names (Monty) are left out.
_UNUSUAL = re.compile(r"^(?:ng|bj|tz|ts|ps|kn|pf|zs|sz|cz|dz|hr|vl|zh|kh)|bh|dh|kh|zh|jh|cz|sz|zs|ij|aa|ii|uu|yy|"
                      r"kk|ww|vv|jj|hh|q(?!u)|[^aeiouy]{4}|[iou]$")


def looks_english(word: str) -> bool:
    """Plain ASCII, one capital, nothing unusual: Kokoro's spelling rules usually get it right."""
    low = word.lower()
    return word.isascii() and word[1:] == low[1:] and len(word) <= 9 and not _UNUSUAL.search(low)


def is_acronym(w: str) -> bool:
    letters = [c for c in w if c.isalpha()]
    if len(letters) < 2:
        return False
    if all(c.isupper() for c in letters):
        return True
    return any(c.isdigit() for c in w) and sum(c.isupper() for c in letters) >= 1  # S3, S4HANA, B2B


_lexicon = None
_g2p = None
_lock = threading.Lock()


def dictionary():
    """misaki's American English dictionary (gold and silver words), or None without misaki."""
    global _lexicon
    with _lock:
        if _lexicon is None:
            try:
                from misaki import en

                _lexicon = en.Lexicon(british=False)
            except Exception:  # noqa: BLE001 - no misaki (tests, Copilot skill): no name detection
                _lexicon = False
        return _lexicon or None


def g2p():
    """misaki's G2P set up the way Kokoro's pipeline sets it up, or None."""
    global _g2p
    with _lock:
        if _g2p is None:
            try:
                import warnings

                warnings.filterwarnings("ignore", category=FutureWarning)
                from misaki import en, espeak

                try:
                    fallback = espeak.EspeakFallback(british=False)
                except Exception:  # noqa: BLE001
                    fallback = None
                _g2p = en.G2P(trf=False, british=False, fallback=fallback, unk="")
            except Exception:  # noqa: BLE001
                _g2p = False
        return _g2p or None


def known(word: str, lex) -> bool:
    words = lex.golds, lex.silvers
    low = word.lower()
    for c in (word, low, word.capitalize()):
        if any(c in d for d in words):
            return True
    for suf in SUFFIXES:
        if low.endswith(suf) and len(low) > len(suf) + 2:
            base = low[: -len(suf)]
            if any(base in d or base + "e" in d for d in words):
                return True
    return False


def find_terms(lesson: Lesson) -> list[Term]:
    lex = dictionary()
    found: dict[str, Term] = {}
    for slide in lesson.slides:
        try:
            narr = parse_narration(lesson.narration_raw(slide))
        except NarrationError:
            continue
        for it in narr.items:
            if not isinstance(it, Text):
                continue
            text = PRONOUNCED_RE.sub(lambda m: " " * len(m.group(0)), it.text)

            def add(w: str, kind: str, pos: int, **extra) -> None:
                t = found.get(w)
                if t is None:
                    t = found[w] = Term(w, kind, example=_sentence(text, pos), **extra)
                t.count += 1
                if slide.number not in t.slides:
                    t.slides.append(slide.number)

            for m in WORD_RE.finditer(text):
                w = POSSESSIVE_RE.sub("", m.group(0))  # MIT's: the acronym is MIT
                if is_acronym(w):
                    add(w, "acronym", m.start())
                elif len(w) == 1 and w not in "aAI":  # a variable (x, n, B): hear how the letter is said
                    add(w, "symbol", m.start(), spoken=w)
                elif lex is not None and len(w) >= 3 and w[:1].isupper() and not known(w, lex) \
                        and not looks_english(w):
                    add(w, "name", m.start())  # not in the dictionary: Kokoro guesses from the spelling
            # Math and symbols: what the rules say instead, and what is still not said.
            for a, b, said, rule in normalize.explain(text):
                if rule not in ("letter", "emphasis", "footnote"):
                    add(text[a:b].strip(), "symbol", a, spoken=re.sub(r"\[([^\]]+)\]\(/[^)]*/\)", r"\1", said).strip())
            for a, b, msg in normalize.find_issues(text):
                add(text[a:b], "symbol", a, issue=msg)
    order = {"acronym": 0, "symbol": 1, "name": 2}
    return sorted(found.values(), key=lambda t: (order[t.kind], t.text.lower()))


def _sentence(text: str, pos: int) -> str:
    for m in SENTENCE_RE.finditer(text):
        if m.start() <= pos < max(m.end(), m.start() + 1):
            return " ".join(m.group(0).split())[:240]
    return " ".join(text.split())[:240]


def lookup(term: str, lexicon: dict[str, str]) -> Optional[str]:
    low = term.lower()
    return next((v for k, v in lexicon.items() if k.lower() == low), None)


def describe(terms: list[Term], lesson_lex: dict[str, str], global_lex: dict[str, str]) -> list[Term]:
    """Add how Kokoro says each term, the alternatives, and the current pronunciation entry."""
    g = g2p()
    for t in terms:
        v = lookup(t.text, lesson_lex)
        if v is not None:
            t.entry = {"scope": "lesson", "value": v}
        else:
            v = lookup(t.text, global_lex)
            if v is not None:
                t.entry = {"scope": "all", "value": v}
        if g is None:
            continue
        if t.kind == "symbol":  # how Kokoro says it now: after the math rules
            t.phonemes = _phonemes(g, normalize.spoken(t.text))
            continue
        t.phonemes = _phonemes(g, t.text)
        letters = "".join(c for c in t.text if c.isalpha())
        spelled, _ = g.lexicon.get_NNP(letters) if letters else (None, None)
        if spelled and any(c.isdigit() for c in t.text):
            spelled = _phonemes(g, " ".join(t.text))  # S4HANA: "S 4 H A N A"
        t.spelled = spelled
        t.as_word = _phonemes(g, t.text.lower() if t.kind == "acronym" else t.text)
        plain = _plain(t.phonemes)
        if t.spelled and plain == _plain(t.spelled):
            t.said = "spelled"
        elif t.kind == "name":
            t.said = "guess"
        else:
            t.said = "word"
    return terms


def _phonemes(g, text: str) -> Optional[str]:
    try:
        ps, _ = g(text)
    except Exception:  # noqa: BLE001
        return None
    return ps.strip() or None


def _plain(ps: Optional[str]) -> str:
    return re.sub(r"[ˈˌ\s]", "", ps or "")


def unreviewed(terms: list[Term], lexicon: dict[str, str]) -> list[Term]:
    """Acronyms without a pronunciation entry (the ones that most often go wrong)."""
    return [t for t in terms if t.kind == "acronym" and lookup(t.text, lexicon) is None]
