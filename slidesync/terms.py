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

from .lesson import Lesson
from .narration import NarrationError, Text, parse_narration

WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:['’][A-Za-z]+)?")
PRONOUNCED_RE = re.compile(r"\[[^\[\]]+\]\(/[^)]*/\)")  # [word](/phonemes/) is already decided
SENTENCE_RE = re.compile(r"[^.!?\n]*[.!?]?")
SUFFIXES = ("'s", "’s", "s", "es", "ed", "d", "ing", "er", "ers")


@dataclass
class Term:
    text: str
    kind: str  # acronym | name
    count: int = 0
    slides: list = field(default_factory=list)  # slide numbers
    example: str = ""  # the first sentence it occurs in
    said: Optional[str] = None  # spelled | word | guess (filled by describe)
    phonemes: Optional[str] = None  # how Kokoro says it now, without a lexicon entry
    spelled: Optional[str] = None  # phonemes when spelled out letter by letter
    as_word: Optional[str] = None  # phonemes when read as a word
    entry: Optional[dict] = None  # {"scope": "lesson" | "all", "value": ...} if it is in a pronunciation list

    def to_json(self) -> dict:
        d = asdict(self)
        d["asWord"] = d.pop("as_word")
        return d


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
            text = PRONOUNCED_RE.sub(" ", it.text)
            for m in WORD_RE.finditer(text):
                w = m.group(0)
                if is_acronym(w):
                    kind = "acronym"
                elif lex is not None and len(w) >= 3 and w[:1].isupper() and not known(w, lex):
                    kind = "name"  # not in the dictionary: Kokoro guesses from the spelling
                else:
                    continue
                t = found.get(w)
                if t is None:
                    t = found[w] = Term(w, kind, example=_sentence(text, m.start()))
                t.count += 1
                if slide.number not in t.slides:
                    t.slides.append(slide.number)
    return sorted(found.values(), key=lambda t: (t.kind != "acronym", t.text.lower()))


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
