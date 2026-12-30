import numpy as np
import pytest

from src.dictation.audio import RATE
from src.dictation.catalog import MODELS
from src.dictation.clips import ClipStore
from src.dictation.dictation import Dictation, already_speaking
from src.dictation.hardware import Hardware
from src.dictation.ladder import Ladder
from src.dictation.store import ModelUnavailable
from src.dictation.text import Vocabulary
from src.dictation.tuner import Tuner
from tests.dictation.test_audio import noise, speech


class FakeStore:
    def __init__(self):
        self.missing = set()
        self.requested = []

    def installed(self, spec):
        return spec.id in self.requested

    def install(self, spec, progress=None):
        if spec.id in self.missing:
            raise ModelUnavailable(spec.id)
        self.requested.append(spec.id)
        return spec.id


class FakeMicrophone:
    def __init__(self):
        self.error = None

    def start(self, on_audio):
        if self.error:
            raise self.error
        self.say = lambda audio: [
            on_audio(audio[i : i + 800]) for i in range(0, len(audio), 800)
        ]

    def stop(self):
        pass

    def finish(self, enough=None):
        pass

    prepare = stop


class World:
    """Everything around the dictation engine, faked."""

    def __init__(self, tmp_path):
        self.time = 0.0
        self.cost = {}  # model id -> seconds per call
        self.says = {}  # model id -> text
        self.broken = set()
        self.calls = []
        self.pasted, self.messages, self.states = [], [], []
        self.can_paste = True
        self.store = FakeStore()
        self.microphone = FakeMicrophone()
        self.ladder = Ladder(tmp_path / "l.json", Hardware(2, 32000, False))
        self.clips = ClipStore(tmp_path / "clips")
        self.vocabulary = Vocabulary(tmp_path / "v.txt")
        self.dictation = Dictation(
            self.ladder,
            self.store,
            self.vocabulary,
            self.microphone,
            self.deliver,
            self.messages.append,
            self.states.append,
            self.create,
            lambda: self.time,
        )
        self.tuner = Tuner(
            self.ladder, self.store, self.clips, create=self.create, clock=lambda: self.time
        )

    def deliver(self, text):
        self.pasted.append(text)
        return self.can_paste

    def create(self, spec, folder, hardware):
        if spec.id in self.broken:
            raise RuntimeError("bad model")
        world = self

        class Engine:
            def transcribe(self, audio, language, names=()):
                world.time += world.cost.get(spec.id, 0.1)
                world.calls.append((spec.id, language.id, len(audio) / RATE))
                return world.says.get(spec.id, "hello there")

        return Engine()

    def dictate(self, audio, language="english"):
        self.dictation.start(language)
        self.microphone.say(audio)
        self.dictation.stop()
        self.dictation.wait()


@pytest.fixture
def world(tmp_path):
    w = World(tmp_path)
    yield w
    w.dictation.close()


def test_speech_is_cleaned_corrected_and_pasted(world):
    world.vocabulary.add("samir", "Sameer")
    world.says["parakeet-small"] = "Um, ask samir."
    world.dictate(speech(3))
    assert world.pasted == ["Ask Sameer."]
    assert world.states[-1] == "ready"


def test_long_speech_is_transcribed_while_talking(world):
    world.dictate(np.concatenate([speech(9), noise(1), speech(9), noise(1), speech(2)]))
    lengths = [c[2] for c in world.calls[1:]]  # the first call is the warm-up
    assert len(lengths) == 3 and lengths[-1] < 4
    assert world.pasted == ["hello there hello there hello there"]


def test_silence_is_never_transcribed(world):
    world.dictate(noise(3))
    assert world.calls == [] and world.pasted == []
    assert "No speech" in world.messages[-1]


def test_tap_pastes_nothing_and_says_why(world):
    world.dictate(speech(0.2))
    assert world.pasted == [] and "too short" in world.messages[0]


def test_muted_microphone_is_explained(world):
    world.dictate(np.zeros(3 * RATE, np.float32))
    assert world.pasted == [] and "only silence" in world.messages[0]


def test_cancel_discards_everything(world):
    world.dictation.start("english")
    world.microphone.say(speech(3))
    world.dictation.cancel()
    world.dictation.wait()
    assert world.pasted == [] and not world.dictation.busy


def test_microphone_failure_is_reported_and_recoverable(world):
    world.microphone.error = OSError("in use")
    world.dictation.start("english")
    assert "in use" in world.messages[-1]
    world.microphone.error = None
    world.dictate(speech(2))
    assert world.pasted == ["hello there"]


def test_text_left_on_the_clipboard_is_announced(world):
    world.can_paste = False
    world.dictate(speech(2))
    assert "clipboard" in world.messages[-1]


def test_broken_model_falls_back(world):
    world.ladder.choose("english", "parakeet")
    world.broken.add("parakeet")
    world.dictate(speech(2))
    assert world.pasted == ["hello there"]
    assert world.ladder.current("english").id == "parakeet-small"


def test_no_working_model_is_reported(world):
    world.store.missing.add("parakeet-small")
    world.dictate(speech(2))
    assert world.pasted == [] and "could not be loaded" in world.messages[-1]
    assert world.states[-1] == "error"


def test_slow_model_steps_down_in_daily_use(world):
    world.ladder.choose("english", "parakeet")
    world.cost["parakeet"] = 3.0
    for _ in range(6):
        world.dictate(speech(4))
    assert world.ladder.current("english").id == "parakeet-small"
    assert world.calls[-1][0] == "parakeet-small"
    assert len(world.pasted) == 6


def test_switching_language_switches_model(world):
    world.dictate(speech(2), "english")
    world.dictate(speech(2), "marathi")
    assert [c[:2] for c in world.calls[1::2]] == [
        ("parakeet-small", "english"),
        ("indic-mr", "marathi"),
    ]


def test_marathi_is_written_in_latin_letters_or_devanagari(world):
    world.says["indic-mr"] = world.says["indic-mr-english"] = "उद्या मीटिंग आहे"
    world.dictate(speech(2), "minglish")
    world.dictate(speech(2), "marathi-latin")
    world.dictate(speech(2), "marathi")
    assert world.pasted == ["udya meeting ahe", "udya meeting ahe", "उद्या मीटिंग आहे"]


def record(world, count=4):
    for _ in range(count):
        world.clips.add("english", speech(4), "please call me now")


def test_upgrade_when_fast_and_more_accurate(world):
    record(world)
    world.says.update({"parakeet-small": "please fall me", "parakeet": "please call me now"})
    assert world.tuner.run_once("english").id == "parakeet"


def test_no_upgrade_when_less_accurate(world):
    record(world)
    world.says.update({"parakeet-small": "please call me now", "parakeet": "please fall"})
    assert world.tuner.run_once("english") is None
    assert world.ladder.next_candidate("english").id == "whisper-turbo"


def test_no_upgrade_when_slow_and_gives_up_early(world):
    record(world, 12)
    world.cost["parakeet"] = 20.0
    assert world.tuner.run_once("english") is None
    assert len(world.calls) == 3  # warm-up, then one sample tried twice


def test_recent_speech_is_enough_to_time_a_model(world):
    recent = [speech(4)] * 3
    assert world.tuner.run_once("english", recent).id == "parakeet"


def test_nothing_is_downloaded_without_speech_to_test(world):
    assert world.tuner.run_once("english", [speech(4)]) is None
    assert world.store.requested == []


def test_failed_download_is_not_held_against_the_model(world):
    record(world)
    world.store.missing.add("parakeet")
    assert world.tuner.run_once("english") is None
    assert world.ladder.next_candidate("english").id == "parakeet"


def test_dictating_interrupts_a_test(world):
    record(world)
    world.tuner.interrupted = lambda: True
    assert world.tuner.run_once("english") is None
    assert world.ladder.next_candidate("english").id == "parakeet"


def test_model_that_crashes_is_rejected(world):
    record(world)
    world.broken.add("parakeet")
    assert world.tuner.run_once("english") is None
    assert world.ladder.next_candidate("english") == MODELS["whisper-turbo"]


def test_recording_is_shown_only_once_sound_arrives(world):
    world.dictation.wait()
    world.states.clear()
    world.dictation.start("english")
    world.microphone.say(np.zeros(RATE, np.float32))  # a Bluetooth headset connecting
    assert world.states == ["opening"]
    world.microphone.say(speech(1))
    assert world.states == ["opening", "recording"]


def test_silent_microphone_is_still_shown_as_recording_in_the_end(world):
    world.dictation.start("english")
    world.time += 4
    world.microphone.say(np.zeros(RATE, np.float32))
    assert world.states[-1] == "recording"


def test_quiet_end_of_a_long_dictation_is_kept(world):
    world.dictate(np.concatenate([speech(9), noise(1), 0.03 * speech(1.5)]))
    assert len(world.calls[1:]) == 2


def test_silent_end_of_a_long_dictation_is_skipped(world):
    world.dictate(np.concatenate([speech(9), noise(3)]))
    assert len(world.calls[1:]) == 1


def test_listening_waits_until_the_microphone_can_hear(world):
    world.dictation.wait()
    world.states.clear()
    world.dictation.fade = 0.4
    world.dictation.start("english")
    world.microphone.say(speech(0.3))
    assert world.states == ["opening"]
    world.time += 0.5
    world.microphone.say(speech(0.3))
    assert world.states == ["opening", "recording"]


def test_speech_that_began_before_the_recording_is_noticed():
    assert already_speaking(speech(2))
    assert not already_speaking(np.concatenate([np.zeros(RATE // 2, np.float32), speech(2)]))


def test_command_is_obeyed_and_not_typed(world):
    heard = []
    world.dictation.on_command = lambda text: heard.append(text) or text == "switch to Tamil"
    world.says.update({"parakeet-small": "switch to Tamil", "indic-hi": "स्विच"})
    world.dictate(speech(2), "english")
    world.dictation.prepare("hindi")
    world.dictate(speech(2), "hindi")
    assert heard == ["switch to Tamil"] * 2 and world.pasted == []
    world.says["parakeet-small"] = "kal milte hain"
    world.dictate(speech(2), "hindi")
    assert world.pasted == ["स्विच"]


def test_command_that_only_the_indian_model_understands(world):
    world.dictation.on_command = lambda text: text == "switch to marathi"
    world.says.update({"parakeet-small": "Such a Mercedes", "indic-hi": "स्विच टू मराठी"})
    world.dictation.prepare("hindi")
    world.dictate(speech(2), "hindi")
    assert world.pasted == []


def test_nobody_waits_for_the_english_model_after_long_speech(world):
    heard = []
    world.dictation.on_command = lambda text: heard.append(text)
    world.dictation.prepare("hindi")
    world.dictate(speech(9), "hindi")
    assert world.pasted == ["hello there"] and heard == ["hello there"]
    assert ("parakeet-small", 9) not in [(name, round(long)) for name, _, long in world.calls]


def test_dictation_works_without_the_model_for_commands(world):
    world.store.missing.add("parakeet-small")
    world.dictation.on_command = lambda text: False
    world.dictation.prepare("hindi")
    world.dictate(speech(2), "hindi")
    assert world.pasted == ["hello there"] and "Voice commands" in " ".join(world.messages)


def test_checking_for_a_command_is_not_held_against_the_model(world):
    world.dictation.on_command = lambda text: False
    world.cost["parakeet-small"] = 9.0
    world.dictation.prepare("hindi")
    for _ in range(6):
        world.dictate(speech(4), "hindi")
    assert not any("too slow" in message for message in world.messages)
