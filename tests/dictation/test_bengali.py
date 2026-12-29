"""Bengali in Latin letters, and the practice window's judgement."""

import json

import numpy as np
import pytest

from src.dictation import practice
from src.dictation.catalog import LANGUAGES, SPEAKERS, resolve
from src.dictation.commands import understand
from src.dictation.latin import in_latin, mostly_english, spell, tidy
from src.dictation.practice import CLOSE, HEARD, MISSED, Coach, compare, phrases, verdict
from src.dictation.settings import Settings
from src.dictation.voice import adapt, describe


@pytest.mark.parametrize(
    "written, latin",
    [
        ("কাল মিটিং আছে প্লিজ টাইম এ চলে এসো", "kal meeting ache please time e chole eso"),
        ("আমি রিপোর্টটা ইমেল করে দিয়েছি", "ami reportta email kore diyechi"),
        ("আপনি কেমন আছেন আমি ভালো আছি", "apni kemon achen ami bhalo achi"),
        ("ভিডিও", "video"),  # not the letters V, D and O
        ("জিপিএস", "GPS"),
        ("এটিকে", "etike"),
    ],
)
def test_bengali_in_latin_letters(written, latin):
    assert in_latin(written, "bn") == latin


@pytest.mark.parametrize(
    "word, latin",
    [
        ("যদি", "jodi"),
        ("জন্য", "jonno"),
        ("শিক্ষিত", "shikkhito"),
        ("বিজ্ঞান", "biggan"),
        ("আপনার", "apnar"),
        ("শহরে", "shohore"),
        ("হাওয়া", "hawa"),
        ("ঘর", "ghor"),
        ("খুবই", "khubi"),
        ("বই", "boi"),
        ("পর্যন্ত", "porjonto"),
    ],
)
def test_spelling_of_bengali_words(word, latin):
    assert spell(word, "bn") == latin


def test_bengali_script_and_doubled_vowels():
    bengali = LANGUAGES[resolve("bengali", "devanagari")]
    assert tidy("এটা কিী বাঁাস", bengali) == "এটা কি বাঁস"
    assert LANGUAGES[resolve("bengali")].latin


def test_mostly_english():
    assert mostly_english("হ্যাভ ইউ সিন দ্য নিউ প্রোজেক্ট ফাইল", "bn")
    assert not mostly_english("আমার জুমের লিঙ্কটা কাজ করছে না", "bn")


@pytest.mark.parametrize("said", ["switch to Bengali", "Switch to Bangla."])
def test_bengali_by_voice(said):
    assert understand(said, Settings()).changes == {"language": "bengali"}


@pytest.mark.parametrize(
    "phrase, heard, expected",
    [
        ("আপনি কেমন আছেন?", "আপনি কেমন আছেন", [HEARD] * 3),
        ("আপনি কেমন আছেন?", "আপনিকেমন আছেন", [HEARD] * 3),  # joined
        ("আপনি কেমন আছেন?", "কেমন আছেন", [MISSED, HEARD, HEARD]),
        ("আমি ভালো আছি।", "আমি ভাল আছি", [HEARD] * 3),  # both spellings are right
        ("এটা কী?", "এটা কিী", [HEARD] * 2),
        ("আমি বুঝি।", "আমি একটা বুঝি", [HEARD] * 2),  # an extra word is no mistake in these
        ("এটা আমার ভাই।", "এটা আমার বাই", [HEARD, HEARD, CLOSE]),
        ("আমি বুঝি।", "", [MISSED] * 2),
    ],
)
def test_compare(phrase, heard, expected):
    assert compare(phrase, heard) == expected


def test_every_phrase_is_complete():
    known = set("aæbdefhijklmnoprstuɔɖɟɡɾʃʈŋʒʰːˈˌ., ?!\u0303")
    all_phrases = phrases()
    assert len({p.text for p in all_phrases}) == len(all_phrases) > 30
    for phrase in all_phrases:
        assert len(phrase.text.split()) == len(phrase.latin.split()) == len(phrase.sounds.split())
        assert phrase.english and phrase.topic
        assert set(phrase.sounds) <= known, phrase.text
        assert compare(phrase.text, phrase.text) == [HEARD] * len(phrase.text.split())


def test_verdict_doubts_the_model_after_a_few_tries():
    phrase = phrases()[0]
    results = [HEARD, MISSED, HEARD]
    assert "kemon" in verdict(phrase, results, [0, 1, 0])
    assert "may be Locivox's" in verdict(phrase, results, [0, 3, 0])
    assert "yourself" in verdict(phrase, [HEARD] * 3, [0, 3, 0])


class Fakes:
    """An engine, a voice and a microphone in one."""

    def __init__(self):
        self.text, self.audio, self.played = "", np.zeros(0, np.float32), []

    def transcribe(self, audio, language, names=()):
        return self.text

    def say(self, sounds, speaker, speed=1.0):
        assert speaker in SPEAKERS["bn"]
        return np.ones(2205, np.float32), 22050

    def start(self, on_audio):
        on_audio(self.audio)

    def finish(self):
        pass


def test_coach_listens_compares_and_plays_both():
    fakes = Fakes()
    coach = Coach(fakes, fakes, fakes, lambda audio, rate: fakes.played.append((len(audio), rate)))
    phrase = coach.phrases[0]
    coach.start()
    assert "Nothing was heard" in coach.finish(phrase).message
    assert not coach.recorded(phrase)

    seconds = np.arange(16000) / 16000
    fakes.audio = (0.2 * np.sin(1400 * seconds) * (seconds > 0.4)).astype(np.float32)
    fakes.text = "আপনি কেমন"
    coach.start()
    attempt = coach.finish(phrase)
    assert attempt.results == [HEARD, HEARD, MISSED]
    assert attempt.heard == "apni kemon"
    assert coach.recorded(phrase)
    coach.play_both(phrase)
    length, rate = fakes.played[-1]
    assert rate == 22050 and length == pytest.approx(2205 + 11025 + 22050, abs=5)


def test_a_piper_voice_is_adapted_once(tmp_path):
    settings = {
        "language": {"name_english": "Bengali"},
        "espeak": {"voice": "bn"},
        "num_speakers": 16,
        "audio": {"sample_rate": 22050},
        "phoneme_id_map": {"_": [0], "a": [14], "aɪ": [161]},
    }
    (tmp_path / "voice.json").write_text(json.dumps(settings), encoding="utf-8")
    (tmp_path / "model.onnx").write_bytes(b"model")
    adapt(tmp_path)
    assert (tmp_path / "sherpa.onnx").read_bytes() == b"model" + describe(settings)
    assert (tmp_path / "tokens.txt").read_text(encoding="utf-8") == "_ 0\na 14\n"
    assert not (tmp_path / "model.onnx").exists()
    adapt(tmp_path)  # does not need the download again


def test_practice_says_what_it_cannot_judge():
    from src.dictation.practice_window import CAUTION, SHOWN

    assert "can mishear" in CAUTION
    assert set(SHOWN) == {HEARD, CLOSE, MISSED}
    assert practice.PUZZLING >= 2
