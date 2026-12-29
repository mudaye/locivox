"""
An experiment: models built to write while the person is still speaking.

They are kept apart from the catalogue on purpose. Nothing here is used for dictation; the
command `try-live` only measures whether this computer could keep up with one.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np

from src.dictation.audio import RATE
from src.dictation.catalog import HF, LANGUAGES, ModelSpec
from src.dictation.clips import Clip
from src.dictation.latin import tidy
from src.dictation.text import word_errors

MOST_WORK = 0.5  # the share of the time a model may be busy, so that the computer stays usable
AFTER = 0.8  # seconds of silence that let a model finish its last word
CODES = {"english": "", "hindi": "hi-IN"}  # what the model has to be told
CHUNKS = (560, 1120)  # thousandths of a second heard at a time


def _nemotron(language: str, chunk: int, name: str, commit: str) -> ModelSpec:
    folder = f"{HF}/csukuangfj2/sherpa-onnx-nemotron-{name}/resolve/{commit}"
    files = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
    return ModelSpec(
        id=f"live-{language}-{chunk}",
        name=f"Nemotron streaming, {chunk / 1000:.2f} s at a time",
        engine="live",
        download_mb=680 if language == "hindi" else 662,
        ram_mb=1200,
        files=tuple((f, f"{folder}/{f}") for f in files),
    )


LIVE: Dict[Tuple[str, int], ModelSpec] = {
    ("english", 560): _nemotron(
        "english", 560, "speech-streaming-en-0.6b-560ms-int8-2026-04-25",
        "52056fdc070914a48dcd68b31b44d6a6f5b85902",
    ),
    ("english", 1120): _nemotron(
        "english", 1120, "speech-streaming-en-0.6b-1120ms-int8-2026-04-25",
        "b0b6bae3da99ea3d81b315ba018e951501850c2c",
    ),
    ("hindi", 560): _nemotron(
        "hindi", 560, "3.5-asr-streaming-0.6b-560ms-int8-2026-06-11",
        "ab43d895f5985b1bbab8b6eac8607fcdc05343f3",
    ),
    ("hindi", 1120): _nemotron(
        "hindi", 1120, "3.5-asr-streaming-0.6b-1120ms-int8-2026-06-11",
        "cba1c96ca5ef0e8393b50584ae153a79145dc492",
    ),
}


class LiveModel:
    def __init__(self, folder: Path, threads: int, language: str, chunk: int):
        import sherpa_onnx

        self._code = CODES[language]
        self._chunk = chunk * RATE // 1000
        self._recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            encoder=str(folder / "encoder.int8.onnx"),
            decoder=str(folder / "decoder.int8.onnx"),
            joiner=str(folder / "joiner.int8.onnx"),
            tokens=str(folder / "tokens.txt"),
            num_threads=threads,
        )

    def transcribe(self, audio: np.ndarray) -> Tuple[str, List[float]]:
        """The text, and how long the model took over each chunk."""
        stream = self._recognizer.create_stream()
        if self._code:
            stream.set_option("language", self._code)
        audio = np.concatenate([audio, np.zeros(int(AFTER * RATE), np.float32)])
        took = []
        for start in range(0, len(audio), self._chunk):
            before = time.perf_counter()
            stream.accept_waveform(RATE, audio[start : start + self._chunk])
            if start + self._chunk >= len(audio):
                stream.input_finished()
            while self._recognizer.is_ready(stream):
                self._recognizer.decode_stream(stream)
            took.append(time.perf_counter() - before)
        return self._recognizer.get_result(stream).strip(), took


@dataclass
class Score:
    wrong: float  # share of words
    work: float  # seconds of computing for each second of speech
    slowest: float  # seconds: the longest single wait


def measure(transcribe, clips: Sequence[Clip], language: str) -> Score:
    """`transcribe` returns the text and a list of times. `language` is a catalogue id."""
    transcribe(clips[0].audio)  # the first run is slow
    wrong = words = 0
    times: List[float] = []
    for clip in clips:
        text, took = transcribe(clip.audio)
        times += took
        errors = word_errors(clip.text, tidy(text, LANGUAGES[language]))
        wrong, words = wrong + errors[0], words + errors[1]
    heard = sum(len(clip.audio) for clip in clips) / RATE
    return Score(wrong / max(1, words), sum(times) / heard, max(times))


def verdict(live: Score, today: Score, chunk: int) -> str:
    if live.work > MOST_WORK or live.slowest > chunk / 1000:
        return "Too heavy: this computer could not keep up while staying usable."
    if live.wrong > today.wrong:
        return "It keeps up, but makes more mistakes than today's model."
    return "It keeps up, with no more mistakes than today's model."
