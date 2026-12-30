"""
Decides which model each language uses on this computer.

A model moves up a step only after passing two tests: it answers within the time
limit, and it makes fewer mistakes on the person's own recordings. Without any
recordings, the ladder's order (from published results) stands in for the second
test. A model that turns out too slow in daily use is stepped down.
"""

from __future__ import annotations

import json
import logging
import os
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from src.dictation.catalog import LANGUAGES, ModelSpec, ladder
from src.dictation.hardware import Hardware

logger = logging.getLogger("locivox.dictation.ladder")

DAY = 24 * 3600
RETEST_AFTER = 14 * DAY
WINDOW = 10  # recent dictations considered
MAX_SLOW = 1  # "9 of 10 within the limit"
MIN_SAMPLES = 5  # do not judge a model on fewer dictations than this
HEADROOM = 0.85  # a new model must beat the limit clearly, or it would bounce back
MIN_CLIPS = 3
TEST_VERSION = 2  # raise when models are tested differently, to test them all again

Timing = Tuple[float, float]  # (seconds of audio, seconds to text)


def time_limit(audio_seconds: float, limit: float) -> float:
    """`limit` applies to a 10-second sentence. Longer speech gets more, in proportion."""
    return limit * max(1.0, audio_seconds / 10)


def slow_count(timings: Sequence[Timing], limit: float) -> int:
    return sum(1 for audio, took in timings if took > time_limit(audio, limit))


def describe(timings: Sequence[Timing]) -> str:
    if not timings:
        return "no timings"
    worst = max(took / max(1.0, audio / 10) for audio, took in timings)
    return f"up to {worst:.1f} s for a 10 s sentence"


class Ladder:
    def __init__(
        self,
        state_file: Path,
        hardware: Hardware,
        limit: float = 2.0,
        max_download_mb: int = 700,
        installed: Callable[[ModelSpec], bool] = lambda spec: False,
        now: Callable[[], float] = time.time,
    ):
        self.file = Path(state_file)
        self.hardware = hardware
        self.limit = limit
        self.max_download_mb = max_download_mb
        self.installed = installed
        self.now = now
        self._timings: Dict[str, List[Timing]] = {}
        self._state = self._load()

    # -- saved state ---------------------------------------------------------

    def _load(self) -> dict:
        fresh = {
            "hardware": self.hardware.signature,
            "limit": self.limit,
            "test": TEST_VERSION,
            "current": {},
            "rejected": {},
        }
        try:
            state = json.loads(self.file.read_text(encoding="utf-8"))
            same = all(state[k] == fresh[k] for k in ("hardware", "limit", "test"))
            usable = isinstance(state["current"], dict) and isinstance(state["rejected"], dict)
        except (OSError, ValueError, KeyError, TypeError):
            return fresh
        # Results from other hardware or another limit say nothing about this one.
        return state if same and usable else fresh

    def _save(self) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.file.with_name(self.file.name + ".tmp")
        temporary.write_text(json.dumps(self._state, indent=2), encoding="utf-8")
        os.replace(temporary, self.file)

    # -- choosing ------------------------------------------------------------

    def fits(self, spec: ModelSpec) -> bool:
        if spec.needs_gpu and not self.hardware.cuda:
            return False
        return spec.ram_mb <= self.hardware.ram_mb * 0.4

    def steps(self, language: str) -> List[ModelSpec]:
        every = ladder(language)
        # The first step is always kept: a slow answer beats no answer.
        return [s for i, s in enumerate(every) if i == 0 or self.fits(s)]

    def current(self, language: str) -> ModelSpec:
        steps = self.steps(language)
        chosen = self._state["current"].get(language)
        return next((s for s in steps if s.id == chosen), steps[0])

    def next_candidate(self, language: str) -> Optional[ModelSpec]:
        """The next model up that is worth testing now, if there is one."""
        steps = self.steps(language)
        above = steps[steps.index(self.current(language)) + 1 :]
        for spec in above:
            if self._recently_rejected(language, spec):
                continue
            if self.installed(spec):
                return spec
            if not spec.gated and spec.download_mb <= self.max_download_mb:
                return spec
        return None

    def needs_install(self, language: str) -> List[ModelSpec]:
        """Better models that only the person can decide to download."""
        steps = self.steps(language)
        return [
            s
            for s in steps[steps.index(self.current(language)) + 1 :]
            if not self.installed(s)
            and (s.gated or s.download_mb > self.max_download_mb)
            and not self._recently_rejected(language, s)
        ]

    def _recently_rejected(self, language: str, spec: ModelSpec) -> bool:
        when = self._state["rejected"].get(f"{language}/{spec.id}")
        return when is not None and self.now() - when < RETEST_AFTER

    # -- learning ------------------------------------------------------------

    def judge(
        self,
        language: str,
        candidate: ModelSpec,
        timings: Sequence[Timing],
        errors: Optional[Tuple[float, float]] = None,
    ) -> bool:
        """
        Move up to `candidate` if it passes. `errors` holds the error rates of the
        current model and the candidate on the person's own recordings, if any.
        """
        fast = bool(timings) and slow_count(timings, self.limit * HEADROOM) * 10 <= len(timings)
        better = errors is None or errors[1] < errors[0]
        if fast and better:
            logger.info(
                "%s: moving up to %s (%s)", language, candidate.name, describe(timings)
            )
            self._set(language, candidate)
            return True
        if not fast:
            reason = f"too slow: {describe(timings)}, with a limit of {self.limit * HEADROOM:.1f} s"
        else:
            reason = f"not more accurate: {errors[1]:.0%} of words wrong, now {errors[0]:.0%}"
        logger.info("%s: not using %s (%s)", language, candidate.name, reason)
        self.reject(language, candidate)
        return False

    def reject(self, language: str, spec: ModelSpec) -> None:
        self._state["rejected"][f"{language}/{spec.id}"] = self.now()
        self._save()

    def record(self, language: str, audio_seconds: float, took: float) -> Optional[ModelSpec]:
        """Note a real dictation. Returns the lighter model if we just stepped down."""
        timings = self._timings.setdefault(language, [])
        timings.append((audio_seconds, took))
        del timings[:-WINDOW]
        if len(timings) < MIN_SAMPLES or slow_count(timings, self.limit) <= MAX_SLOW:
            return None
        return self.step_down(language)

    def step_down(self, language: str) -> Optional[ModelSpec]:
        steps = self.steps(language)
        spec = self.current(language)
        position = steps.index(spec)
        if position == 0:
            return None
        self.reject(language, spec)
        # Skip steps already known to be wrong for this person or computer.
        below = steps[:position]
        good = [s for s in below[1:] if not self._recently_rejected(language, s)]
        lower = good[-1] if good else below[0]
        logger.info("%s: stepping down to %s", language, lower.name)
        self._set(language, lower)
        return lower

    def choose(self, language: str, model_id: str) -> None:
        """The person picked a model by hand."""
        if model_id not in LANGUAGES[language].ladder:
            raise ValueError(f"{model_id} cannot be used for {language}")
        self._state["rejected"].pop(f"{language}/{model_id}", None)
        self._set(language, next(s for s in ladder(language) if s.id == model_id))

    def _set(self, language: str, spec: ModelSpec) -> None:
        self._state["current"][language] = spec.id
        self._timings.pop(language, None)
        self._save()
