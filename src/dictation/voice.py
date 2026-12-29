"""
Speaking phrases aloud, with a Piper voice run by sherpa-onnx.

A voice is given sounds, not letters. The usual program for turning letters into sounds,
eSpeak NG, has a licence (GPL) that Locivox's does not fit with, and makes mistakes in Bengali,
such as "aponi" for "apni". So the sounds of each phrase are kept with it, in `practice_data`.
"""

from __future__ import annotations

import json
import os
import unicodedata
from pathlib import Path
from typing import Tuple

import numpy as np

SLOWLY = 0.7


def _bytes(number: int, data: bytes) -> bytes:
    """One field of a protobuf message, the format of a model file."""
    out = bytearray()
    for value in (number << 3 | 2, len(data)):
        while value > 127:
            out.append(value & 127 | 128)
            value >>= 7
        out.append(value)
    return bytes(out) + data


def describe(settings: dict) -> bytes:
    """
    What sherpa-onnx wants to read in the model file, which Piper keeps in a file beside it.
    Protobuf lets fields be added by appending them, so this goes at the end of the model.
    """
    facts = {
        "model_type": "vits",
        "comment": "piper",
        "language": settings["language"]["name_english"],
        "voice": settings["espeak"]["voice"],
        "has_espeak": "1",
        "n_speakers": str(settings["num_speakers"]),
        "sample_rate": str(settings["audio"]["sample_rate"]),
    }
    return b"".join(
        _bytes(14, _bytes(1, name.encode()) + _bytes(2, value.encode()))
        for name, value in facts.items()
    )


def adapt(folder: Path) -> dict:
    """Make a downloaded Piper voice usable, once. Returns its settings."""
    settings = json.loads((folder / "voice.json").read_text(encoding="utf-8"))
    ready, tokens = folder / "sherpa.onnx", folder / "tokens.txt"
    if not (ready.exists() and tokens.exists()):
        part = folder / "sherpa.onnx.part"
        part.write_bytes((folder / "model.onnx").read_bytes() + describe(settings))
        lines = [f"{s} {ids[0]}\n" for s, ids in settings["phoneme_id_map"].items() if len(s) == 1]
        tokens.write_text("".join(lines), encoding="utf-8")
        os.replace(part, ready)
        (folder / "model.onnx").unlink()  # its copy is all that is needed
    return settings


class Voice:
    def __init__(self, folder: Path, threads: int):
        import sherpa_onnx as so

        settings = adapt(folder)
        style = settings["inference"]
        model = so.OfflineTtsVitsModelConfig(
            model=str(folder / "sherpa.onnx"),
            tokens=str(folder / "tokens.txt"),
            noise_scale=style["noise_scale"],
            noise_scale_w=style["noise_w"],
        )
        self._tts = so.OfflineTts(
            so.OfflineTtsConfig(model=so.OfflineTtsModelConfig(vits=model, num_threads=threads))
        )

    def say(self, sounds: str, speaker: int, speed: float = 1.0) -> Tuple[np.ndarray, int]:
        """The audio, and how many samples of it make a second."""
        import sherpa_onnx as so

        how = so.GenerationConfig()
        how.sid, how.speed = speaker, speed
        # The voice knows a nasal vowel as a vowel and a separate mark.
        how.phoneme_codepoints = [[ord(c) for c in unicodedata.normalize("NFD", sounds)]]
        spoken = self._tts.generate(" ", how)
        return np.asarray(spoken.samples, np.float32), spoken.sample_rate
