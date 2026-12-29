"""The experiments: pasting sooner, words while speaking, and models built for live speech."""

import sys
import time
import types

import numpy as np
import pytest

from src.dictation import ahead, live_models
from src.dictation.audio import RATE
from src.dictation.catalog import MODELS
from src.dictation.clips import Clip
from src.dictation.keyboard import Paster
from src.dictation.live_models import LIVE, Score, measure, verdict
from src.dictation.settings import Settings
from tests.dictation.test_audio import noise, speech
from tests.dictation.test_dictation import world  # noqa: F401


def test_both_are_off_by_default():
    assert not Settings().paste_sooner and not Settings().live_words


def test_nothing_is_read_early_while_both_are_off(world):  # noqa: F811
    world.dictate(np.concatenate([speech(3), noise(1), speech(2), noise(1)]))
    assert len(world.calls) == 2  # the warm-up and the whole


def slowly(world, *parts, language="english"):  # noqa: F811
    """Speak in real order: the model gets to work whenever there is something to do."""
    world.dictation.prepare(language)
    world.dictation.wait()
    world.dictation.start(language)
    for part in parts:
        for i in range(0, len(part), 800):
            world.microphone.say(part[i : i + 800])
            world.dictation.wait()
    world.microphone.finish = lambda enough=None: None
    world.calls.clear()
    world.dictation.stop()
    world.dictation.wait()


def test_speech_read_in_a_pause_is_not_read_again(world):  # noqa: F811
    world.dictation.paste_sooner = True
    slowly(world, noise(0.5), speech(3), noise(0.5))
    assert world.calls == [] and world.pasted == ["hello there"]


def test_a_word_after_the_pause_is_never_left_out(world):  # noqa: F811
    world.dictation.paste_sooner = True
    slowly(world, noise(0.5), speech(3), noise(0.5), speech(0.3))
    assert len(world.calls) == 1 and world.calls[0][2] > 4
    assert world.pasted == ["hello there"]


def test_a_soft_word_after_the_pause_counts(world):  # noqa: F811
    world.dictation.paste_sooner = True
    slowly(world, noise(0.5), speech(3), noise(0.5), 0.03 * speech(0.3) + noise(0.3))
    assert len(world.calls) == 1


def test_long_speech_keeps_every_part(world):  # noqa: F811
    world.dictation.paste_sooner = True
    slowly(world, speech(9), noise(1), speech(9), noise(1), speech(2), noise(0.5))
    assert world.calls == []
    assert world.pasted == ["hello there hello there hello there"]


def test_words_are_shown_while_speaking(world):  # noqa: F811
    shown = []
    world.dictation.on_words = lambda settled, rest: shown.append((settled, rest))
    world.cost["parakeet-small"] = 0.5
    slowly(world, speech(4))
    assert shown[0] == ("", "hello there")
    # The clock only moves while the model works, so a second update needs more of it.
    world.time += 10
    slowly(world, speech(4))
    assert world.pasted == ["hello there"] * 2


def test_settled_words():
    assert ahead.agreed([], ["I", "am"]) == ("", "I am")
    assert ahead.agreed(["I", "am."], ["I", "am", "here"]) == ("I am", "here")
    assert ahead.agreed(["I", "can"], ["I", "am", "here"]) == ("I", "am here")


def test_quiet_is_measured_from_the_last_sound():
    audio = np.concatenate([speech(2), noise(0.5)])
    assert 0.4 < ahead.quiet_for(audio) < 0.7
    longer = ahead.with_more_quiet(audio[: -RATE // 4], ahead.end_of_sound(audio))
    assert ahead.quiet_for(longer) >= ahead.SETTLED - 0.05


def test_live_models_are_not_used_for_dictation():
    assert not {spec.id for spec in LIVE.values()} & set(MODELS)
    assert not {spec.engine for spec in LIVE.values()} & {spec.engine for spec in MODELS.values()}


def test_live_models_are_judged_on_speed_first():
    today = Score(0.10, 0.05, 0.5)
    assert "heavy" in verdict(Score(0.05, 0.6, 0.4), today, 560)
    assert "heavy" in verdict(Score(0.05, 0.4, 0.7), today, 560)
    assert "more mistakes" in verdict(Score(0.2, 0.3, 0.3), today, 560)
    assert "no more mistakes" in verdict(Score(0.1, 0.3, 0.3), today, 560)


def test_measuring():
    clips = [Clip(np.zeros(2 * RATE, np.float32), "one two three four")] * 2
    score = measure(lambda audio: ("one two three", [0.1, 0.3]), clips, "english")
    assert score.wrong == pytest.approx(0.25)
    assert score.work == pytest.approx(0.2) and score.slowest == 0.3
    assert live_models.MOST_WORK == 0.5


def test_commands_are_heard_in_a_pause_too(world):  # noqa: F811
    heard = []
    world.dictation.paste_sooner = True
    world.dictation.on_command = lambda text: heard.append(text) or True
    world.says["parakeet-small"] = "switch to Tamil"
    slowly(world, noise(0.5), speech(2), noise(0.5), language="hindi")
    assert heard == ["switch to Tamil"] and world.calls == [] and world.pasted == []


def phrases(world, **options):  # noqa: F811
    typed = []
    world.dictation.paste_phrase = lambda text: typed.append(text) or options.get("works", True)
    return typed


def test_phrases_are_pasted_at_pauses(world):  # noqa: F811
    typed = phrases(world)
    slowly(world, noise(0.5), speech(3), noise(1), speech(3), noise(1), speech(2))
    assert typed == ["hello there"] * 2
    assert world.pasted == ["hello there"]  # the last one, when the keys are pressed again
    assert world.dictation.last.text == "hello there hello there hello there"


def test_nothing_is_pasted_twice_after_the_last_phrase(world):  # noqa: F811
    typed = phrases(world)
    slowly(world, speech(3), noise(1.5))
    assert typed == ["hello there"] and world.pasted == []
    assert world.states[-1] == "ready" and not world.messages[1:]


def test_a_phrase_that_could_not_be_pasted_comes_later(world):  # noqa: F811
    phrases(world, works=False)
    slowly(world, speech(3), noise(1), speech(3), noise(1))
    assert world.pasted == ["hello there hello there"]


def test_a_short_start_waits_for_more(world):  # noqa: F811
    typed = phrases(world)
    slowly(world, speech(1), noise(1), speech(3), noise(1))
    assert typed == ["hello there"]


def test_a_possible_command_is_not_typed(world):  # noqa: F811
    typed = phrases(world)
    world.dictation.on_command = lambda text: True
    slowly(world, speech(3), noise(1))
    assert typed == [] and world.pasted == []


def test_cancelling_leaves_the_rest_out(world):  # noqa: F811
    typed = phrases(world)
    world.dictation.prepare("english")
    world.dictation.wait()
    world.dictation.start("english")
    world.microphone.say(speech(3))
    world.dictation.cancel()
    world.dictation.wait()
    assert typed == [] and world.pasted == []


def test_the_clipboard_survives_two_quick_pastes(monkeypatch):
    clipboard = ["mine"]
    fake = types.SimpleNamespace(
        copy=lambda text: clipboard.append(text),
        paste=lambda: clipboard[-1],
        PyperclipException=RuntimeError,
    )
    monkeypatch.setitem(sys.modules, "pyperclip", fake)
    paster = Paster()
    paster.RESTORE_AFTER = 0.2
    monkeypatch.setattr(paster, "_press_keys", lambda: True)
    assert paster.paste("one ") and paster.paste("two ")
    time.sleep(0.4)
    assert clipboard == ["mine", "one ", "two ", "mine"]
