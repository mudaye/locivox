"""Recording from the microphone, and cutting long speech at natural pauses."""

from __future__ import annotations

import logging
import math
import threading
import time
import wave
from collections import deque
from pathlib import Path
from typing import Callable, Deque, List, Optional, Tuple

import numpy as np

logger = logging.getLogger("locivox.dictation.audio")

RATE = 16000
FRAME = RATE * 30 // 1000  # 30 ms

MIN_SEGMENT = 8.0  # do not cut shorter than this: short pieces cost more overall
MAX_SEGMENT = 25.0  # models take at most 30 seconds
PAUSE = 0.5
QUEUE = 0.5  # seconds of sound the system holds for us while the processor is busy
BEFORE_BLOCKS = 10  # of 50 ms each
CONNECTING = 3.0  # seconds a microphone may take before its first sound
SWITCH_OFF_AFTER = 300.0  # seconds without dictation before a microphone kept on goes off
CATCH_UP = 1.0  # most to wait for sound still in the queue
TAIL = 0.25  # people let go of the key while finishing their last word
REOPEN_AFTER = 60.0  # look for a newly connected microphone this often, between dictations
WAYS = ("", "wasapi", "raw")  # of opening a microphone; see `microphone_test`
LONG_AGO = -math.inf  # not 0: the clock starts there when the computer does


def loudness(audio: np.ndarray) -> np.ndarray:
    """RMS of each 30 ms frame."""
    whole = len(audio) // FRAME * FRAME
    frames = audio[:whole].reshape(-1, FRAME)
    return np.sqrt(np.mean(frames * frames, axis=1)) if len(frames) else np.zeros(0)


def _quiet_level(levels: np.ndarray, ratio: float = 2.5, least: float = 0.0015) -> float:
    return max(least, ratio * float(np.percentile(levels, 10)))


def soft_level(levels: np.ndarray) -> float:
    """Anything louder than this may be speech, however soft."""
    return _quiet_level(levels, 1.6, 0.001)


def has_speech(audio: np.ndarray, soft: bool = False) -> bool:
    """
    False for silence and steady background noise. Models invent words for those,
    so they must never reach one. `soft` also accepts speech close to the noise.
    """
    levels = loudness(audio)
    if not len(levels):
        return False
    # A single word can fill the whole recording, with hardly any quiet to compare it to.
    ratio = 1.6 if soft or len(audio) < 2 * RATE else 2.5
    level = _quiet_level(levels, ratio, 0.001 if soft else 0.0015)
    return int(np.sum(levels > level)) >= 4


def level_out(audio: np.ndarray) -> np.ndarray:
    """
    Raise quiet speech to a normal volume, because models mishear it more otherwise.
    Words that are softer than the rest, as at the end of a sentence, are raised half
    of the way. In testing that won back 7 of 13 last words lost to a soft ending,
    and raising them all the way was no better.
    """
    levels = loudness(audio)
    reach = RATE // 4 // FRAME  # frames on each side, so that whole words move together
    if len(levels) > 2 * reach:
        around = np.lib.stride_tricks.sliding_window_view(
            np.pad(levels, reach, mode="edge"), 2 * reach + 1
        ).max(axis=1)
        speech = np.flatnonzero(around > 3 * np.percentile(levels, 10))  # not the noise between
        if len(speech):
            wanted = np.sqrt(np.percentile(levels, 85) / np.maximum(around[speech], 1e-6))
            gain = np.interp(np.arange(len(levels)), speech, np.clip(wanted, 1, 20))
            gain = np.pad(gain, reach, mode="edge")
            gain = np.convolve(gain, np.ones(2 * reach + 1) / (2 * reach + 1), mode="valid")
            middles = (np.arange(len(levels)) + 0.5) * FRAME
            audio = (audio * np.interp(np.arange(len(audio)), middles, gain)).astype(np.float32)
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    if peak > 0.9:
        return audio * (0.9 / peak)
    return audio * min(100.0, 0.5 / peak) if 0 < peak < 0.5 else audio


def cut_point(audio: np.ndarray) -> Optional[int]:
    """Where to end a segment, in samples, or None to keep listening."""
    seconds = len(audio) / RATE
    if seconds < MIN_SEGMENT:
        return None
    levels = loudness(audio)
    tail = int(PAUSE * RATE / FRAME)
    if np.all(levels[-tail:] < _quiet_level(levels)):
        # Cut in the middle of the pause. At its end, a soft first sound of the next
        # word would be split off, and models then tend to leave the word out.
        return len(audio) - tail // 2 * FRAME
    if seconds < MAX_SEGMENT:
        return None
    # No pause at all: cut at the quietest moment of the last five seconds.
    recent = levels[-int(5 * RATE / FRAME) :]
    smooth = np.convolve(recent, np.ones(5) / 5, mode="same")[2:-2]
    return (len(levels) - len(recent) + 2 + int(np.argmin(smooth))) * FRAME


class Segmenter:
    """Collects audio and hands back finished segments."""

    def __init__(self) -> None:
        self._parts: List[np.ndarray] = []
        self._length = 0
        self._checked = 0
        self._cuts = 0
        self._lock = threading.Lock()

    def so_far(self) -> Tuple[int, np.ndarray]:
        """The number of the segment being collected, and its sound up to now."""
        with self._lock:
            audio = np.concatenate(self._parts) if self._parts else np.zeros(0, np.float32)
            return self._cuts, audio

    def add(self, audio: np.ndarray) -> Optional[np.ndarray]:
        with self._lock:
            self._parts.append(audio)
            self._length += len(audio)
            # Look for a pause four times a second, not on every tiny block.
            if self._length < MIN_SEGMENT * RATE or self._length - self._checked < RATE // 4:
                return None
            self._checked = self._length
            pending = np.concatenate(self._parts)
            cut = cut_point(pending)
            if cut is None:
                self._parts = [pending]
                return None
            self._parts, self._length, self._checked = [pending[cut:]], len(pending) - cut, 0
            self._cuts += 1
            return pending[:cut]

    def cut(self, number: int, at: int) -> Optional[np.ndarray]:
        """End segment `number` here, unless that has already happened."""
        with self._lock:
            if number != self._cuts:
                return None
            pending = np.concatenate(self._parts)
            self._parts, self._length, self._checked = [pending[at:]], len(pending) - at, 0
            self._cuts += 1
            return pending[:at]

    def finish(self) -> np.ndarray:
        with self._lock:
            rest = np.concatenate(self._parts) if self._parts else np.zeros(0, np.float32)
            self._parts, self._length, self._checked = [], 0, 0
            return rest


def find_microphone(name: str, way: str = "") -> Optional[int]:
    if not name and not way:
        return None
    import sounddevice as sd

    system = next((s for s in sd.query_hostapis() if "WASAPI" in s["name"]), None) if way else None
    if way and system is None:
        raise ValueError("WASAPI is only available on Windows")
    if not name:
        return system["default_input_device"]
    for index, device in enumerate(sd.query_devices()):
        if system is not None and index not in system["devices"]:
            continue
        if device["max_input_channels"] > 0 and name.lower() in device["name"].lower():
            return index
    raise ValueError(f"No microphone matches '{name}'. See: locivox-dictate microphones")


class Microphone:
    """
    Records only between `start` and `stop`, so the system's microphone light
    stays truthful. Opening a microphone can take half a second, during which
    words are lost, so that part is done ahead of time. An opened microphone
    that has not been started captures nothing.

    With `stay_on`, which the person has to choose, it keeps listening between
    dictations and holds the last half second in memory, so that a word spoken
    together with the key press is complete. Some laptop microphones also fade
    in, which this hides. After five unused minutes it switches off.

    `way` is one of `WAYS`. Windows offers an older route, which is the default,
    and a newer one, "wasapi". With "raw" that also skips the sound processing
    that the laptop maker added, such as noise removal.
    """

    def __init__(self, name: str = "", stay_on: bool = False, way: str = ""):
        self.name = name
        self.stay_on = stay_on
        self.way = way
        self.opened_way = ""  # differs from `way` if that did not work
        self._before: Deque[np.ndarray] = deque(maxlen=BEFORE_BLOCKS)
        self._lock = threading.Lock()
        self._last_block_at = LONG_AGO
        self._used_at = 0.0
        self._stream = None
        self._opened_at = LONG_AGO
        self._started_at = 0.0
        self._first_at = 0.0  # when the first block of this recording arrived
        self._seconds = 0.0  # received since then
        self._on_audio = None
        self._resampler: Optional[Resampler] = None

    def prepare(self) -> None:
        """Open the microphone without recording. Slow, so call it between dictations."""
        if self._stream is not None and time.monotonic() - self._opened_at < REOPEN_AFTER:
            return
        import sounddevice as sd

        self._close()
        # PortAudio only looks for microphones when it starts, so restart it to
        # notice a headset that has since been plugged in.
        sd._terminate()
        sd._initialize()
        self._open(sd)
        if self.stay_on:
            self._used_at = time.monotonic()
            self._stream.start()

    def set_stay_on(self, stay_on: bool) -> None:
        self.stay_on = stay_on
        self._opened_at = LONG_AGO
        self.prepare()

    def set_way(self, way: str) -> None:
        self.way = way
        self._opened_at = LONG_AGO
        self.prepare()

    def start(self, on_audio) -> None:
        import sounddevice as sd

        if self.stay_on:
            now = time.monotonic()
            if now - max(self._last_block_at, self._opened_at + CONNECTING) > 0.5:
                self._opened_at = LONG_AGO  # switched off after a while, or unplugged
                self.prepare()
            self._start_from_before(on_audio)
            return
        self._on_audio = on_audio
        if self._stream is not None:
            try:
                self._begin_or_reconnect()
                return
            except sd.PortAudioError:
                self._opened_at = LONG_AGO  # unplugged, or lost while the computer slept
        self.prepare()
        self._begin_or_reconnect()

    def _begin_or_reconnect(self) -> None:
        """
        Changing a microphone's settings can leave it open but silent for good.
        Opening it afresh brings it back.
        """
        self._begin()
        if self._sound_arrives():
            return
        logger.warning("The microphone sent nothing, so it is opened again")
        self._opened_at = LONG_AGO
        self.prepare()
        self._begin()
        if not self._sound_arrives():
            self._opened_at = LONG_AGO
            raise RuntimeError("it is not sending any sound")

    def _sound_arrives(self) -> bool:
        give_up = time.monotonic() + CONNECTING
        while not self._first_at and time.monotonic() < give_up:
            time.sleep(0.01)
        return bool(self._first_at)

    def _start_from_before(self, on_audio) -> None:
        with self._lock:
            now = self._used_at = time.monotonic()
            self._first_at, self._seconds, self._started_at = 0.0, 0.0, now
            if self._before:
                self._first_at, self._started_at = now, now - self._stream.latency
                on_audio(np.concatenate(self._before))
                self._before.clear()
            self._on_audio = on_audio

    def _begin(self) -> None:
        self._first_at = self._seconds = 0.0
        self._started_at = time.monotonic()
        if self._resampler is not None:
            self._resampler.reset()
        self._stream.start()

    def finish(self, enough: Callable[[], bool] = lambda: False) -> None:
        """
        Stop, but not before the last word, which is still on its way from the hardware.
        `enough` can end the wait early, when the person had clearly stopped speaking.
        """
        if self._stream is not None and self._first_at:
            # Count what has arrived instead of waiting a fixed time: on a busy
            # computer the sound can be well behind. How late the first sound was
            # hints at how late it normally is, unless a headset was connecting.
            usual_delay = min(0.3, self._first_at - self._started_at)
            now = time.monotonic()
            wanted = now + TAIL + usual_delay - self._first_at
            give_up = now + TAIL + CATCH_UP
            early = False
            while not early and self._seconds < wanted and time.monotonic() < give_up:
                time.sleep(0.01)
                early = enough()
            if not early and self._seconds < wanted - 0.2:
                logger.warning("%.1f s of sound was lost", wanted - self._seconds)
                self._opened_at = LONG_AGO  # it may have stopped working: open it afresh
        self.stop()

    def stop(self) -> None:
        with self._lock:
            self._on_audio = None
            self._used_at = time.monotonic()
        if self._stream is not None and not self.stay_on:
            self._stream.stop()

    def _open(self, sd) -> None:
        if self.way:
            try:
                self._open_device(sd, find_microphone(self.name, self.way), self._wasapi(sd))
                self.opened_way = self.way
                return
            except (ValueError, sd.PortAudioError) as e:
                logger.warning("Could not open the microphone with %s: %s", self.way, e)
        self.opened_way = ""
        self._open_device(sd, find_microphone(self.name))

    def _wasapi(self, sd):
        settings = sd.WasapiSettings(auto_convert=True)
        if self.way == "raw":
            settings._streaminfo.streamOption = 1  # eStreamOptionRaw in PortAudio
        return settings

    def _open_device(self, sd, device: Optional[int], extra=None) -> None:
        self._resampler = None
        try:
            self._stream = self._new_stream(sd, device, RATE, extra)
        except sd.PortAudioError:
            # Many Windows microphones refuse 16 kHz. Record at their own rate.
            native = int(sd.query_devices(device, "input")["default_samplerate"])
            self._resampler = Resampler(native)
            self._stream = self._new_stream(sd, device, native, extra)
        self._opened_at = time.monotonic()
        info = sd.query_devices(self._stream.device)
        api = sd.query_hostapis(info["hostapi"])["name"]
        logger.info(
            "Microphone: %s (%s, %d Hz, %.2f s delay)",
            info["name"],
            api + (" raw" if extra and self.way == "raw" else ""), self._stream.samplerate,
            self._stream.latency,
        )

    def _new_stream(self, sd, device, rate: int, extra=None):
        def callback(block, frames, when, status):
            if status and status.input_overflow:
                logger.warning("The computer was too busy, and some sound was lost")
            audio = block[:, 0].copy()
            if self._resampler is not None:
                audio = self._resampler(audio)
            with self._lock:
                now = self._last_block_at = time.monotonic()
                if self._on_audio is None:
                    self._before.append(audio)
                    if now - self._used_at > SWITCH_OFF_AFTER:
                        self._before.clear()
                        self._last_block_at = self._opened_at = LONG_AGO
                        raise sd.CallbackStop
                    return
                if self._first_at:
                    self._seconds += len(block) / rate
                else:
                    self._first_at = now
                self._on_audio(audio)

        return sd.InputStream(
            samplerate=rate,
            channels=1,
            dtype="float32",
            device=device,
            blocksize=rate // 20,
            latency=QUEUE,
            extra_settings=extra,
            callback=callback,
        )

    def _close(self) -> None:
        stream, self._stream = self._stream, None
        if stream is not None:
            stream.close()


class Resampler:
    """Streaming conversion to 16 kHz: a low-pass filter, then interpolation."""

    TAPS = 63

    def __init__(self, rate: int):
        self.step = rate / RATE
        cutoff = min(0.5, 0.45 / self.step)
        n = np.arange(self.TAPS) - (self.TAPS - 1) / 2
        kernel = 2 * cutoff * np.sinc(2 * cutoff * n) * np.hamming(self.TAPS)
        self._kernel = (kernel / kernel.sum()).astype(np.float32)
        self.reset()

    def reset(self) -> None:
        """Forget the previous recording."""
        self._history = np.zeros(self.TAPS - 1, np.float32)
        self._last = 0.0  # final filtered sample of the previous block
        self._position = 1.0  # next output, counted in input samples from `_last`

    def __call__(self, block: np.ndarray) -> np.ndarray:
        joined = np.concatenate([self._history, block])
        self._history = joined[len(joined) - (self.TAPS - 1) :]
        filtered = np.convolve(joined, self._kernel, mode="valid")
        samples = np.concatenate([[self._last], filtered])
        at = np.arange(self._position, len(filtered) + 1e-9, self.step)
        self._position = (at[-1] + self.step if len(at) else self._position) - len(filtered)
        self._last = float(filtered[-1]) if len(filtered) else self._last
        return np.interp(at, np.arange(len(samples)), samples).astype(np.float32)


def save_wav(file: Path, audio: np.ndarray) -> None:
    with wave.open(str(file), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def load_wav(file: Path) -> np.ndarray:
    with wave.open(str(file), "rb") as w:
        if w.getsampwidth() != 2:
            raise ValueError("Only 16-bit WAV files are supported")
        data = np.frombuffer(w.readframes(w.getnframes()), "<i2").astype(np.float32) / 32768
        data = data.reshape(-1, w.getnchannels()).mean(axis=1).astype(np.float32)
        rate = w.getframerate()
    return data if rate == RATE else Resampler(rate)(data)
