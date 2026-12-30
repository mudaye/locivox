"""
One small wrapper per speech runtime. Each turns up to 30 seconds of 16 kHz
mono audio into text.
"""

from __future__ import annotations

import importlib.util
import math
import re
import tempfile
import unicodedata
from pathlib import Path
from typing import Protocol, Sequence

import numpy as np

from src.dictation.catalog import LANGUAGES, MODELS, Language, ModelSpec
from src.dictation.hardware import Hardware
from src.dictation.latin import mostly_english

SAMPLE_RATE = 16000
LEAD_IN = 0.5  # seconds of silence
FULL_WINDOW = 1500  # Whisper's encoder window: 1500 steps cover 30 seconds


class Engine(Protocol):
    """`names` are words to listen for. Only the English models can use them so far."""

    def transcribe(
        self, audio: np.ndarray, language: Language, names: Sequence[str] = ()
    ) -> str: ...


def encoder_window(seconds: float) -> int:
    """
    Whisper encoder steps needed for a clip of this length.

    Whisper normally pads every clip to 30 seconds. Matching the window to the
    clip was about 3x faster on CPU with no loss of accuracy, provided there is
    some slack: https://github.com/ggml-org/whisper.cpp/issues/1855
    """
    return min(FULL_WINDOW, max(384, math.ceil(seconds / 30 * FULL_WINDOW) + 128))


def is_looping(text: str) -> bool:
    """Whisper sometimes gets stuck repeating a phrase. Four in a row is a loop."""
    words = text.lower().split()
    for size in range(1, 13):
        run = 1
        for i in range(size, len(words) - size + 1, size):
            run = run + 1 if words[i : i + size] == words[i - size : i] else 1
            if run >= 4:
                return True
    return False


class WhisperCppEngine:
    def __init__(self, folder: Path, threads: int):
        from pywhispercpp.model import Model

        self._model = Model(
            str(folder / "model.bin"),
            n_threads=threads,
            print_progress=False,
            print_realtime=False,
            print_timestamps=False,
            no_context=True,
            # By default whisper.cpp retries clips it is unsure about up to five
            # times. In testing that doubled the average wait, and made the worst
            # five times longer, without fewer mistakes. We retry only on a loop.
            temperature_inc=0.0,
            suppress_blank=True,
        )

    def _run(self, audio: np.ndarray, language: Language, window: int) -> str:
        segments = self._model.transcribe(audio, language=language.code, audio_ctx=window)
        return " ".join(s.text.strip() for s in segments).strip()

    def transcribe(self, audio: np.ndarray, language: Language, names: Sequence[str] = ()) -> str:
        window = encoder_window(len(audio) / SAMPLE_RATE)
        text = self._run(audio, language, window)
        if window < FULL_WINDOW and is_looping(text):
            text = self._run(audio, language, FULL_WINDOW)
        return text


def hints(names: Sequence[str]) -> str:
    """
    Names in the form sherpa-onnx wants. Each word of a full name counts by itself
    too. One name with a letter that the model does not know would disable them all.
    """
    found = {}
    for name in names:
        plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
        words = re.findall(r"[A-Za-z']+", plain)
        if words and all(c.isascii() or unicodedata.category(c)[0] in "LM" for c in name):
            for hint in (" ".join(words), *words):
                if len(hint) >= 3:
                    found[hint] = None
    return "/".join(found)


def _word_pieces(tokens: Path, target: Path) -> str:
    """Rebuild the vocabulary that sherpa-onnx needs to spell names, from the token list."""
    lines = tokens.read_text(encoding="utf-8").splitlines()
    pieces = [line.rsplit(" ", 1)[0] for line in lines]
    rows = (f"{p}\t{-max(0, i - 1)}\n" for i, p in enumerate(pieces) if p != "<blk>")
    target.write_text("".join(rows), encoding="utf-8")
    return str(target)


def without_silent_numbers(
    tokens: Sequence[str], times: Sequence[float], audio: np.ndarray, fallback: str = ""
) -> str:
    """
    The Sanskrit model often starts a piece of speech with a verse number, as printed
    texts do. It writes them during the silence before the first word, and a number that
    someone says never falls in silence. In 2,900 recordings, the sound around the invented
    ones reached 2% of the loudness of the speech at most, and around the spoken ones 28%
    at least.
    """
    if len(tokens) != len(times) or not any(c.isdigit() for t in tokens for c in t):
        return fallback or "".join(tokens).strip()
    step = SAMPLE_RATE // 25  # 0.04 seconds
    blocks = audio[: len(audio) // step * step].reshape(-1, step)
    loudness = np.sqrt((blocks**2).mean(axis=1))
    silent = 0.15 * np.percentile(loudness, 90) if len(loudness) else 0.0
    kept = []
    dropped = False
    for token, time in zip(tokens, times):
        at = int(time * 25)
        # The last digit of an invented number can touch the start of the first word.
        near = loudness[at : at + 1] if dropped else loudness[max(0, at - 3) : at + 4]
        dropped = token.strip().isdigit() and near.size > 0 and near.max() < silent
        if not dropped:
            kept.append(token)
    return " ".join("".join(kept).split())


class SherpaEngine:
    def __init__(self, folder: Path, threads: int, kind: str):
        import sherpa_onnx

        # When speech starts at the very first sample, the Marathi model missed the
        # first word of 6 in 20 clips. With silence before it, 4, and fewer other mistakes.
        self._lead_in = kind != "sherpa-whisper"
        self._takes_names = kind == "sherpa-transducer"
        self._invents_numbers = kind == "sherpa-ctc"
        if kind == "sherpa-ctc":
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_nemo_ctc(
                model=str(folder / "model.int8.onnx"),
                tokens=str(folder / "tokens.txt"),
                num_threads=threads,
            )
        elif kind == "sherpa-transducer":
            with tempfile.TemporaryDirectory() as temporary:
                tokens = folder / "tokens.txt"
                self._recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
                    encoder=str(folder / "encoder.int8.onnx"),
                    decoder=str(folder / "decoder.int8.onnx"),
                    joiner=str(folder / "joiner.int8.onnx"),
                    tokens=str(tokens),
                    num_threads=threads,
                    model_type="nemo_transducer",
                    # Needed for names. In testing they rose from 33 right to 41 of 43,
                    # and never appeared in 200 recordings that did not contain them.
                    decoding_method="modified_beam_search",
                    modeling_unit="bpe",
                    bpe_vocab=_word_pieces(tokens, Path(temporary) / "bpe.vocab"),
                    hotwords_score=1.5,
                )
        else:
            self._recognizer = sherpa_onnx.OfflineRecognizer.from_whisper(
                encoder=str(folder / "encoder.int8.onnx"),
                decoder=str(folder / "decoder.int8.onnx"),
                tokens=str(folder / "tokens.txt"),
                language="hi",
                num_threads=threads,
            )

    def transcribe(self, audio: np.ndarray, language: Language, names: Sequence[str] = ()) -> str:
        if self._lead_in:
            audio = np.concatenate([np.zeros(int(LEAD_IN * SAMPLE_RATE), np.float32), audio])
        listen_for = hints(names) if self._takes_names else ""
        if listen_for:
            stream = self._recognizer.create_stream(hotwords=listen_for)
        else:
            stream = self._recognizer.create_stream()
        # Only Whisper reads this. The default of 6 tokens a second cuts off fast speech.
        stream.set_option("max_tokens_per_second", "15")
        stream.accept_waveform(SAMPLE_RATE, audio)
        self._recognizer.decode_stream(stream)
        result = stream.result
        if self._invents_numbers:
            text = result.text.strip()
            return without_silent_numbers(result.tokens, result.timestamps, audio, text)
        return result.text.strip()


class FasterWhisperEngine:
    """Used on NVIDIA GPUs, where Whisper's 30-second padding costs little."""

    def __init__(self, folder: Path):
        from faster_whisper import WhisperModel

        self._model = WhisperModel(str(folder), device="cuda", compute_type="float16")

    def transcribe(self, audio: np.ndarray, language: Language, names: Sequence[str] = ()) -> str:
        segments, _ = self._model.transcribe(audio, language=language.code, beam_size=5)
        return " ".join(s.text.strip() for s in segments).strip()


class FlexEngine:
    """
    Indic-Transcribe Flex, through the inference script shipped with the model.
    That script is third-party code. It only runs after the user has installed
    Flex themselves, which means accepting its terms.
    """

    def __init__(self, folder: Path):
        spec = importlib.util.spec_from_file_location(
            "locivox_flex_inference", folder / "inference_openvino.py"
        )
        if spec is None or spec.loader is None:
            raise RuntimeError("Flex is installed without its inference script")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self._model = module.IndicTranscribeOV(str(folder / "flex"), device="CPU")

    def transcribe(self, audio: np.ndarray, language: Language, names: Sequence[str] = ()) -> str:
        result = self._model.transcribe(audio, lang=language.code, mode=language.flex_mode)
        return str(result["text"]).strip()


class PairEngine:
    """
    A model for an Indian language, and an English one that takes over when the first shows
    that the speech was mostly English. Both run on the same audio, so that costs time,
    but on English speech it cut the mistakes from 51% of words to 15%.
    """

    def __init__(self, native: Engine, english: Engine):
        self._native, self.english = native, english

    def transcribe(self, audio: np.ndarray, language: Language, names: Sequence[str] = ()) -> str:
        text = self._native.transcribe(audio, language, names)
        if mostly_english(text, language.code):
            return self.english.transcribe(audio, LANGUAGES["english"], names)
        return text


def create(spec: ModelSpec, folder: Path, hardware: Hardware) -> Engine:
    """`folder` is what ModelStore.install returned."""
    if spec.engine == "pair":
        return PairEngine(*(create(MODELS[p], folder / p, hardware) for p in spec.parts))
    if spec.engine == "whisper-cpp":
        return WhisperCppEngine(folder, hardware.threads)
    if spec.engine in ("sherpa-ctc", "sherpa-transducer", "sherpa-whisper"):
        return SherpaEngine(folder, hardware.threads, spec.engine)
    if spec.engine == "faster-whisper":
        return FasterWhisperEngine(folder)
    if spec.engine == "flex":
        return FlexEngine(folder)
    raise ValueError(f"Unknown engine: {spec.engine}")
