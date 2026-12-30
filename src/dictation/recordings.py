"""
The last few recordings and what was written for them, so that a mistake can still be looked
into after the next dictation. Only ever held in memory.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import List

import numpy as np

from src.dictation.audio import RATE

LONGEST = 30 * 60  # seconds in all, about 60 MB. The newest is kept whole, however long it is


@dataclass
class Recording:
    language: str
    sound: np.ndarray
    text: str = ""  # empty if nothing was understood
    command: bool = False  # it was an instruction to Locivox, so nothing was typed
    at: float = field(default_factory=time.time)

    @property
    def seconds(self) -> float:
        return len(self.sound) / RATE

    @property
    def audio(self) -> np.ndarray:
        if self.sound.dtype == np.int16:
            return self.sound.astype(np.float32) / 32767
        return self.sound

    def pack(self) -> None:
        """Half the memory, and as good as the file it may be saved to."""
        if self.sound.dtype != np.int16:
            self.sound = (np.clip(self.sound, -1, 1) * 32767).astype(np.int16)


class Recordings:
    """Added to by the thread that transcribes, and read by the tray menu."""

    def __init__(self, keep: int = 1):
        self._keep = keep
        self._all: List[Recording] = []  # oldest first
        self._lock = threading.Lock()

    def add(self, recording: Recording) -> None:
        with self._lock:
            if self._all and self._keep > 1:
                self._all[-1].pack()  # the newest shares its sound with the rest of Locivox
            self._all.append(recording)
            self._trim()

    def keep(self, number: int) -> None:
        with self._lock:
            self._keep = number
            self._trim()

    def newest_first(self) -> List[Recording]:
        with self._lock:
            return self._all[::-1]

    def _trim(self) -> None:
        del self._all[: -self._keep]
        while len(self._all) > 1 and sum(r.seconds for r in self._all) > LONGEST:
            del self._all[0]
