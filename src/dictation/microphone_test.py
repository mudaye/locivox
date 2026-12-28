"""
Finds how long a microphone needs before it can be heard, and which way of
opening it is quickest. Some laptops fade the sound in or filter it at first,
which swallows the first word.

It runs as its own process, because a sound driver can hang. It reads the
microphone's name as JSON on stdin, and the person counts aloud meanwhile.
"""

from __future__ import annotations

import json
import logging
import sys
import time
from typing import Dict, List, Optional, Tuple

import numpy as np

from src.dictation.audio import FRAME, RATE, WAYS, Microphone, loudness

TRIES = 5
RECORD = 1.2
REST = 2.0  # the driver goes back to sleep in between, as it does between dictations
TAKES = round(TRIES * (RECORD + REST) * (len(WAYS) if sys.platform == "win32" else 1))
WORTH_IT = 0.15  # seconds that another way must save before it replaces the usual one


def quiet_for(audio: np.ndarray) -> Optional[float]:
    """Seconds until the sound is about as loud as it stays. None if there was no speech."""
    levels = loudness(audio)
    if len(levels) < 10:
        return None
    speech = float(np.percentile(levels, 80))
    if speech < 0.002:
        return None
    loud = levels > speech / 4
    # Two frames in a row, because a click is shorter.
    return float(np.argmax(loud[:-1] & loud[1:])) * FRAME / RATE


def measure(name: str, way: str) -> List[float]:
    """For each try, the seconds after asking for sound during which speech was lost."""
    microphone, lost = Microphone(name, way=way), []
    microphone.prepare()
    if microphone.opened_way != way:
        raise RuntimeError("not available")
    for _ in range(TRIES):
        time.sleep(REST)
        blocks: List[np.ndarray] = []
        arrived: List[float] = []

        def on_audio(block: np.ndarray) -> None:
            arrived.append(time.monotonic())
            blocks.append(block)

        asked = time.monotonic()
        microphone.start(on_audio)
        time.sleep(RECORD)
        microphone.stop()
        quiet = quiet_for(np.concatenate(blocks))
        if quiet is not None:
            lost.append(max(0.0, arrived[0] - len(blocks[0]) / RATE - asked) + quiet)
    return lost


def choose(lost: Dict[str, List[float]]) -> Optional[Tuple[str, float]]:
    """The way to use and what it still loses. None if too little speech was heard."""
    # The middle one, because some tries begin in a pause between two words.
    usual = {way: float(np.median(tries)) for way, tries in lost.items() if len(tries) >= 3}
    if not usual:
        return None
    best = min(usual, key=lambda way: usual[way])
    if "" in usual and usual[""] - usual[best] < WORTH_IT:
        best = ""
    return best, usual[best]


def main() -> None:
    from src.dictation.settings import log_file

    name = json.loads(sys.stdin.read())["name"]
    logging.basicConfig(
        filename=log_file(),
        encoding="utf-8",
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logger = logging.getLogger("locivox.dictation.microphone_test")
    lost = {}
    for way in WAYS if sys.platform == "win32" else ("",):
        try:
            lost[way] = measure(name, way)
        except Exception as e:
            logger.warning("Microphone test, %s: %s", way or "usual", e)
            continue
        shown = " ".join(f"{seconds:.2f}" for seconds in lost[way]) or "no speech"
        logger.info("Microphone test, %s: speech lost for %s s", way or "usual", shown)
    print(json.dumps({"lost": lost}))


if __name__ == "__main__":
    main()
