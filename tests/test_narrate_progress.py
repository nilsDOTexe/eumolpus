import re

from slidesync.project import Project
from slidesync.tts import FakeEngine, SpeechRate


def _edit_first_word(p: Project) -> None:
    s = p.source()
    m = re.search(r"data-narration[^>]*>\s*(\w+)", s)
    p.save_source(s[:m.start(1)] + m.group(1) + "x" + s[m.end(1):])


def test_progress_counts_only_the_passages_that_changed(example, tmp_path):
    p = Project.for_file(example / "lesson.html", speech_rate=SpeechRate(tmp_path / "rate.json"))
    first = []
    p.narrate(FakeEngine(), lambda st: first.append((st.passages, st.total, st.message)))
    passages, total, msg = first[0]
    assert passages == total > 1 and msg.startswith("Speaking passage 1 of")

    _edit_first_word(p)
    seen = []
    tl = p.narrate(FakeEngine(), lambda st: seen.append((st.passages, st.slides, st.message, st.done, st.eta)))
    assert tl["synthesized"] == 1
    assert seen[0][:3] == (1, [1], "Speaking 1 changed passage")
    assert seen[1][2] == "Speaking 1 changed passage (slide 1)"
    assert seen[-1][2:4] == ("Narration updated", True)
    # the first run measured Kokoro's speed, so the estimate is there from the start
    assert seen[0][4] is not None and (tmp_path / "rate.json").is_file()


def test_nothing_to_speak_says_so(example, tmp_path):
    p = Project.for_file(example / "lesson.html", speech_rate=SpeechRate(tmp_path / "rate.json"))
    p.narrate(FakeEngine())
    (p.state / "timeline.json").unlink()  # timeline out of date, audio all cached
    seen = []
    p.narrate(FakeEngine(), lambda st: seen.append(st.message))
    assert seen[0] == "Nothing new to speak, updating the timeline"


def test_speech_rate_is_remembered(tmp_path):
    r = SpeechRate(tmp_path / "rate.json")
    assert r.seconds_per_char is None
    r.record(100, 5.0)
    assert SpeechRate(tmp_path / "rate.json").seconds_per_char == 0.05
