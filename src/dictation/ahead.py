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
GAP = 0.2  # seconds of quiet that set an instruction apart from the words before it
PHRASE = 0.6  # seconds of quiet that end a phrase, which can then be pasted
SHORTEST_PHRASE = 2.0  # seconds; anything less waits for more, as models need some context
LOOK_EVERY = RATE // 10  # samples between looks at new sound
TYPE_EVERY = 0.6  # the same, when they are also pasted: a word needs two readings for that
TYPE_SHARE = 0.5  # and with more of the processor, as little is left to do at the end
WORDS_EVERY = 1.0  # seconds between updates of the words on screen
FIRST_WORDS = 0.5  # seconds of sound before the first of them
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


def sounding_for(audio: np.ndarray) -> float:
    """Seconds from the first sound to the last."""
    levels = loudness(audio)
    loud = np.flatnonzero(levels > soft_level(levels)) if len(levels) else levels
    return (int(loud[-1]) + 1 - int(loud[0])) * FRAME / RATE if len(loud) else 0.0


def after_gaps(audio: np.ndarray) -> List[int]:
    """The middle of each short pause, in samples, beginning with the last one."""
    levels = loudness(audio)
    loud = np.flatnonzero(levels > soft_level(levels)) if len(levels) else levels
    gaps = np.flatnonzero(np.diff(loud) * FRAME >= GAP * RATE)
    return [int(loud[i] + loud[i + 1]) // 2 * FRAME for i in gaps[::-1]]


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


def safe(before: List[str], now: List[str]) -> List[str]:
    """
    The words that can be pasted, because two readings agree on them. The last word of each
    does not count: it may be half a word, and has a full stop that may not belong there.
    """
    return agreed(before[:-1], now[:-1])[0].split()


def after(typed: List[str], words: List[str]) -> List[str]:
    """What is left of `words` once `typed` is, even if a few of those came out differently."""
    if not typed:
        return words
    row = list(range(len(words) + 1))  # edits that turn what was typed into the first words
    for i, was in enumerate(map(_plain, typed), 1):
        corner, row[0] = row[0], i
        for j, word in enumerate(map(_plain, words), 1):
            corner, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, corner + (was != word))
    return words[min(range(len(row)), key=lambda j: (row[j], abs(j - len(typed)))) :]


def _plain(word: str) -> str:
    return word.lower().strip(".,?!।")
