"""
From key press to pasted text. Nothing here knows about trays or hotkeys, so it
can be tested without a screen, keyboard or microphone.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass
from typing import Callable, Deque, Dict, List, Optional

import numpy as np

from src.dictation import engines
from src.dictation.audio import CONNECTING, RATE, Segmenter, has_speech, level_out, loudness
from src.dictation.catalog import LANGUAGES, MODELS, ModelSpec
from src.dictation.commands import HINTS, LONGEST
from src.dictation.ladder import Ladder
from src.dictation.latin import in_latin, tidy
from src.dictation.store import ModelStore
from src.dictation.text import Vocabulary

logger = logging.getLogger("locivox.dictation")

SHORTEST = 0.3  # seconds; anything less is an accidental tap
MUTED = 0.0005  # a working microphone always picks up more than this


@dataclass
class Result:
    language: str
    text: str
    audio: np.ndarray
    took: float  # seconds from the key release to the text being pasted
    pasted: bool = True


def opening_volume(audio: List[np.ndarray]) -> str:
    """Shows whether a microphone fades in, which swallows the first word."""
    start = np.concatenate(audio)[: 3 * RATE // 2] if audio else np.zeros(0)
    pieces = [start[i : i + RATE // 10] for i in range(0, len(start), RATE // 10)]
    return " ".join(f"{20 * np.log10(max(1e-5, np.sqrt(np.mean(p * p)))):.0f}" for p in pieces)


def already_speaking(audio: np.ndarray) -> bool:
    """Whether speech fills most of the first 0.3 s, so that a word was probably cut."""
    levels = loudness(audio)
    # Several frames, because a key that is pressed clicks.
    loud = levels[:10] > 0.25 * np.percentile(levels, 80) if len(levels) > 20 else []
    return int(np.sum(loud)) >= 5


class _Take:
    """One recording, from key press to release."""

    def __init__(self, language: str):
        self.language = language
        self.segmenter = Segmenter()
        self.audio: List[np.ndarray] = []
        self.unread: List[np.ndarray] = []  # quiet parts, before any speech was found
        self.heard = False
        self.texts: List[str] = []
        self.released_at = 0.0
        self.sound_at: Optional[float] = None  # when sound started to arrive
        self.live = False  # the person has been told to speak
        self.cancelled = False


class Dictation:
    """
    Speech is transcribed on one worker thread. Long dictations are transcribed
    at each pause while the person is still talking, so that only the last few
    seconds remain to be done when they let go of the key.
    """

    def __init__(
        self,
        ladder: Ladder,
        store: ModelStore,
        vocabulary: Vocabulary,
        microphone,
        deliver: Callable[[str], bool],
        notify: Callable[[str], None] = lambda message: None,
        on_state: Callable[[str], None] = lambda state: None,
        create: Callable = engines.create,
        clock: Callable[[], float] = time.monotonic,
        on_level: Callable[[float], None] = lambda loudness: None,
        on_download: Callable[[ModelSpec, int, int], None] = lambda spec, done, total: None,
    ):
        self.ladder = ladder
        self.store = store
        self.vocabulary = vocabulary
        self.microphone = microphone
        self.deliver = deliver
        self.notify = notify
        self.on_state = on_state
        self.create = create
        self.clock = clock
        self.on_level = on_level
        self.on_download = on_download
        self.last: Optional[Result] = None
        self.last_audio: Optional[np.ndarray] = None  # also when nothing was understood
        # Recent speech for timing new models. Only ever held in memory.
        self.recent: Dict[str, Deque[np.ndarray]] = {}
        self.last_used = clock()
        self.early_starts = 0  # recordings that began in the middle of speech
        self.fade = 0.0  # seconds after the key press before this microphone can be heard
        # Given what a model heard, in Latin letters. Returns True if it was an instruction to
        # Locivox, which is then not typed. None while spoken instructions are off.
        self.on_command: Optional[Callable[[str], bool]] = None
        self._command_engine: Optional[engines.Engine] = None
        self._take: Optional[_Take] = None
        self._working = threading.Event()
        self._jobs: "queue.Queue[Optional[Callable[[], None]]]" = queue.Queue()
        self._engine: Optional[engines.Engine] = None
        self._engine_id = ""
        self._thread = threading.Thread(target=self._work, name="dictation", daemon=True)
        self._thread.start()

    # -- called from the hotkey ------------------------------------------------

    @property
    def busy(self) -> bool:
        return self._take is not None or self._working.is_set() or not self._jobs.empty()

    def start(self, language: str) -> None:
        if self._take is not None:
            return
        take = _Take(language)
        self._take = take

        pressed_at = self.clock()

        def on_audio(block: np.ndarray) -> None:
            waited = self.clock() - pressed_at
            if not take.audio:
                logger.info("First audio %.2f s after the key press", waited)
            # A Bluetooth headset can send empty audio for seconds while it connects,
            # and words spoken before then are lost. So "recording" waits for sound,
            # but not for ever: some microphones are perfectly silent in a quiet room.
            if take.sound_at is None and (block.any() or waited > CONNECTING):
                take.sound_at = waited
                logger.info("First sound %.2f s after the key press", waited)
            if not take.live and take.sound_at is not None and waited >= self.fade:
                take.live = True
                self.on_state("recording")
            take.audio.append(block)
            self.on_level(float(np.sqrt(np.mean(block * block))) if len(block) else 0.0)
            segment = take.segmenter.add(block)
            if segment is not None:
                self._jobs.put(lambda: self._segment(take, segment))

        self.on_state("opening")
        try:
            self.microphone.start(on_audio)
        except Exception as e:
            self._take = None
            logger.exception("Could not open the microphone")
            self.on_state("error")
            self.notify(f"Could not open the microphone: {e}")

    def stop(self) -> None:
        released_at = self.clock()
        take = self._end(self.microphone.finish)
        if take is None:
            return
        take.released_at = released_at
        if sum(map(len, take.audio)) < SHORTEST * RATE:
            take.cancelled = True
            self.on_state("ready")
            self.notify("That was too short. Keep recording for as long as you speak.")
            return
        self.on_state("working")
        self._jobs.put(lambda: self._finish(take))
        self.ready_microphone()

    def cancel(self) -> None:
        take = self._end(self.microphone.stop)
        if take is not None:
            take.cancelled = True
            self.on_state("ready")

    def ready_microphone(self) -> None:
        try:
            self.microphone.prepare()
        except Exception:
            logger.exception("Could not prepare the microphone")  # `start` tries again

    @property
    def recording(self) -> bool:
        return self._take is not None

    def _end(self, close_microphone: Callable[[], None]) -> Optional[_Take]:
        take = self._take
        if take is None:
            return None
        try:
            close_microphone()
        except Exception:
            logger.exception("The microphone did not close cleanly")
        self._take = None
        self.last_used = self.clock()
        return take

    def prepare(self, language: str) -> None:
        """Load the model for a language in the background."""
        self._jobs.put(lambda: self._prepare(language))

    def close(self) -> None:
        self.cancel()
        self._jobs.put(None)
        self._thread.join(timeout=10)

    def wait(self) -> None:
        """Block until everything asked for so far is done."""
        done = threading.Event()
        self._jobs.put(done.set)
        done.wait()

    # -- on the worker thread --------------------------------------------------

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            if job is None:
                return
            self._working.set()
            try:
                job()
            except Exception as e:
                logger.exception("Dictation failed")
                self.on_state("error")
                self.notify(f"Dictation failed: {e}")
            finally:
                self._working.clear()

    def _prepare(self, language: str) -> None:
        self._engine_for(language)
        try:
            self._load_command_engine(language)
        except Exception as e:
            logger.exception("Could not load the model for voice commands")
            self.notify(f"Voice commands will not work in this language yet: {e}")
        self.on_state("ready")

    def _load_command_engine(self, language: str) -> None:
        """Commands are spoken in English, which the models for other languages mishear."""
        english = getattr(self._engine, "english", None)
        if self.on_command is None or language == "english" or english is not None:
            self._command_engine = english
        elif self._command_engine is None:
            self._command_engine = self._create(MODELS["parakeet-small"], "english")

    def _engine_for(self, language: str) -> engines.Engine:
        spec = self.ladder.current(language)
        while spec.id != self._engine_id or self._engine is None:
            try:
                self._load(spec, language)
            except Exception as e:
                logger.exception("Could not load %s", spec.name)
                lower = self.ladder.step_down(language)
                if lower is None:
                    raise RuntimeError(f"{spec.name} could not be loaded: {e}") from e
                self.notify(f"{spec.name} could not be loaded. Using {lower.name}.")
                spec = lower
        return self._engine

    def _load(self, spec: ModelSpec, language: str) -> None:
        self._engine, self._engine_id = None, ""  # free the old model first
        self._engine, self._engine_id = self._create(spec, language), spec.id

    def _create(self, spec: ModelSpec, language: str) -> engines.Engine:
        if not self.store.installed(spec):
            self.on_state("downloading")
            self.notify(f"Downloading {spec.name} ({spec.download_mb} MB). This happens once.")
        engine = self.create(
            spec,
            self.store.install(spec, lambda done, total: self.on_download(spec, done, total)),
            self.ladder.hardware,
        )
        engine.transcribe(np.zeros(RATE, np.float32), LANGUAGES[language])  # first run is slow
        tidy("नमस्ते", LANGUAGES[language])  # so is this, which reads the word lists
        return engine

    def _is_command(self, take: _Take, text: str = "") -> bool:
        """
        Whether this was an instruction, which has then been carried out. `text` is what the
        language's own model wrote. Without it, an English model listens.
        """
        if self.on_command is None or len(self.last_audio) > LONGEST * RATE:
            return False
        if text:
            return self.on_command(in_latin(text, LANGUAGES[take.language].code))
        if self._command_engine is None or not has_speech(self.last_audio):
            return False
        heard = self._command_engine.transcribe(
            level_out(self.last_audio), LANGUAGES["english"], [*self.vocabulary.names, *HINTS]
        )
        return self.on_command(heard)

    def _segment(self, take: _Take, audio: np.ndarray) -> None:
        if take.cancelled or not len(audio):
            return
        take.unread.append(audio)
        take.heard = take.heard or has_speech(audio)
        if not take.heard:
            return
        engine = self._engine_for(take.language)
        for part in take.unread:
            # Now that there is speech, a softer part of it counts too. True silence
            # is still skipped, because models invent words for it.
            if has_speech(part, soft=True):
                text = engine.transcribe(
                    level_out(part), LANGUAGES[take.language], self.vocabulary.names
                )
                take.texts.append(text)
        take.unread = []

    def _finish(self, take: _Take) -> None:
        self.last_audio = np.concatenate(take.audio)
        started = self.clock()
        if take.language != "english" and self._is_command(take):
            return
        checking = self.clock() - started
        self._segment(take, take.segmenter.finish())
        logger.info("Volume at the start, every 0.1 s: %s dB", opening_volume(take.audio))
        if already_speaking(self.last_audio):
            logger.info("Speech had already begun when the recording started")
            self.early_starts += 1
        text = tidy(" ".join(t for t in take.texts if t), LANGUAGES[take.language])
        text = self.vocabulary.apply(text)
        if not text:
            self.on_state("ready")
            self.notify(self._why_nothing(take))
            return
        if self._is_command(take, text):
            return
        pasted = self.deliver(text)
        took = self.clock() - take.released_at
        audio = self.last_audio
        self.last = Result(take.language, text, audio, took, pasted)
        self.last_used = self.clock()
        self.recent.setdefault(take.language, deque(maxlen=8)).append(audio[: 25 * RATE])
        seconds = len(audio) / RATE
        # Never log the text itself: it can hold anything the person says.
        volume = 20 * np.log10(max(1e-6, float(np.percentile(loudness(audio), 80))))
        logger.info(
            "%.1f s of %s in %.2f s with %s, %.2f s of it to check for a command, volume %.0f dB",
            seconds, take.language, took, self._engine_id, checking, volume,
        )
        self.on_state("ready")
        if not pasted:
            self.notify("The text is on the clipboard. Paste it to insert it.")
        lower = self.ladder.record(take.language, seconds, took - checking)
        if lower is not None:
            self.notify(f"That was too slow, so I switched to {lower.name}.")
            self.prepare(take.language)

    @staticmethod
    def _why_nothing(take: _Take) -> str:
        peak = max((float(np.abs(b).max()) for b in take.audio if len(b)), default=0.0)
        if peak < MUTED:
            where = " and Settings > Privacy > Microphone" if sys.platform == "win32" else ""
            return f"The microphone sent only silence. Check that it is not muted{where}."
        return "No speech was heard. Try speaking louder or closer to the microphone."
