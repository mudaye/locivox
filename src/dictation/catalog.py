"""
The speech models Locivox can dictate with, and the ladder for each language.

A ladder is ordered from the lightest model to the one published results suggest
is most accurate *for that language*. That is not the same as ordering by size:
general Whisper models do badly on Marathi at any size, so they are not on its
ladder at all.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

HF = "https://huggingface.co"
WHISPER_CPP = f"{HF}/ggerganov/whisper.cpp/resolve/main"
PARAKEET_SMALL = (  # pinned, because this copy of NVIDIA's model is an individual's
    f"{HF}/punitd/sherpa-onnx-nemo-parakeet_tdt_transducer_110m-en-36000-int8/resolve/"
    "66a4fa70643dc7ce25c9b38b2f87e1b35ddad33d"
)
PARAKEET = f"{HF}/csukuangfj/sherpa-onnx-nemo-parakeet-tdt-0.6b-v2-int8/resolve/main"
INDIC = f"{HF}/NiranjanYadavIN/indicconformer-sherpa-onnx/resolve/main"
FLEX_REPO = "omkar9896/indic-transcribe-openvino-int8"
FLEX_PAGE = f"{HF}/{FLEX_REPO}"


@dataclass(frozen=True)
class ModelSpec:
    id: str
    name: str
    # whisper-cpp | sherpa-ctc | sherpa-transducer | sherpa-whisper | faster-whisper | flex
    # | pair
    engine: str
    download_mb: int
    ram_mb: int  # rough memory needed while running
    files: Tuple[Tuple[str, str], ...] = ()  # (local file name, URL)
    needs_gpu: bool = False
    # Needs an account and accepted terms, so it is never downloaded automatically.
    gated: bool = False
    # For a pair: the models for the Indian language, and for speech that is mostly English.
    parts: Tuple[str, ...] = ()


@dataclass(frozen=True)
class Language:
    id: str
    name: str
    ladder: Tuple[str, ...]
    code: str  # language code given to the model
    flex_mode: str = "native"  # script that Flex writes: native | mixed | romanized
    latin: bool = False  # turn what the model writes into Latin letters
    script: str = "Devanagari"  # what it is written in otherwise


def _indic(code: str, name: str) -> ModelSpec:
    return ModelSpec(
        id=f"indic-{code}",
        name=f"IndicConformer {name}",
        engine="sherpa-ctc",
        download_mb=190,
        ram_mb=700,
        files=(
            ("model.int8.onnx", f"{INDIC}/{code}/model.int8.onnx"),
            ("tokens.txt", f"{INDIC}/tokens.txt"),
        ),
    )


def _with_english(code: str, name: str) -> ModelSpec:
    return ModelSpec(
        id=f"indic-{code}-english",
        name=f"IndicConformer {name} with Parakeet small",
        engine="pair",
        download_mb=190 + 137,
        ram_mb=700 + 500,
        parts=(f"indic-{code}", "parakeet-small"),
    )


def _hinglish(size: str, download_mb: int, ram_mb: int) -> ModelSpec:
    folder = f"{INDIC}/hi-hinglish-{size}"
    names = ("encoder.int8.onnx", "decoder.int8.onnx", "tokens.txt")
    return ModelSpec(
        id=f"hinglish-{size}",
        name=f"Hinglish {size.capitalize()}",
        engine="sherpa-whisper",
        download_mb=download_mb,
        ram_mb=ram_mb,
        files=tuple((n, f"{folder}/{n}") for n in names),
    )


def _whisper(id: str, name: str, file: str, download_mb: int, ram_mb: int) -> ModelSpec:
    return ModelSpec(
        id=id,
        name=name,
        engine="whisper-cpp",
        download_mb=download_mb,
        ram_mb=ram_mb,
        files=(("model.bin", f"{WHISPER_CPP}/{file}"),),
    )


def _parakeet(id: str, name: str, folder: str, download_mb: int, ram_mb: int) -> ModelSpec:
    names = ("encoder.int8.onnx", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
    return ModelSpec(
        id=id,
        name=name,
        engine="sherpa-transducer",
        download_mb=download_mb,
        ram_mb=ram_mb,
        files=tuple((n, f"{folder}/{n}") for n in names),
    )


MODELS: Dict[str, ModelSpec] = {
    m.id: m
    for m in (
        # These replace Whisper base and small, which on Indian English were slower
        # and made about twice as many mistakes. DICTATION.md has the figures.
        _parakeet("parakeet-small", "Parakeet small", PARAKEET_SMALL, 137, 500),
        _parakeet("parakeet", "Parakeet", PARAKEET, 662, 1500),
        _whisper("whisper-turbo", "Whisper turbo", "ggml-large-v3-turbo-q5_0.bin", 574, 1600),
        ModelSpec(
            id="whisper-turbo-gpu",
            name="Whisper turbo on GPU",
            engine="faster-whisper",
            download_mb=1620,
            ram_mb=2500,
            needs_gpu=True,
        ),
        _indic("hi", "Hindi"),
        _indic("mr", "Marathi"),
        _indic("gu", "Gujarati"),
        _indic("kn", "Kannada"),
        _indic("ta", "Tamil"),
        _indic("bn", "Bengali"),
        _with_english("hi", "Hindi"),
        _with_english("mr", "Marathi"),
        _with_english("gu", "Gujarati"),
        _with_english("kn", "Kannada"),
        _with_english("ta", "Tamil"),
        _with_english("bn", "Bengali"),
        _hinglish("apex", 1000, 2200),
        ModelSpec(
            id="flex",
            name="Indic-Transcribe Flex",
            engine="flex",
            download_mb=1200,
            ram_mb=3000,
            gated=True,
        ),
    )
}


def _with_own_script(id: str, name: str, code: str) -> Tuple[Language, Language]:
    """A language in its own script, and in Latin letters."""
    script = f"{name} script"
    return (
        Language(id, name, (f"indic-{code}",), code, script=script),
        Language(f"{id}-latin", name, (f"indic-{code}-english",), code, latin=True, script=script),
    )


LANGUAGES: Dict[str, Language] = {
    lang.id: lang
    for lang in (
        Language(
            "english",
            "Indian English",
            ("parakeet-small", "parakeet", "whisper-turbo", "whisper-turbo-gpu"),
            "en",
        ),
        Language("hindi", "Hindi", ("indic-hi", "flex"), "hi"),
        Language("marathi", "Marathi", ("indic-mr", "flex"), "mr"),
        Language(
            "hinglish",
            "Hinglish",
            ("indic-hi-english", "hinglish-apex", "flex"),
            "hi",
            "romanized",
            latin=True,
        ),
        Language(
            "minglish",
            "Minglish",
            ("indic-mr-english", "flex"),
            "mr",
            "romanized",
            latin=True,
        ),
        # Hindi and Marathi in Latin letters, and mixed speech with Devanagari in it.
        Language("hindi-latin", "Hindi", ("indic-hi", "flex"), "hi", "romanized", latin=True),
        Language("marathi-latin", "Marathi", ("indic-mr", "flex"), "mr", "romanized", latin=True),
        Language(
            "hinglish-devanagari", "Hinglish (Devanagari)", ("indic-hi", "flex"), "hi", "mixed"
        ),
        Language(
            "minglish-devanagari", "Minglish (Devanagari)", ("indic-mr", "flex"), "mr", "mixed"
        ),
        # These have no separate entry for speech mixed with English: they always allow for it.
        *_with_own_script("gujarati", "Gujarati", "gu"),
        *_with_own_script("kannada", "Kannada", "kn"),
        *_with_own_script("tamil", "Tamil", "ta"),
        *_with_own_script("bengali", "Bengali", "bn"),
    )
}


PIPER = f"{HF}/rhasspy/piper-voices/resolve/b35e8d70c72a6e090b48d2886a80bce91d8a9593"


def _voice(code: str, country: str, name: str) -> ModelSpec:
    source = f"{PIPER}/{code}/{code}_{country}/google/medium/{code}_{country}-google-medium"
    return ModelSpec(
        id=f"voice-{code}",
        name=f"the {name} voice",
        engine="voice",
        download_mb=77,
        ram_mb=300,
        files=(("model.onnx", f"{source}.onnx"), ("voice.json", f"{source}.onnx.json")),
    )


# Languages with phrases to practise, and the voices that say them.
PRACTISED = ("bengali", "marathi", "tamil")
VOICES: Dict[str, ModelSpec] = {
    "bn": _voice("bn", "BD", "Bengali"),
    "mr": _voice("mr", "IN", "Marathi"),
    "ta": _voice("ta", "IN", "Tamil"),
}
# Each voice learned from many people. These two were understood best when the speech model of
# their language listened to all of them. The Bengali ones are from India.
SPEAKERS = {"bn": (14, 15), "mr": (6, 8), "ta": (15, 27)}


def ladder(language: str) -> List[ModelSpec]:
    return [MODELS[m] for m in LANGUAGES[language].ladder]


# What the person picks from. The variants are reached through `script`.
SPOKEN = (
    "english",
    "hindi",
    "marathi",
    "hinglish",
    "minglish",
    "gujarati",
    "kannada",
    "tamil",
    "bengali",
)


def resolve(language: str, script: str = "latin") -> str:
    """
    The language to transcribe as. `script` is "latin", or "devanagari" for the language's
    own script, whichever that is.
    """
    variant = f"{language}-{script}"
    return variant if variant in LANGUAGES else language
