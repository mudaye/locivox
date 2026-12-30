"""The experiments: pasting sooner, words while speaking, and models built for live speech."""

import sys
import time

import numpy as np
import pytest

from src.dictation import ahead, live_models
from src.dictation.audio import RATE
from src.dictation.caret import Watcher, sensible
from src.dictation.catalog import MODELS
from src.dictation.clips import Clip
from src.dictation.commands import may_become_one, switch_starts
from src.dictation.keyboard import Attention, Paster
from src.dictation.live_models import LIVE, Score, measure, verdict
from src.dictation.overlay import beside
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
            world.time += 0.05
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
    assert shown[1] == ("hello there", "")
    assert world.pasted == ["hello there"]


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
    """What is pasted while speaking, without the spaces between."""
    typed = []

    def paste(text, space):
        typed.append(text)
        return options.get("works", True)

    world.dictation.paste_phrase = paste
    return typed


def test_phrases_are_pasted_at_pauses(world):  # noqa: F811
    typed = phrases(world)
    slowly(world, noise(0.5), speech(3), noise(1), speech(3), noise(1), speech(2))
    assert " ".join(typed + world.pasted) == "hello there hello there hello there"
    assert len(typed) >= 4  # each phrase in two parts, before the keys are pressed again
    assert world.dictation.last.text == "hello there hello there hello there"


def test_nothing_is_pasted_twice_after_the_last_phrase(world):  # noqa: F811
    typed = phrases(world)
    slowly(world, speech(3), noise(1.5))
    assert typed == ["hello", "there"] and world.pasted == []
    assert world.states[-1] == "ready" and not world.messages[1:]


def test_a_phrase_that_could_not_be_pasted_comes_later(world):  # noqa: F811
    phrases(world, works=False)
    slowly(world, speech(3), noise(1), speech(3), noise(1))
    assert world.pasted == ["hello there hello there"]


def test_a_short_start_waits_for_more(world):  # noqa: F811
    typed = phrases(world)
    slowly(world, speech(1), noise(1), speech(3), noise(1))
    assert typed == ["hello", "there"]


def test_words_are_pasted_without_any_pause(world):  # noqa: F811
    world.cost["parakeet-small"] = 0.2
    world.says["parakeet-small"] = "one two three four five six seven eight."
    typed = phrases(world)
    slowly(world, speech(6))
    assert " ".join(typed) == "one two three four five six seven"
    assert world.pasted == ["eight."]


def test_words_that_changed_after_pasting_are_not_repeated():
    assert ahead.after(["the", "tail", "of"], "the tale of the house".split()) == ["the", "house"]
    assert ahead.after(["we", "can"], "we cannot go".split()) == ["go"]
    assert ahead.after([], ["go"]) == ["go"] and ahead.after(["go"], ["go."]) == []


def test_only_words_that_two_readings_agree_on_are_safe():
    assert ahead.safe("I am.".split(), "I am here.".split()) == ["I"]
    assert ahead.safe("I am here.".split(), "I am here now.".split()) == ["I", "am"]


@pytest.mark.parametrize(
    "words, wait",
    [
        ("switch to Marathi", True),
        ("which to Marathi", True),
        ("so I", True),  # too early to tell
        ("so I think we", False),
        ("aaj bahut kaam hai", False),
        ("switch to Marathi is what I said when", False),
    ],
)
def test_words_that_may_become_a_command_wait(words, wait):
    assert may_become_one(words) == wait


def test_a_command_in_the_middle_changes_the_language(world):  # noqa: F811
    typed = phrases(world)
    world.says["parakeet-small"] = "switch to Marathi"
    world.says["indic-mr"] = "ek don teen"

    def obey(heard):
        if heard != "switch to Marathi" or world.dictation._take.language == "marathi":
            return False
        world.dictation.prepare("marathi")
        return True

    world.dictation.on_command = obey
    world.dictation.prepare("english")
    world.dictation.wait()
    world.dictation.start("english")
    for part in (speech(3), noise(1)):
        for i in range(0, len(part), 800):
            world.microphone.say(part[i : i + 800])
            world.dictation.wait()
    assert typed == [] and world.states[-1] == "recording"
    world.says["parakeet-small"] = "egg done"  # what the English model makes of Marathi
    for part in (speech(3), noise(1)):
        for i in range(0, len(part), 800):
            world.microphone.say(part[i : i + 800])
            world.dictation.wait()
    world.dictation.stop()
    world.dictation.wait()
    assert " ".join(typed + world.pasted) == "ek don teen"
    assert world.dictation.last.language == "marathi" and world.states[-1] == "ready"


@pytest.mark.parametrize("quiet", [1, 3, 5, 6, 7, 7.7, 9, 14])
@pytest.mark.parametrize("live", [True, False])
def test_a_command_is_obeyed_after_any_silence(world, quiet, live):  # noqa: F811
    typed = phrases(world) if live else []
    obeyed = []
    world.says["indic-hi"] = world.says["parakeet-small"] = "switch to English"
    world.dictation.on_command = lambda text: obeyed.append(text) or True
    slowly(world, noise(quiet), speech(1.5), noise(1), language="hindi")
    assert typed + world.pasted == [] and len(obeyed) == 1


def test_words_that_are_a_command_are_never_typed(world):  # noqa: F811
    """However long the sound was: here a machine is running before it."""
    typed, heard = phrases(world), []
    world.says["parakeet-small"] = "switch to English"
    world.dictation.on_command = lambda text: heard.append(text) or text == "switch to English"
    slowly(world, speech(9), noise(1))
    assert typed + world.pasted == [] and heard


@pytest.mark.parametrize(
    "words, start",
    [
        ("Welcome meeting. Switch to Minglish.", 2),
        ("pathinaaru suvitcha to malaiyalam", 1),
        ("bhalobashi scchito tamil", 1),
        ("then switch", 1),
        ("switch off the light", None),
        ("at his commands. Which to Punjabi?", 3),
        ("which is it", None),
        ("we had to switch to the other train because of rain", None),
    ],
)
def test_a_switch_may_start_after_other_words(words, start):
    assert switch_starts(words.split()) == start


@pytest.mark.parametrize("release", [False, True])
@pytest.mark.parametrize("gap, obeyed", [(0.35, True), (0, False)])
def test_a_switch_right_after_other_words(world, gap, obeyed, release):  # noqa: F811
    """With a short pause before it, it is one. Without, it is part of the sentence."""
    typed, asked = phrases(world), []
    dictation = world.dictation

    class Model:
        def transcribe(self, audio, language, names=()):
            if len(audio) < 2 * RATE:
                return "Switch to Tamil."
            whole = len(audio) > 3.8 * RATE
            return "one two three" + (" switch to Tamil." if whole else "")

    dictation.create = lambda *a: Model()

    def obey(heard):
        if heard != "Switch to Tamil." or asked:
            return False
        asked.append(heard)
        return True

    dictation.on_command = obey
    dictation.prepare("english")
    dictation.wait()
    dictation.start("english")
    sound = [speech(3), noise(gap), speech(1.2), noise(0.1 if release else 1)]
    everything = np.concatenate(sound)
    for i in range(0, len(everything), 800):
        world.microphone.say(everything[i : i + 800])
        dictation.wait()
    dictation.stop()
    dictation.wait()
    text = " ".join(typed + world.pasted).replace(" . ", ".")
    assert text == "one two three" + ("" if obeyed else " switch to Tamil.")
    assert bool(asked) == obeyed


@pytest.mark.parametrize(
    "together, expected",
    [
        ("We went. There it was.", "We went. There it was."),
        ("We went there it was.", "We went there it was."),
        ("We went, there it was.", "We went, there it was."),
        ("Something else entirely here.", "We went. There it was."),
    ],
)
@pytest.mark.parametrize("release", [False, True])
def test_a_full_stop_waits_for_the_next_words(world, together, expected, release):  # noqa: F811
    pasted, heard = [], []
    dictation = world.dictation

    class Model:
        def transcribe(self, audio, language, names=()):
            heard.append(round(len(audio) / RATE, 1))
            parts = len(np.flatnonzero(np.diff(np.flatnonzero(np.abs(audio) > 0.05)) > RATE // 2))
            return together if parts else said[0]

    said = ["We went."]
    dictation.create = lambda *a: Model()
    dictation.paste_phrase = lambda text, space: pasted.append(text + " " * space) or True
    dictation.deliver = lambda text: pasted.append(text + " ") or True
    dictation.prepare("english")
    dictation.wait()
    dictation.start("english")

    def say(*sounds):
        everything = np.concatenate(sounds)
        for i in range(0, len(everything), 800):
            world.microphone.say(everything[i : i + 800])
            dictation.wait()

    say(speech(3), noise(1))
    assert "".join(pasted) == "We went"
    said[0] = "There it was."
    say(speech(2.3), noise(0.1 if release else 1))
    dictation.stop()
    dictation.wait()
    assert "".join(pasted) == expected + " " and dictation.last.text == expected


class Says:
    """An English model that hears a full stop wherever a phrase ends."""

    def __init__(self):
        self.text = ""

    def transcribe(self, audio, language, names=()):
        loud = np.flatnonzero(np.abs(audio) > 0.05)
        return "We went, there it was." if (np.diff(loud) > RATE // 2).any() else self.text


@pytest.mark.parametrize(
    "quiet, moved, expected",
    [
        (1, None, "We went, there it was"),
        (1, "", "We wentThere it was"),  # into two messages
        (1, " ", "We went There it was"),
        (2.5, None, "We went. There it was"),  # that was no pause to think
        (2.5, "", "We went. There it was"),  # sent with its full stop
    ],
)
def test_a_late_mark_never_starts_the_next_message(world, quiet, moved, expected):  # noqa: F811
    pasted, model, dictation = [], Says(), world.dictation
    dictation.create = lambda *a: model
    dictation.paste_phrase = lambda text, space: pasted.append(text + " " * space) or True
    dictation.prepare("english")
    dictation.wait()
    dictation.start("english")

    def say(sound):
        for i in range(0, len(sound), 800):
            world.microphone.say(sound[i : i + 800])
            dictation.wait()

    model.text = "We went."
    say(np.concatenate([speech(3), noise(quiet)]))
    assert "".join(pasted) == ("We went. " if quiet > 2 else "We went")
    dictation.moved_on = lambda: moved
    model.text = "There it was."
    say(np.concatenate([speech(2.3), noise(1)]))
    dictation.moved_on = lambda: None
    dictation.cancel()
    assert "".join(pasted) == expected


@pytest.mark.parametrize("scrap", [".", "?", "...", "Um. ."])
@pytest.mark.parametrize("quiet", [1, 2.5])
def test_a_scrap_of_sound_adds_no_second_mark(world, scrap, quiet):  # noqa: F811
    pasted, model, dictation = [], Says(), world.dictation
    dictation.create = lambda *a: model
    dictation.paste_phrase = lambda text, space: pasted.append(text + " " * space) or True
    dictation.deliver = lambda text: pasted.append(text) or True
    dictation.prepare("english")
    dictation.wait()
    dictation.start("english")
    for text, sound in (("Did it go?", speech(3)), (scrap, speech(0.6))):
        model.text = text
        both = np.concatenate([sound, noise(quiet)])
        for i in range(0, len(both), 800):
            world.microphone.say(both[i : i + 800])
            dictation.wait()
    dictation.stop()
    dictation.wait()
    assert "".join(pasted).strip() == "Did it go?" and dictation.last.text == "Did it go?"


class Counts:
    """Hears a word in each half second of `speech`, and nothing in other sounds."""

    def transcribe(self, audio, language, names=()):
        parts = audio[: len(audio) // 8000 * 8000].reshape(-1, 8000)
        spectrum = np.abs(np.fft.rfft(parts)) ** 2
        tone = spectrum[:, 100:121].sum(1) / (spectrum.sum(1) + 1e-9)  # 200 to 240 Hz
        words = [f"w{i}" for i in range(int((tone > 0.5).sum()))]
        return " ".join(words) + "." * bool(words)


@pytest.fixture
def sending(world):  # noqa: F811
    """What reaches the other program, with ⏎ for each Enter, while someone is speaking."""
    got, dictation = [], world.dictation
    dictation.create = lambda *a: Counts()
    dictation.paste_phrase = lambda text, space: got.append(text + " " * space) or True
    dictation.press_enter = lambda: got.append("⏎") or True
    dictation.send_after = 3.0
    dictation.prepare("english")
    dictation.wait()
    samples = [0]
    dictation.clock = lambda: samples[0] / RATE
    dictation.start("english")

    def say(*sounds):
        for sound in sounds:
            for i in range(0, len(sound), 800):
                world.microphone.say(sound[i : i + 800])
                samples[0] += 800
                dictation.wait()
        return "".join(got)

    yield say
    dictation.cancel()


def test_enter_comes_once_after_a_silence(sending):
    first = sending(speech(3), noise(2.6))
    assert first.startswith("w0 w1 w2 w3") and first.endswith(". ")
    assert sending(noise(0.8)) == first + "⏎"
    assert sending(noise(10)) == first + "⏎"
    second = sending(speech(1.6), noise(3.5))[len(first) + 1 :]
    assert second.startswith("w0 w1") and second.endswith(". ⏎") and second.count("⏎") == 1


def test_no_enter_without_new_words_or_after_the_persons_own(sending, world):  # noqa: F811
    assert sending(noise(6)) == ""
    sending(speech(3), noise(2))
    world.dictation.moved_on = lambda: ""
    assert "⏎" not in sending(noise(4))


def test_a_pause_shorter_than_that_does_not_send(sending):
    assert "⏎" not in sending(speech(3), noise(2.5), speech(3), noise(2.5))


def test_enter_comes_in_noise_too(sending):
    """A drill in the street: the sound goes on, but nothing new is said."""
    drill = noise(10, 0.08) * (np.arange(10 * RATE) % 6400 < 4000)
    text = sending(speech(3), drill)
    assert text.count("⏎") == 1 and text.endswith("⏎")


def test_enter_after_a_phrase_is_noticed():
    attention = Attention()
    attention.begin()
    assert not attention.moved()
    attention.entered = True
    assert attention.moved()
    attention.begin()
    assert not attention.moved()


def test_marks_are_found_by_the_words_before_them():
    assert ahead.mark_after("a b c d.".split(), "x b c d so it".split()) == ""
    assert ahead.mark_after("c d.".split(), "c d? So".split()) == "?"
    assert ahead.mark_after("c d.".split(), "e f g".split()) is None


def test_a_pause_within_a_sentence_leaves_no_capital(world):  # noqa: F811
    typed = phrases(world)
    said = world.says["parakeet-small"] = "There will be"
    slowly(world, speech(3), noise(1), speech(3), noise(1))
    assert " ".join(typed) == f"{said} there will be"


def test_only_words_still_to_come_are_shown(world):  # noqa: F811
    shown = []
    typed = phrases(world)
    world.says["parakeet-small"] = "one two three four."
    world.dictation.on_words = lambda settled, rest: shown.append((settled, rest))
    world.dictation.only_new_words = True
    slowly(world, speech(3), noise(1))
    assert shown[0] == ("", "one two three four.") and ("", "four.") in shown
    assert typed == ["one two three", "four", ". "] and shown[-1] == ("", "")


def test_the_first_words_come_before_a_second_has_passed(world):  # noqa: F811
    world.dictation.on_words = lambda settled, rest: None
    slowly(world, noise(0.5), speech(3))
    world.calls.clear()
    world.dictation.start("english")
    world.microphone.say(np.concatenate([noise(0.5), speech(0.7)]))
    world.dictation.wait()
    world.dictation.cancel()
    assert len(world.calls) == 1 and world.calls[0][2] < 1.4


def test_words_go_beside_the_cursor_or_below_it():
    assert beside(100, 50, 20, 200, 24, 1920, 3) == (103, 48)
    assert beside(1850, 50, 20, 200, 24, 1920, 3) == (1720, 73)
    assert beside(-500, 50, 20, 200, 24, 1920, 3) == (-497, 48)


def test_the_cursor_is_only_looked_for_while_wanted():
    looks = []

    def look():
        looks.append(1)
        if len(looks) == 2:
            raise OSError("the program closed")
        return (1, 2, 20)

    watcher = Watcher(look)
    time.sleep(0.15)
    assert not looks and watcher.place is None
    watcher.want(True)
    time.sleep(0.4)
    assert len(looks) > 2 and watcher.place == (1, 2, 20)
    watcher.want(False)
    time.sleep(0.15)
    assert watcher.place is None


def test_places_that_make_no_sense_are_ignored():
    assert sensible(0, 0, 20) is None and sensible(5, 5, 0) is None
    assert sensible(5, 5, 20) == (5, 5, 20)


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


class Clipboard:
    """Another program may read it long after it was told to paste."""

    PyperclipException = RuntimeError

    def __init__(self):
        self.text, self.others = "my password", []

    def copy(self, text):
        self.text = self.others.pop() if self.others else text

    def paste(self):
        return self.text


def test_a_slow_program_never_pastes_what_was_copied_before(monkeypatch):
    clipboard, read = Clipboard(), []
    monkeypatch.setitem(sys.modules, "pyperclip", clipboard)
    paster = Paster()
    monkeypatch.setattr(paster, "_press_keys", lambda: read.append(clipboard.text) or True)
    assert paster.paste("one ") and paster.paste("two ")
    time.sleep(1)
    assert read == ["one ", "two "] and clipboard.text == "two "


def test_nothing_is_pasted_while_something_else_is_on_the_clipboard(monkeypatch):
    clipboard, read = Clipboard(), []
    monkeypatch.setitem(sys.modules, "pyperclip", clipboard)
    paster = Paster()
    monkeypatch.setattr(paster, "_press_keys", lambda: read.append(clipboard.text) or True)
    clipboard.others = ["copied by another program"]
    assert paster.paste("one ") and read == ["one "]
    clipboard.others = ["copied by another program"] * 3
    assert not paster.paste("two ") and read == ["one "] and clipboard.text == "two "
