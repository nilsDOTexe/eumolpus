"""Tests for pronunciation detection (slidesync/terms.py), lexicon identity handling, and /api/terms."""

import pytest

from slidesync.lesson import parse_lesson
from slidesync.terms import describe, find_terms, g2p, is_acronym, unreviewed
from slidesync.timeline import apply_lexicon

from conftest import lesson_html

HAS_MISAKI = g2p() is not None


def _terms(narration: str, html_attrs: str = "", **kwargs):
    src = f'<!DOCTYPE html><html{html_attrs}><body><section data-slide><aside data-narration>{narration}</aside></section></body></html>'
    return {t.text: t for t in find_terms(parse_lesson(src), **kwargs)}


def test_all_caps_english_and_shouted_phrases_are_not_acronyms():
    ts = _terms(
        "NEVER skip this IMPORTANT step. ALWAYS check BEFORE starting. "
        "DO NOT CROSS THE LINE. Check SAP and GDPR."
    )
    assert set(t for t, v in ts.items() if v.kind == "acronym") == {"SAP", "GDPR"}
    for shout in ("NEVER", "IMPORTANT", "ALWAYS", "BEFORE", "DO", "NOT", "CROSS", "THE", "LINE"):
        assert shout not in ts


def test_plural_and_alphanumeric_acronyms_detected_cleanly():
    ts = _terms("Track APIs, KPIs, URLs, PDFs, SLAs, LLMs, 2FA, S3, S4HANA, B2B, and MP4.")
    for w in ("APIs", "KPIs", "URLs", "PDFs", "SLAs", "LLMs", "2FA", "S3", "S4HANA", "B2B", "MP4"):
        assert w in ts and ts[w].kind == "acronym", (w, ts.get(w))
    # 2FA must not be sliced into FA.
    assert "FA" not in ts


def test_no_bogus_single_letter_symbols_from_abbreviations_hyphens_numbers_or_math():
    ts = _terms(
        "Dr. Lee &amp; friends, e.g. a host, i.e. a guide, at 9 a.m. and 5 p.m. in the U.S. and U.K. "
        "with a Ph.D., 1st, 2nd, 3rd-year, 3D, 4K, 5G, 1080p, 720p, 30s, x-axis, e-mail, R&amp;D, C++, "
        "P(A|B), x², n!, and 5 m²."
    )
    bogus = {"e", "g", "i", "a", "m", "p", "U", "S", "K", "D", "s", "x", "P", "B", "n", "C", "R", "G"}
    assert bogus.isdisjoint(ts), f"unexpected single-letter symbols: {bogus & set(ts)}"
    # Normalized math expressions themselves remain listed as symbols.
    for expr in ("P(A|B)", "x²", "n!", "m²"):
        assert expr in ts and ts[expr].kind == "symbol"


def test_roman_numerals_flagged_with_spoken_suggestion():
    ts = _terms("Phase II and Part III lead to Level IV and Chapter VIII, while an IV drip is medical.")
    assert ts["II"].kind == "symbol" and ts["II"].suggested == "two" and ts["II"].issue
    assert ts["III"].kind == "symbol" and ts["III"].suggested == "three"
    assert ts["VIII"].kind == "symbol" and ts["VIII"].suggested == "eight"
    # "Level IV" appears before "an IV drip", so IV is flagged with suggestion "four".
    assert ts["IV"].kind == "symbol" and ts["IV"].suggested == "four"

    # Standalone medical IV without an ordinal cue stays an acronym.
    med = _terms("Start an IV drip right away.")
    assert med["IV"].kind == "acronym"


def test_dot_tech_names_and_numeronyms_detected_as_single_tokens():
    ts = _terms("Deploy Node.js, Next.js, and .NET on k8s with i18n support.")
    assert ts["Node.js"].kind == "name" and ts["Node.js"].suggested == "Node J S"
    assert ts["Next.js"].kind == "name" and ts["Next.js"].suggested == "Next J S"
    assert ts[".NET"].kind == "word" and ts[".NET"].suggested == "dot net"
    assert ts["k8s"].kind == "word"
    assert ts["i18n"].kind == "word"
    assert "js" not in ts and "Node" not in ts


def test_decimal_comma_lesson_does_not_flag_comma_decimals_in_words_tab():
    ts = _terms("The weight is 1,5 kg and costs 1.000 euros.", html_attrs=' data-decimal=","')
    assert ts["1,5"].kind == "symbol"
    assert ts["1,5"].issue is None
    assert ts["1,5"].spoken == "1 point 5"


def test_identity_lexicon_entry_does_not_break_math_normalization():
    # Clicking "sounds right" or previewing "as it is now" passes {"1/3": "1/3"}: normalize must still run.
    spoken, _ = apply_lexicon("The chance is 1/3 and x².", {"1/3": "1/3", "x²": "x²"})
    assert spoken == "The chance is one third and x squared."
    # A real override still wins over normalize.
    spoken2, _ = apply_lexicon("The chance is 1/3.", {"1/3": "one over three"})
    assert spoken2 == "The chance is one over three."


def test_acronyms_only_mode_matches_unreviewed():
    src = lesson_html("<aside data-narration>NEVER forget APIs, SAP, and Euler.</aside>")
    lesson = parse_lesson(src)
    open_terms = unreviewed(find_terms(lesson, acronyms_only=True), {})
    assert {t.text for t in open_terms} == {"APIs", "SAP"}


@pytest.mark.skipif(not HAS_MISAKI, reason="misaki not installed")
def test_g2p_catches_oov_names_and_lowercase_tech_without_known_compound_noise():
    ts = _terms(
        "Euler, Cauchy, Leibniz, Bezier, Vite, Vercel, PaaS, and kubectl with pytest and postgres. "
        "Meanwhile GitHub, SlideSync, MathML, FastAPI, Monty, diverter, keyframes, and unreviewed are fine."
    )
    for expected in ("Euler", "Cauchy", "Leibniz", "Bezier", "Vite", "Vercel", "PaaS", "kubectl", "pytest", "postgres"):
        assert expected in ts, f"missed OOV term {expected!r}"
    for quiet in ("GitHub", "SlideSync", "MathML", "FastAPI", "Monty", "diverter", "keyframes", "unreviewed"):
        assert quiet not in ts, f"false positive {quiet!r}: {ts[quiet]}"


@pytest.mark.skipif(not HAS_MISAKI, reason="misaki not installed")
def test_describe_uses_sentence_context_clean_spelled_and_omits_duplicate_as_word():
    src = lesson_html(
        "<aside data-narration>We configure AWS, PDF, SQL, MIT's lab, KPIs, 2FA, and S4HANA.</aside>"
    )
    lesson = parse_lesson(src)
    ts = {t.text: t for t in describe(find_terms(lesson), {}, {})}
    # AWS in sentence context is NNP (spelled out), not isolated "oz".
    assert ts["AWS"].said == "spelled"
    assert ts["MIT"].said == "spelled"
    # PDF has no distinct word pronunciation -> as_word must be None.
    assert ts["PDF"].said == "spelled" and ts["PDF"].as_word is None
    # SQL is pronounced as a word ("sequel") and has a distinct spelled form.
    assert ts["SQL"].said == "word" and ts["SQL"].as_word is not None and ts["SQL"].spelled is not None
    # Plural acronym KPIs spells as K-P-Is (ends with z, not letter S).
    assert ts["KPIs"].said == "spelled" and ts["KPIs"].spelled.endswith("z")
    # 2FA is misread as "two fah" (word) and its spelled form is "two F A".
    assert ts["2FA"].said == "word" and ts["2FA"].spelled is not None
    # S4HANA spelled form must not turn 'A' into the indefinite article 'ɐ'.
    assert "ɐ" not in (ts["S4HANA"].spelled or "")


@pytest.mark.skipif(not HAS_MISAKI, reason="misaki not installed")
def test_describe_respects_british_voice_dialect():
    src = '<!DOCTYPE html><html data-voice="bf_emma"><body><section data-slide><aside data-narration>Check JSON and SAP.</aside></section></body></html>'
    lesson = parse_lesson(src)
    ts_gb = {t.text: t for t in describe(find_terms(lesson, voice="bf_emma"), {}, {}, voice="bf_emma")}
    ts_us = {t.text: t for t in describe(find_terms(lesson, voice="af_heart"), {}, {}, voice="af_heart")}
    # British JSON uses 'Q' (diphthong) rather than American 'O'.
    assert "Q" in (ts_gb["JSON"].spelled or "")
    assert "O" in (ts_us["JSON"].spelled or "")


def test_is_acronym_standalone_compatibility():
    assert is_acronym("SAP") and is_acronym("KPIs") and is_acronym("S4HANA") and is_acronym("2FA")
    assert not is_acronym("ALWAYS") and not is_acronym("IMPORTANT") and not is_acronym("3D") and not is_acronym("1080p")
