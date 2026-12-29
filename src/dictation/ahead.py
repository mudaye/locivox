"""
Reading speech before the person has finished it. Two experiments use this, both off unless
the person turns them on: pasting sooner, and showing the words while they are spoken.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import numpy as np

from src.dictation.audio import FRAME, RATE, loudness, soft_level

PAUSE = 0.2  # seconds of quiet that make it worth reading what there is
SETTLED = 0.35  # seconds of quiet after which no late last word is expected
PHRASE = 0.6  # seconds of quiet that end a phrase, which can then be pasted
SHORTEST_PHRASE = 2.0  # seconds; anything less waits for more, as models need some context
LOOK_EVERY = RATE // 10  # samples between looks at new sound
WORDS_EVERY = 1.0  # seconds between updates of the words on screen
SHARE = 0.25  # the most of the time that updates may take, as the final text waits for them


@dataclass
class Reading:
    """What a model made of the speech so far."""

    segment: int  # which piece of a long dictation it belongs to
    length: int  # samples read
    spoken: int  # where the last sound in them ended
    text: str
    command: str = ""  # what the English model heard, where that is used for instructions

    def covers(self, segment: int, audio: np.ndarray) -> bool:
        """Whether reading all of `audio` could add nothing, because the rest is quiet."""
        return (
            self.segment == segment
            and self.length - self.spoken >= (PAUSE - 0.05) * RATE  # no word was cut in half
            and self.spoken <= len(audio)
            and end_of_sound(audio) <= max(self.length, self.spoken)
        )


def end_of_sound(audio: np.ndarray) -> int:
    """
    In samples. The level is a low one, so that soft last words count as sound. Noise then
    often does too, in which case nothing is gained and nothing is lost.
    """
    levels = loudness(audio)
    if not len(levels):
        return 0
    loud = np.flatnonzero(levels > soft_level(levels))
    return (int(loud[-1]) + 1) * FRAME if len(loud) else 0


def with_more_quiet(audio: np.ndarray, spoken: int) -> np.ndarray:
    """
    The Indian models drop some last words that have little quiet after them. So lengthen
    the quiet with its own sound, played backwards, to what a finished recording has.
    """
    quiet = audio[spoken:][::-1]
    missing = int(SETTLED * RATE) - len(quiet)
    if missing <= 0 or len(quiet) < FRAME:
        return audio
    return np.concatenate([audio, np.resize(quiet, missing)])


def quiet_for(audio: np.ndarray) -> float:
    """Seconds since the last sound."""
    return (len(audio) - end_of_sound(audio)) / RATE


def agreed(before: List[str], now: List[str]) -> Tuple[str, str]:
    """
    The words that two readings in a row agree on, and the rest, which may still change.
    From "Turning Whisper into Real-Time Transcription System", arXiv 2307.14743.
    """
    same = 0
    while same < min(len(before), len(now)) and _plain(before[same]) == _plain(now[same]):
        same += 1
    return " ".join(now[:same]), " ".join(now[same:])


def _plain(word: str) -> str:
    return word.lower().strip(".,?!।")
