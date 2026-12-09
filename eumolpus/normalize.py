"""Say math and symbols the way a teacher reads them, before Kokoro sees the text.

Kokoro's G2P (misaki) reads "1/3" as "one three", "x²" as "x two", "P(A|B)" as "P, uh, B" and skips
"∑" or "÷" without a sound. `replacements(text)` finds such notation and returns what to say instead,
as `(start, end, spoken)` spans of the written text, so the timeline can keep showing the written
token ("1/3") as one word while the voice says "one third".

The rules are conservative: they only fire on notation that is never ordinary English (a digit
next to a slash, a superscript, a single letter followed by parentheses, ...). A word written as
`[word](/phonemes/)` and lexicon entries always win over these rules.

`find_issues(text)` lists what is still not spoken well after the rules (a decimal comma, a date
with slashes, a symbol without a name), with a suggested replacement: the checker (`check.py`),
the Copilot skill and the Words tab use it.

Standard library only: the same file runs in the Copilot skill's checker.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Callable, List, Optional, Tuple

Replacement = Tuple[int, int, str]  # start and end in the written text, what to say instead

PRONOUNCED_RE = re.compile(r"\[[^\[\]]+\]\(/[^)]*/\)")  # [word](/phonemes/): already decided
LETTER_A = "[A](/ˈA/)"  # the letter, not the article "uh"

ONES = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
        "seventeen eighteen nineteen").split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()
ORD = {"one": "first", "two": "second", "three": "third", "five": "fifth", "eight": "eighth", "nine": "ninth",
       "twelve": "twelfth"}
SCALES = ((10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand"))


def cardinal(n: int) -> str:
    """English words for a whole number: 21 -> "twenty-one"."""
    if n < 0:
        return "minus " + cardinal(-n)
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("-" + ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return ONES[n // 100] + " hundred" + (" " + cardinal(n % 100) if n % 100 else "")
    for size, name in SCALES:
        if n >= size:
            return cardinal(n // size) + " " + name + (" " + cardinal(n % size) if n % size else "")
    return str(n)


def ordinal(n: int) -> str:
    """6 -> "sixth", 21 -> "twenty-first", 100 -> "one hundredth"."""
    head, last = re.fullmatch(r"(.*?[ -]?)(\w+)", cardinal(n)).groups()
    if last in ORD:
        return head + ORD[last]
    return head + (last[:-1] + "ieth" if last.endswith("y") else last + "th")


# --- what each rule says ---------------------------------------------------------------------

SUPERSCRIPTS = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
                "⁻": "-", "ⁿ": "n", "ⁱ": "i"}
SUP = "".join(SUPERSCRIPTS)
UNITS = {"m": "meters", "cm": "centimeters", "mm": "millimeters", "km": "kilometers", "ft": "feet", "mi": "miles",
         "yd": "yards"}

# Symbols with a fixed spoken form. Some of them misaki already says (≈, ≠, ×, ...): naming them here
# keeps them real words in the timeline (cues anchor on them, the speaking rate counts them).
SYMBOLS = {
    "∑": "sum", "∏": "product", "∫": "integral", "∂": "partial", "∈": "in", "∉": "not in", "∀": "for all",
    "∃": "there exists", "∩": "intersect", "∪": "union", "⊂": "subset of", "⊆": "subset of", "∅": "empty set",
    "≡": "is equivalent to", "∝": "is proportional to", "÷": "divided by", "≈": "approximately",
    "≠": "not equal to", "≤": "less than or equal to", "≥": "greater than or equal to", "×": "times",
    "±": "plus or minus", "∓": "minus or plus", "∞": "infinity", "√": "square root of", "∛": "cube root of",
    "‰": "per mille", "=": "equals", "∠": "angle", "⊥": "perpendicular to", "∥": "parallel to",
}
# Symbols misaki says well on its own: no rule, no warning.
SPOKEN_SYMBOLS = set("%$€£¥°+=&→←↔§¶©®™−′″") | set(SYMBOLS)
DENOMINATORS = {2: ("half", "halves"), 4: ("quarter", "quarters")}


def _a(letter: str) -> str:
    """A single letter as a variable: "A" alone would be read as the article."""
    return LETTER_A if letter in ("A", "a") else letter


def _power(p: str) -> Optional[str]:
    """What follows a base: "2" -> "squared", "6" -> "to the sixth", "n" -> "to the n"."""
    p = p.strip("{}()")
    if p == "2":
        return "squared"
    if p == "3":
        return "cubed"
    if re.fullmatch(r"\d{1,4}", p):
        return "to the " + ordinal(int(p))
    if re.fullmatch(r"-\d{1,4}", p):
        return "to the minus " + cardinal(int(p[1:]))
    if re.fullmatch(r"-?[A-Za-z]", p):
        return "to the " + ("minus " if p[0] == "-" else "") + _a(p[-1])
    if re.fullmatch(r"[\w+\-*/ ]{1,12}", p):
        return "to the " + spoken(p, math=True)
    return None


def _fraction(m: "re.Match[str]") -> Optional[str]:
    a, b = int(m.group(1)), int(m.group(2))
    if b == 0 or a == b or (a, b) == (24, 7):  # 1/0, 50/50 and 24/7 read fine as they are
        return None
    num = "one" if a == 1 else m.group(1)
    if b in DENOMINATORS or 3 <= b <= 10 or b in (100, 1000):
        one, many = DENOMINATORS.get(b, (ordinal(b), ordinal(b) + "s"))
        if b in (100, 1000):
            one, many = one.replace("one ", ""), many.replace("one ", "")
        return f"{num} {one if a == 1 else many}"
    return f"{m.group(1)} over {m.group(2)}"


def _base(base: str, before: str) -> Tuple[str, bool]:
    """Spoken base of a power, and whether it is a unit after a number (5 m² -> 5 square meters)."""
    if base in UNITS and re.search(r"\d\s?$", before):
        return UNITS[base], True
    num, var = re.fullmatch(r"(\d*)(.*)", base).groups()
    if num and var:  # 3x² -> "3 x squared"
        return f"{num} {_a(var)}", False
    return _a(base), False


def _superscript(m: "re.Match[str]", text: str) -> Optional[str]:
    base, sup = m.group(1), "".join(SUPERSCRIPTS[c] for c in m.group(2))
    if base == "km":
        return None  # misaki says "square kilometers"
    if not base:  # (a+b)²: only the power is replaced
        return " " + _power(sup) if _power(sup) else None
    name, unit = _base(base, text[:m.start()])
    if unit and sup in ("2", "3"):
        return ("square " if sup == "2" else "cubic ") + name
    p = _power(sup)
    return f"{name} {p}" if p else None


def _caret(m: "re.Match[str]", text: str) -> Optional[str]:
    p = _power(m.group(2))
    if p is None:
        return None
    return f"{_base(m.group(1), text[:m.start()])[0]} {p}" if m.group(1) else " " + p


def _function(m: "re.Match[str]") -> Optional[str]:
    f, args = m.group(1), m.group(2).strip()
    if not args:
        return None
    if f == "a":
        return None  # "a(n)" is English
    name = "big O" if f == "O" else _a(f)
    return f"{name} of {spoken(args, math=True)}"


def _conditional(m: "re.Match[str]") -> str:
    return f"{_a(m.group(1))} of {spoken(m.group(2).strip(), math=True)} given {spoken(m.group(3).strip(), math=True)}"


def _scientific(m: "re.Match[str]") -> Optional[str]:
    p = _power(m.group(2).lstrip("+"))
    return f"{m.group(1)} times 10 {p}" if p else None


OPS = set("=+−*×÷<>≤≥≠≈|^²³∩∪±·∈")  # not "/": N/A


def _letter_a(m: "re.Match[str]", text: str) -> Optional[str]:
    """A lone "A"/"a" that is a variable or a letter (P(A), A = 1, plan A), not the article."""
    before, after = text[:m.start()].rstrip(), text[m.end():].lstrip()
    prev, nxt = before[-1:], after[:1]
    if text[m.start() - 1:m.start()] == "/":
        return None  # N/A
    if prev in OPS or nxt in OPS:
        return LETTER_A
    if m.group(0) == "A" and (not nxt or nxt in ".,;:!?)"):
        return LETTER_A  # the article is always followed by a word
    return None


Rule = Tuple[str, "re.Pattern[str]", Callable[..., Optional[str]]]

RULES: List[Rule] = [
    # P(A|B), P(A | B): "P of A given B"
    ("conditional", re.compile(r"(?<![\w])([A-Z])\(\s*([^()|]{1,20}?)\s*\|\s*([^()|]{1,20}?)\s*\)"),
     lambda m, t: _conditional(m)),
    # f(x), P(win), O(n): "f of x"
    ("function", re.compile(r"(?<![\w.'’-])([A-Za-z])\(([^()]{1,20})\)"), lambda m, t: _function(m)),
    # 2e5, 1.5E-3: "2 times 10 to the fifth"
    ("scientific", re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)[eE]([+-]?\d{1,3})(?![\w.])"), lambda m, t: _scientific(m)),
    # x², n³, 10⁶, m² after a number
    ("superscript", re.compile(r"(?<![\w.])(\d*[A-Za-z]{1,2}|\d+(?:\.\d+)?|(?<=\)))([" + SUP + r"]+)(?![\w" + SUP + r"])"),
     _superscript),
    # x^2, 10^6, e^x, 2^{10}, (a+b)^2
    ("caret", re.compile(r"(?<![\w.])(\d*[A-Za-z]{1,2}|\d+(?:\.\d+)?|(?<=\)))\^(\{[^{}]{1,12}\}|\(-?\w{1,4}\)|-?\d{1,4}"
                         r"|-?[A-Za-z])(?![\w^])"), _caret),
    # 1/3, 1 / 3, 2/3rd, 3/4: "one third", "two thirds"; not dates (3/2/2020), 24/7, 50/50, URLs
    ("fraction", re.compile(r"(?<![\w/.,:])(\d{1,6}) ?/ ?(\d{1,6})(?:st|nd|rd|th)?(?![\w/]|[.,]\d| ?/)"),
     lambda m, t: _fraction(m)),
    # n/2, 1/x: "n over 2" (two letters like and/or, w/o stay as they are)
    ("over", re.compile(r"(?<![\w/.:])([A-Za-z]/\d{1,6}|\d{1,6}/[A-Za-z])(?![\w/])"),
     lambda m, t: " over ".join(_a(x) for x in m.group(1).split("/"))),
    # n!, 5! ways: "n factorial" (a lowercase letter, or a number before math or "ways")
    ("factorial", re.compile(r"(?<![\w!])([b-hj-z]|\d{1,3})!(?![\w!])"),
     lambda m, t: f"{m.group(1)} factorial" if m.group(1).isalpha() or re.match(
         r"\s*(?:[=+×*/·<>≈]|(?:ways|permutations|is|equals)\b)", t[m.end():]) else None),
    # x < y, a >= b
    ("compare", re.compile(r"(?:(?<=\s)|(?<=[\w)]))([<>])(=?)(?=\s|[\w(]|[−-]\d)"),
     lambda m, t: ("less than" if m.group(1) == "<" else "greater than") + (" or equal to" if m.group(2) else "")),
    # C#, F#: "C sharp"
    ("sharp", re.compile(r"(?<![\w])([CF])#(?![\w#])"), lambda m, t: f"{m.group(1)} sharp"),
    # #1: "number 1"
    ("number", re.compile(r"(?<![\w&#])#(\d+)\b"), lambda m, t: "number " + m.group(1)),
    # ~5: "about 5"
    ("about", re.compile(r"(?<![\w~])~\s?(\d+(?:[.,]\d+)*)\b"), lambda m, t: "about " + m.group(1)),
    # 1989–2008, 3–5: "1989 to 2008"
    ("range", re.compile(r"(?<=\d)\s?–\s?(?=\d)"), lambda m, t: " to "),
    # 2 * 3: "2 times 3"
    ("times", re.compile(r"(?<=[\d)])\s?\*\s?(?=[\d(])"), lambda m, t: " times "),
    # *bold*, **bold**: the asterisks are not read
    ("emphasis", re.compile(r"(?<![\w*])\*{1,2}(?=[^\s*])|(?<=[^\s*])\*{1,2}(?![\w*])"),
     lambda m, t: ""),
    # [1] footnote marks
    ("footnote", re.compile(r"(?<=\S)\[\d{1,3}\]"), lambda m, t: ""),
    # 2·3, a·b
    ("dot", re.compile(r"(?<=[\w)])\s?·\s?(?=[\w(])"), lambda m, t: " times "),
    # ∑ ∫ ≈ ≤ ...
    ("symbol", re.compile("[" + "".join(SYMBOLS) + "]"), lambda m, t: SYMBOLS[m.group(0)]),
    # A as a variable or letter: P(A), A = 1, plan A.
    ("letter", re.compile(r"(?<![\w'’\-\[\]])[Aa](?![\w'’\-\[\]])"), _letter_a),
]
_ALWAYS_PAD = {"symbol", "compare", "dot", "times", "range"}


def _protected(text: str) -> List[Tuple[int, int]]:
    return [m.span() for m in PRONOUNCED_RE.finditer(text)]


def _overlaps(a: int, b: int, spans) -> bool:
    return any(a < y and x < b for x, y in spans)


# data-decimal=",": 1,5 is one point five and 1.000 is a thousand (German, French, ...).
DECIMAL_COMMA: List[Rule] = [
    ("decimal", re.compile(r"(?<![\w,.])(\d+),(\d+)(?![\d,]|\.\d)"), lambda m, t: f"{m.group(1)} point {m.group(2)}"),
    ("thousands", re.compile(r"(?<![\w,.])\d{1,3}(?:\.\d{3})+(?![\d.]|,\d)"), lambda m, t: m.group(0).replace(".", "")),
]


def replacements(text: str, skip: Optional[List[Tuple[int, int]]] = None, decimal: str = ".") -> List[Replacement]:
    """Spans of `text` to say differently, sorted, never overlapping each other or `skip`."""
    return [(a, b, new) for a, b, new, _rule in explain(text, skip, decimal)]


def explain(text: str, skip: Optional[List[Tuple[int, int]]] = None, decimal: str = ".") -> List[Tuple[int, int, str, str]]:
    """Like `replacements`, with the name of the rule that fired: (start, end, spoken, rule)."""
    taken = list(skip or []) + _protected(text)
    out: List[Tuple[int, int, str, str]] = []
    for name, rx, fn in (DECIMAL_COMMA if decimal == "," else []) + RULES:
        for m in rx.finditer(text):
            a, b = m.span()
            if _overlaps(a, b, taken):
                continue
            new = fn(m, text)
            if new is None:
                continue
            if new and name in _ALWAYS_PAD:  # keep the replacement a separate word: "2×3" -> "2 times 3"
                if a > 0 and not text[a - 1].isspace() and not new.startswith(" "):
                    new = " " + new
                if b < len(text) and not text[b].isspace() and text[b] not in ".,;:!?)]}\"'”’" \
                        and not new.endswith(" "):
                    new += " "
            out.append((a, b, new, name))
            taken.append((a, b))
    return sorted(out)


def apply(text: str, reps: List[Replacement]) -> str:
    out, pos = [], 0
    for a, b, new in reps:
        out.append(text[pos:a])
        out.append(new)
        pos = b
    out.append(text[pos:])
    return "".join(out)


def spoken(text: str, math: bool = False, decimal: str = ".") -> str:
    """The text with every rule applied. `math`: the text is a formula (inside P(...)), so a lone
    "A" is always a variable. `decimal=","`: the lesson writes 1,5 for one and a half."""
    if math and re.fullmatch(r"\s*[Aa]\s*", text):
        return LETTER_A
    return apply(text, replacements(text, decimal=decimal))


# --- what is still not spoken well ------------------------------------------------------------

ISSUES = [
    (re.compile(r"(?<![\d,.])\d{1,3},\d{1,2}(?![\d,])"),
     lambda t: f"'{t}' is read as the number '{t.replace(',', '')}'. Write '{t.replace(',', '.')}' (a decimal point)."),
    (re.compile(r"(?<![\w/])\d{1,4}/\d{1,2}/\d{1,4}(?![\w/])"),
     lambda t: f"'{t}' is read as separate numbers. Write the date in words, e.g. 'March 2, 2020'."),
    (re.compile(r"\|"), lambda t: "'|' is not spoken. Write 'given' (probability) or 'divides', or reword."),
    (re.compile(r"\S*\^\S*"), lambda t: f"'{t}': the power is not spoken. Write it out, e.g. 'x to the n'."),
    (re.compile(r"\*"), lambda t: "'*' is read as 'asterisk'. Write 'times' or remove it."),
    (re.compile(r"[{}\\]"), lambda t: f"'{t}' is not spoken well. Write the formula in words."),
    (re.compile(r"(?<!\w)~(?!\d)"), lambda t: "'~' is read as 'tilde'. Write 'about' or remove it."),
    (re.compile(r"#(?!\d)"), lambda t: "'#' is not spoken. Write 'number' or 'hash'."),
    (re.compile(r"(?<![\w-])\d+-\d+(?![\w-])"),
     lambda t: f"'{t}' is read as '{t.replace('-', ' ')}'. Write '{t.replace('-', ' to ')}' for a range."),
]


def _symbol_issue(ch: str) -> Optional[str]:
    if ch in SPOKEN_SYMBOLS or ch in SUP or not unicodedata.category(ch).startswith("S"):
        return None
    name = unicodedata.name(ch, "").lower()
    if unicodedata.category(ch) == "So" and ord(ch) >= 0x1F000:  # emoji: misaki reads the emoji's name
        return f"'{ch}' is read as its name ('{name}'). Remove it or write what you mean."
    return f"'{ch}' ({name or 'symbol'}) is not spoken at all. Write it in words."


# Issues with one obvious rewrite: Studio offers it as a "Fix" button.
FIXES = [
    (re.compile(r"^\d{1,3},\d{1,2}$"), lambda t: t.replace(",", ".")),  # 1,5 -> 1.5
    (re.compile(r"^\d+-\d+$"), lambda t: t.replace("-", " to ")),  # 3-5 -> 3 to 5
]


def fix_for(written: str) -> Optional[str]:
    """The rewrite of a flagged piece of narration (see find_issues), when there is exactly one."""
    return next((fix(written) for rx, fix in FIXES if rx.match(written)), None)


def find_issues(text: str, decimal: str = ".") -> List[Tuple[int, int, str]]:
    """Notation the rules can't make speakable: (start, end, message with a suggestion)."""
    done = replacements(text, decimal=decimal)
    taken = [(a, b) for a, b, _ in done] + _protected(text)
    out: List[Tuple[int, int, str]] = []
    for rx, msg in ISSUES:
        for m in rx.finditer(text):
            if not _overlaps(m.start(), m.end(), taken):
                out.append((m.start(), m.end(), msg(m.group(0))))
                taken.append(m.span())
    for i, ch in enumerate(text):
        if not _overlaps(i, i + 1, taken):
            msg = _symbol_issue(ch)
            if msg:
                out.append((i, i + 1, msg))
    return sorted(out)


# --- spoken length ------------------------------------------------------------------------------

NUMBER_RE = re.compile(r"\d+(?:,\d{3})*(?:\.\d+)?")


def spoken_words(text: str) -> int:
    """About how many words Kokoro says for `text` ("999,999" -> 9, "1/3" -> 2): for the speaking rate."""
    s = PRONOUNCED_RE.sub(" w ", spoken(text))
    n = 0

    def number(m: "re.Match[str]") -> str:
        nonlocal n
        whole, _, frac = m.group(0).replace(",", "").partition(".")
        n += len(cardinal(int(whole)).replace("-", " ").split()) + (1 + len(frac) if frac else 0)
        return " "

    s = NUMBER_RE.sub(number, s)
    return n + len(re.findall(r"[^\W\d_]+", s)) + sum(s.count(c) for c in "%$€£")
