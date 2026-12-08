"""Math and symbols in narration: what Kokoro is told to say (normalize.py), the checker's speech
warnings, the speaking rate in spoken words, and the Words tab's symbol terms."""

import pytest

from slidesync.check import check_source, speech_issues, timing_issues
from slidesync.lesson import parse_lesson
from slidesync.normalize import cardinal, find_issues, ordinal, spoken, spoken_words
from slidesync.terms import find_terms, looks_english

from conftest import lesson_html

A = "[A](/ˈA/)"


@pytest.mark.parametrize("written, said", [
    # fractions (V1)
    ("The chance is 1/3, or 33.3%.", "The chance is one third, or 33.3%."),
    ("so 2/3 of the time", "so 2 thirds of the time"),
    ("3/4 of them", "3 quarters of them"), ("1/2 cup", "one half cup"), ("1/3rd", "one third"),
    ("7/100", "7 hundredths"), ("5/16", "5 over 16"), ("n/2 and 1/x", "n over 2 and 1 over x"),
    # powers (V2)
    ("x² times", "x squared times"), ("n³", "n cubed"), ("x^2", "x squared"), ("10^6 doors", "10 to the sixth doors"),
    ("2^10", "2 to the tenth"), ("e^x", "e to the x"), ("2^{10}", "2 to the tenth"), ("10^-3", "10 to the minus three"),
    ("(a+b)²", f"({A}+b) squared"), ("3x² + 1", "3 x squared + 1"), ("a 5 m² room", "a 5 square meters room"),
    ("2e5", "2 times 10 to the fifth"),
    # functions, conditionals, letters (V3)
    ("P(A|B)", f"P of {A} given B"), ("P(A | B)", f"P of {A} given B"), ("P(win) = 1/3", "P of win equals one third"),
    ("f(x)", "f of x"), ("O(n)", "big O of n"), ("x < y > z", "x less than y greater than z"),
    ("a <= b", f"{A} less than or equal to b"), ("Plan A.", f"Plan {A}."), ("A, B and C", f"{A}, B and C"),
    ("n! ways", "n factorial ways"), ("5! ways", "5 factorial ways"),
    # symbols (V4)
    ("∑ of x", "sum of x"), ("√2", "square root of 2"), ("2×3", "2 times 3"), ("1.5×", "1.5 times"),
    ("π ≈ 3.14", "π approximately 3.14"), ("x ≤ 3", "x less than or equal to 3"), ("#1 rule", "number 1 rule"),
    ("C# and F#", "C sharp and F sharp"), ("~5 min", "about 5 min"), ("1989–2008", "1989 to 2008"),
    ("*bold* text", "bold text"), ("**very**", "very"), ("2 * 3", "2 times 3"), ("a fact[1].", "a fact."),
])
def test_math_is_said_the_way_a_teacher_reads_it(written, said):
    assert spoken(written) == said


@pytest.mark.parametrize("text", [
    "A cat and a dog.", "Is a dog an A grade?", "and/or w/o km/h", "24/7 support", "50/50", "3/2/2020", "Wow!",
    "5! Great", "N/A", "Dr. Lee & friends", "H₂O", "1,000,000", "1,5", "Monty Hall", "I like it.", "x->y",
    "a(n) apple", "#hashtag", "e.g. a host, i.e. a guide", "3rd-year students in 2024", "[A](/ˈA/) stays",
    "km² of land", "C++",
])
def test_ordinary_text_is_left_alone(text):
    assert spoken(text) == text


def test_number_words():
    assert [cardinal(n) for n in (0, 13, 21, 100, 999999)] == [
        "zero", "thirteen", "twenty-one", "one hundred", "nine hundred ninety-nine thousand nine hundred ninety-nine"]
    assert [ordinal(n) for n in (1, 2, 3, 5, 8, 9, 12, 20, 21, 100)] == [
        "first", "second", "third", "fifth", "eighth", "ninth", "twelfth", "twentieth", "twenty-first",
        "one hundredth"]


def test_issues_say_what_is_wrong_and_suggest_a_fix():
    msgs = [m for _a, _b, m in find_issues("It is 1,5 m on 3/2/2020, x | y, ✓ done 😀, 1-3 #tag.")]
    assert any("'1,5'" in m and "'1.5'" in m for m in msgs)
    assert any("'3/2/2020'" in m and "date in words" in m for m in msgs)
    assert any("'|'" in m for m in msgs) and any("'✓'" in m for m in msgs)
    assert any("grinning face" in m for m in msgs) and any("'1 to 3'" in m for m in msgs)
    assert any("'#'" in m for m in msgs)
    # What the rules handle, symbols misaki says well, and [word](/phonemes/) are no issue.
    assert find_issues("1/3, x², P(A|B), ∑, π ≈ 3.14, 5 € and 20 °C, 100%, [x|y](/ˈɛks/) → ok") == []


def test_checker_warns_about_unspeakable_narration():
    src = lesson_html("<aside data-narration>We meet at 1,5 km. [click] Then x | y happens ✓.</aside>"
                      '<p data-step="1">x</p>',
                      "<aside data-narration>The odds are 1/3 and x² and P(A|B).</aside>")
    lesson = parse_lesson(src)
    issues = speech_issues(lesson)
    assert [i.slide for i in issues] == [1, 1, 1]
    assert all(i.level == "warning" and i.line for i in issues)
    assert "'1.5'" in issues[0].message
    res = check_source(src)
    assert res.ok and sum("Narration:" in i.message for i in res.issues) == 3


def test_speaking_rate_counts_spoken_words():
    # C2: 12 tokens in 6 s, but "999,999" and "66.7%" are many spoken words: not "slow".
    words = [{"text": t, "start": i * 0.5, "end": i * 0.5 + 0.45, "p": False}
             for i, t in enumerate("Then he opens 999,999 doors and 66.7% of 1,000,000 stay the same".split())]
    tl = {"slides": [{"number": 1, "words": words, "pauses": [], "duration": 8.0}]}
    assert not any("Slow" in i.message for i in timing_issues(tl))
    assert spoken_words("999,999") == 9 and spoken_words("1/3") == 2 and spoken_words("hello") == 1


def test_words_tab_lists_symbols_possessive_acronyms_and_unusual_names():
    lesson = parse_lesson(lesson_html(
        "<aside data-narration>At MIT's lab, Monty and Siobhan say 1/3 and x² and 1,5 and Müller.</aside>"))
    terms = {t.text: t for t in find_terms(lesson)}
    assert terms["MIT"].kind == "acronym"
    assert terms["1/3"].kind == "symbol" and terms["1/3"].spoken == "one third"
    assert terms["x²"].spoken == "x squared"
    assert terms["1,5"].issue and "'1.5'" in terms["1,5"].issue
    assert "Monty" not in terms  # looks like an English name: Kokoro reads it right
    assert looks_english("Monty") and not looks_english("Siobhan") and not looks_english("Müller")
