import sys
import time
import types

import numpy as np
import pytest

from src.dictation import microphone_test
from src.dictation.audio import (
    FRAME,
    RATE,
    Microphone,
    Resampler,
    Segmenter,
    cut_point,
    has_speech,
    level_out,
    loudness,
    load_wav,
    save_wav,
)
from src.dictation.clips import ClipStore, realistic
from src.dictation.engines import encoder_window, is_looping


def noise(seconds, level=0.001):
    rng = np.random.default_rng(1)
    return (rng.standard_normal(int(seconds * RATE)) * level).astype(np.float32)


def speech(seconds):
    """Bursts of tone with the short gaps that real speech has."""
    t = np.arange(int(seconds * RATE)) / RATE
    return (0.1 * np.sin(2 * np.pi * 220 * t) * (t % 0.4 < 0.32)).astype(np.float32) + noise(
        seconds
    )


def test_silence_and_steady_noise_are_not_speech():
    assert not has_speech(np.zeros(RATE, np.float32))
    assert not has_speech(noise(3))
    assert not has_speech(noise(3, 0.05))
    assert not has_speech(np.zeros(0, np.float32))


def test_speech_is_speech():
    assert has_speech(np.concatenate([noise(0.5), speech(0.6)]))
    assert has_speech(speech(5))


def test_cuts_at_a_pause_only_after_enough_speech():
    assert cut_point(np.concatenate([speech(3), noise(1)])) is None
    assert cut_point(speech(12)) is None
    done = np.concatenate([speech(9), noise(1)])
    assert 9 * RATE < cut_point(done) < len(done)  # inside the pause


def test_speech_without_a_pause_is_cut_before_the_model_limit():
    t = np.arange(26 * RATE) / RATE
    cut = cut_point((0.1 * np.sin(2 * np.pi * 220 * t)).astype(np.float32))
    assert 20 * RATE <= cut <= 26 * RATE


def test_segmenter_loses_nothing():
    audio = np.concatenate([speech(10), noise(1), speech(30), noise(1), speech(3)])
    segmenter, out = Segmenter(), []
    for i in range(0, len(audio), 800):
        segment = segmenter.add(audio[i : i + 800])
        if segment is not None:
            out.append(segment)
    out.append(segmenter.finish())
    assert len(out) >= 3
    assert max(map(len, out)) <= 28 * RATE
    np.testing.assert_array_equal(np.concatenate(out), audio)


@pytest.mark.parametrize("rate", [44100, 48000, 8000])
def test_resampling(rate):
    t = np.arange(rate * 2) / rate
    tone = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    resample = Resampler(rate)
    out = np.concatenate([resample(tone[i : i + 1003]) for i in range(0, len(tone), 1003)])
    assert abs(len(out) - 2 * RATE) <= 2
    spectrum = np.abs(np.fft.rfft(out))
    assert abs(np.argmax(spectrum) * RATE / len(out) - 440) < 2
    assert np.abs(np.diff(out[200:])).max() < 0.2  # no clicks where blocks join


def test_resampling_removes_what_16khz_cannot_hold():
    t = np.arange(48000) / 48000
    out = Resampler(48000)(np.sin(2 * np.pi * 12000 * t).astype(np.float32))
    assert np.abs(out[200:]).max() < 0.05


def test_clips_round_trip(tmp_path):
    store = ClipStore(tmp_path)
    audio = speech(2)
    store.add("hindi", audio, "कल मीटिंग है")
    (clip,) = store.load("hindi")
    assert clip.text == "कल मीटिंग है"
    np.testing.assert_allclose(clip.audio, audio, atol=1e-3)
    assert store.count("english") == 0


def test_unreadable_clips_are_skipped(tmp_path):
    store = ClipStore(tmp_path)
    store.add("english", speech(1), "fine")
    (tmp_path / "english" / "1.wav").write_bytes(b"broken")
    assert [c.text for c in store.load("english")] == ["fine"]


def test_timing_uses_ten_second_pieces():
    joined = realistic([speech(3)] * 9)
    assert all(9 <= len(a) / RATE <= 25 for a in joined)
    assert len(realistic([speech(1)])) == 1


def test_wav_at_another_rate(tmp_path):
    save_wav(tmp_path / "a.wav", speech(1))
    assert len(load_wav(tmp_path / "a.wav")) == RATE


def test_encoder_window():
    assert encoder_window(1) == 384
    assert encoder_window(10) == 628
    assert encoder_window(30) == 1500


def test_looping():
    assert is_looping("thank you " * 5)
    assert is_looping("so " * 4)
    assert not is_looping("no no no that is fine")
    assert not is_looping("I went home and then I went out and then I slept")


def test_single_word_that_fills_the_recording_is_speech():
    word = speech(0.5) * np.linspace(0.45, 1, RATE // 2, dtype=np.float32)
    assert has_speech(word)


class FakeStream:
    latency = 0.0
    device = 0

    def __init__(self, sound_card, rate, callback):
        self.sound_card, self.callback = sound_card, callback
        self.rate = self.samplerate = rate

    def start(self):
        if self.sound_card.unplugged:
            self.sound_card.unplugged = False
            raise self.sound_card.PortAudioError
        self.sound_card.log.append("start")
        if self.sound_card.silent:
            self.sound_card.silent -= 1
            return
        for _ in range(8):
            self.callback(np.ones((self.rate // 20, 1), np.float32), 0, None, None)

    def stop(self):
        self.sound_card.log.append("stop")

    def close(self):
        self.sound_card.log.append("close")


class SoundCard:
    """Stands in for the sounddevice module."""

    PortAudioError = type("PortAudioError", (Exception,), {})

    def __init__(self):
        self.log, self.unplugged, self.rates = [], False, (16000, 48000)
        self.asked, self.no_wasapi = [], False
        self.silent = 0  # how many times it will start without sending anything

    def _terminate(self):
        pass

    _initialize = _terminate
    CallbackStop = type("CallbackStop", (Exception,), {})

    def query_devices(self, device, kind=None):
        return {"default_samplerate": 48000.0, "name": "Fake", "hostapi": 0}

    def query_hostapis(self, index=None):
        wasapi = {"name": "Windows WASAPI", "default_input_device": 7, "devices": [7]}
        return (wasapi,) if index is None else {"name": "Fake"}

    def WasapiSettings(self, auto_convert):
        settings = types.SimpleNamespace(_streaminfo=types.SimpleNamespace(streamOption=0))
        return settings

    def InputStream(self, samplerate, callback, device, extra_settings, **_):
        self.asked.append((device, extra_settings and extra_settings._streaminfo.streamOption))
        if extra_settings and self.no_wasapi:
            raise self.PortAudioError
        if samplerate not in self.rates:
            raise self.PortAudioError
        self.log.append("open")
        return FakeStream(self, samplerate, callback)


@pytest.fixture
def sound_card(monkeypatch):
    card = SoundCard()
    monkeypatch.setitem(sys.modules, "sounddevice", card)
    return card


def test_microphone_is_opened_ahead_and_reused(sound_card):
    microphone, heard = Microphone(), []
    microphone.prepare()
    assert sound_card.log == ["open"] and heard == []
    for _ in range(2):
        microphone.start(heard.append)
        microphone.finish()
        microphone.prepare()
    assert sound_card.log == ["open", "start", "stop", "start", "stop"]
    assert [len(h) for h in heard] == [800] * 16


@pytest.mark.parametrize("computer_on_for", [5, 100_000])
def test_microphone_works_without_preparing_and_after_being_unplugged(
    sound_card, monkeypatch, computer_on_for
):
    clock, now = time.monotonic, time.monotonic()
    monkeypatch.setattr("time.monotonic", lambda: clock() - now + computer_on_for)
    microphone, heard = Microphone(), []
    microphone.start(heard.append)
    microphone.stop()
    sound_card.unplugged = True
    microphone.start(heard.append)
    assert sound_card.log == ["open", "start", "stop", "close", "open", "start"]
    assert len(heard) == 16


def test_microphone_that_refuses_16_khz_is_resampled(sound_card):
    sound_card.rates = (48000,)
    microphone, heard = Microphone(), []
    microphone.start(heard.append)
    assert abs(len(heard[0]) - 800) <= 1


def test_quiet_speech_is_heard_and_raised():
    quiet = (0.03 * speech(3) + noise(3, 0.0001)).astype(np.float32)
    assert has_speech(quiet)
    assert 0.3 < np.abs(level_out(quiet)).max() <= 0.5
    assert np.array_equal(level_out(np.zeros(10)), np.zeros(10))


def test_microphone_that_stays_on_keeps_what_came_before_the_key(sound_card, monkeypatch):
    microphone, heard = Microphone(stay_on=True), []
    microphone.prepare()  # the fake sends 0.4 s as soon as it is started
    microphone.start(heard.append)
    assert len(heard[0]) == 8 * 800
    microphone.stop()
    assert sound_card.log == ["open", "start"]  # still on
    microphone._stream.callback(np.zeros((800, 1), np.float32), 0, None, None)
    assert len(heard) == 1  # and what comes after is not part of the dictation

    monkeypatch.setattr("src.dictation.audio.SWITCH_OFF_AFTER", -1.0)
    with pytest.raises(sound_card.CallbackStop):
        microphone._stream.callback(np.zeros((800, 1), np.float32), 0, None, None)
    monkeypatch.setattr("src.dictation.audio.SWITCH_OFF_AFTER", 300.0)
    microphone.start(heard.append)  # comes back on by itself
    assert sound_card.log == ["open", "start", "close", "open", "start"] and len(heard) == 2

    microphone.stop()
    microphone.set_stay_on(False)
    assert sound_card.log[-2:] == ["close", "open"]  # open, but not listening


def test_microphone_that_goes_silent_is_opened_again(sound_card, monkeypatch):
    monkeypatch.setattr("src.dictation.audio.CONNECTING", 0.05)
    microphone, heard = Microphone(), []
    microphone.prepare()
    sound_card.silent = 1
    microphone.start(heard.append)
    assert sound_card.log == ["open", "start", "close", "open", "start"] and heard
    microphone.stop()
    sound_card.silent = 2
    with pytest.raises(RuntimeError, match="not sending any sound"):
        microphone.start(heard.append)


def test_microphone_can_be_opened_another_way(sound_card):
    microphone = Microphone(way="raw")
    microphone.prepare()
    assert sound_card.asked == [(7, 1)] and microphone.opened_way == "raw"
    sound_card.no_wasapi = True
    microphone.set_way("wasapi")  # does not work here, so the usual way is used
    assert sound_card.asked[-1] == (None, None) and microphone.opened_way == ""


def test_real_sound_library_accepts_the_raw_option():
    settings = Microphone(way="raw")._wasapi(pytest.importorskip("sounddevice"))
    assert settings._streaminfo.streamOption == 1


def test_microphone_test_finds_a_fade():
    talk = speech(1.5)
    faded = talk * np.clip((np.arange(len(talk)) / RATE - 0.4) * 20, 0.001, 1)
    assert microphone_test.quiet_for(talk) < 0.1
    assert 0.3 < microphone_test.quiet_for(faded.astype(np.float32)) < 0.6
    assert microphone_test.quiet_for(noise(1.5, 0.0001)) is None


def test_microphone_test_changes_the_way_only_for_a_real_gain():
    choose = microphone_test.choose
    assert choose({"": [0.5, 0.6, 0.6], "wasapi": [0.5] * 3, "raw": [0.1, 0.1, 0.9]}) == ("raw", 0.1)
    assert choose({"": [0.25] * 3, "raw": [0.125] * 3}) == ("", 0.25)
    assert choose({"": [0.25, 0.25], "raw": []}) is None


def test_microphone_test_measures_each_try(sound_card, monkeypatch):
    monkeypatch.setattr(microphone_test, "REST", 0)
    monkeypatch.setattr(microphone_test, "RECORD", 0)
    lost = microphone_test.measure("", "raw")
    assert len(lost) == microphone_test.TRIES and max(lost) < 0.1
    sound_card.no_wasapi = True
    with pytest.raises(RuntimeError):
        microphone_test.measure("", "raw")


def test_soft_ending_is_raised_but_not_the_noise():
    talk, fade = speech(3), np.ones(3 * RATE, np.float32)
    fade[2 * RATE :] = 0.1
    audio = np.concatenate([(talk - noise(3)) * fade, np.zeros(RATE, np.float32)]) + noise(4)
    before, after = loudness(audio), loudness(level_out(audio))
    second = RATE // FRAME

    def gap(levels):
        return np.percentile(levels[second : 2 * second], 85) / np.percentile(
            levels[int(2.3 * second) : 3 * second], 85
        )

    assert gap(after) < 0.5 * gap(before)
    assert after[int(3.5 * second) :].max() < 0.1 * after.max()


def test_even_speech_is_left_as_it_is():
    talk = speech(3) * 5
    assert np.allclose(level_out(talk), talk, atol=0.03)
