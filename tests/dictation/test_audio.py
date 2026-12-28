import numpy as np
import pytest

from src.dictation.audio import (
    RATE,
    Resampler,
    Segmenter,
    cut_point,
    has_speech,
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
    assert cut_point(done) == len(done)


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
