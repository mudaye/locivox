"""Tests the next model up while the computer is idle."""

from __future__ import annotations

import logging
import time
from typing import Callable, List, Optional, Sequence, Tuple

import numpy as np

from src.dictation import engines
from src.dictation.audio import RATE
from src.dictation.catalog import LANGUAGES, ModelSpec
from src.dictation.clips import Clip, ClipStore, realistic
from src.dictation.ladder import HEADROOM, MIN_CLIPS, Ladder, Timing, slow_count
from src.dictation.latin import tidy
from src.dictation.store import ModelStore, ModelUnavailable
from src.dictation.text import word_errors

logger = logging.getLogger("locivox.dictation.tuner")

DOWNLOAD_RETRY = 6 * 3600


class Interrupted(Exception):
    """The person started dictating, so the measurements would be wrong."""


class Tuner:
    def __init__(
        self,
        ladder: Ladder,
        store: ModelStore,
        clips: ClipStore,
        interrupted: Callable[[], bool] = lambda: False,
        create: Callable = engines.create,
        clock: Callable[[], float] = time.perf_counter,
    ):
        self.ladder = ladder
        self.store = store
        self.clips = clips
        self.interrupted = interrupted
        self.create = create
        self.clock = clock
        self._retry_download_at = 0.0

    def run_once(self, language: str, recent: Sequence[np.ndarray] = ()) -> Optional[ModelSpec]:
        """Test one model. Returns it if this language should now use it."""
        candidate = self.ladder.next_candidate(language)
        if candidate is None:
            return None
        labelled = self.clips.load(language)
        speech = [c.audio for c in labelled] if len(labelled) >= MIN_CLIPS else list(recent)
        if len(speech) < MIN_CLIPS:
            return None  # nothing realistic to test with yet, so do not download either
        if not self.store.installed(candidate) and self.clock() < self._retry_download_at:
            return None
        try:
            folder = self.store.install(candidate)
        except ModelUnavailable as e:
            logger.warning("%s", e)
            self._retry_download_at = self.clock() + DOWNLOAD_RETRY
            return None
        try:
            engine = self.create(candidate, folder, self.ladder.hardware)
            timings = self._time(engine, language, realistic(speech))
            errors = None
            if len(labelled) >= MIN_CLIPS and slow_count(timings, self.ladder.limit) == 0:
                errors = (
                    self._errors_now(language, labelled),
                    self._errors(engine, language, labelled),
                )
        except Interrupted:
            logger.info("Testing %s was interrupted. It will be tried again.", candidate.name)
            return None
        except Exception:
            logger.exception("%s does not work on this computer", candidate.name)
            self.ladder.reject(language, candidate)
            return None
        return candidate if self.ladder.judge(language, candidate, timings, errors) else None

    def _transcribe(self, engine, language: str, audio: np.ndarray) -> Tuple[str, float]:
        if self.interrupted():
            raise Interrupted
        start = self.clock()
        text = engine.transcribe(audio, LANGUAGES[language])
        took = self.clock() - start
        if self.interrupted():
            raise Interrupted
        return text, took

    def _time(self, engine, language: str, speech: Sequence[np.ndarray]) -> List[Timing]:
        self._transcribe(engine, language, speech[0][: 2 * RATE])  # first run is always slow
        timings = []
        for audio in speech:
            seconds = len(audio) / RATE
            took = self._transcribe(engine, language, audio)[1]
            if slow_count([(seconds, took)], self.ladder.limit * HEADROOM):
                # Other programs, such as a virus scan of the new download, can only
                # make a model look slower. The better of two runs is the fair one.
                took = min(took, self._transcribe(engine, language, audio)[1])
            timings.append((seconds, took))
            if slow_count(timings, self.ladder.limit):
                break  # already failed; do not keep a weak laptop busy
        return timings

    def _errors(self, engine, language: str, clips: Sequence[Clip]) -> float:
        wrong = total = 0
        for clip in clips:
            heard, _ = self._transcribe(engine, language, clip.audio)
            errors, words = word_errors(clip.text, tidy(heard, LANGUAGES[language]))
            wrong, total = wrong + errors, total + words
        return wrong / max(1, total)

    def _errors_now(self, language: str, clips: Sequence[Clip]) -> float:
        spec = self.ladder.current(language)
        engine = self.create(spec, self.store.install(spec), self.ladder.hardware)
        return self._errors(engine, language, clips)
