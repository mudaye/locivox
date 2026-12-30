"""Where dictation keeps its files, and what the person can change."""

from __future__ import annotations

import os
import sys
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path

import yaml
from platformdirs import user_config_dir, user_data_dir

from src.dictation.audio import WAYS
from src.dictation.catalog import SPOKEN


def config_dir() -> Path:
    return Path(os.environ.get("LOCIVOX_HOME") or user_config_dir("locivox", False))


def data_dir() -> Path:
    return Path(os.environ.get("LOCIVOX_HOME") or user_data_dir("locivox", False))


def _default_hotkey() -> str:
    # Modifiers only, so holding the keys never types anything into the open app.
    return "<ctrl>+<cmd>" if sys.platform == "win32" else "<ctrl>+<alt>"


@dataclass
class Settings:
    language: str = "english"
    script: str = "latin"  # for all but English: latin | devanagari, which here means its own script
    hotkey: str = field(default_factory=_default_hotkey)
    mode: str = "hold"  # hold | toggle
    paste_keys: str = "ctrl+v"  # ctrl+v | ctrl+shift+v | shift+insert
    time_limit: float = 2.0  # seconds to wait after a 10-second sentence
    auto_upgrade: bool = True
    max_download_mb: int = 700  # larger models are offered, never fetched unasked
    save_clips: bool = False  # keep corrected dictations to judge upgrades
    keep_recordings: int = 10  # the last few, in memory, to look into a mistake
    microphone: str = ""  # part of a device name; empty means the system default
    microphone_stays_on: bool = False  # so that words spoken with the key press are kept
    microphone_way: str = ""  # how to open it, chosen by the microphone test
    microphone_fade: float = 0.0  # seconds before it can be heard, from the same test
    microphone_advice: bool = True  # suggest, once, to keep it on if first words are cut
    voice_commands: bool = False  # "switch to Tamil" changes the language instead of being typed
    paste_sooner: bool = False  # experiment: read speech during pauses, before the keys are up
    live_words: bool = False  # experiment: show the words while they are spoken
    paste_phrases: bool = False  # experiment: paste while speaking. Needs mode "toggle"
    type_phrases: bool = True  # with paste_phrases, on Windows: key presses, not the clipboard
    send_after: float = 0.0  # experiment: seconds of silence before Enter. Needs paste_phrases
    words_at_cursor: bool = False  # experiment: show only words not pasted yet, at the cursor
    models_dir: str = field(default_factory=lambda: str(data_dir() / "models"))

    def __post_init__(self) -> None:
        choices = {
            "language": SPOKEN,
            "script": ("latin", "devanagari"),
            "mode": ("hold", "toggle"),
            "microphone_way": WAYS,
            "paste_keys": ("ctrl+v", "ctrl+shift+v", "shift+insert"),
        }
        for name, allowed in choices.items():
            if getattr(self, name) not in allowed:
                raise ValueError(f"{name} must be one of: {', '.join(allowed)}")
        if self.time_limit <= 0:
            raise ValueError("time_limit must be above zero")
        if not 1 <= self.keep_recordings <= 50:
            raise ValueError("keep_recordings must be from 1 to 50")

    @staticmethod
    def file() -> Path:
        return config_dir() / "dictation.yaml"

    @classmethod
    def load(cls) -> "Settings":
        try:
            saved = yaml.safe_load(cls.file().read_text(encoding="utf-8")) or {}
        except FileNotFoundError:
            return cls()
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in saved.items() if k in known})

    def save(self) -> None:
        self.file().parent.mkdir(parents=True, exist_ok=True)
        text = yaml.safe_dump(asdict(self), sort_keys=False, allow_unicode=True)
        self.file().write_text(text, encoding="utf-8")

    def change(self, name: str, value: str) -> "Settings":
        """A copy with one setting changed, converted from what was typed."""
        values = asdict(self)
        if name not in values:
            raise ValueError(f"Unknown setting: {name}. Choose from: {', '.join(values)}")
        kind = type(values[name])
        if kind is bool:
            if value.lower() not in ("true", "false", "yes", "no", "on", "off"):
                raise ValueError(f"{name} must be on or off")
            values[name] = value.lower() in ("true", "yes", "on")
        else:
            values[name] = kind(value)
        return Settings(**values)


def vocabulary_file() -> Path:
    return config_dir() / "dictation-vocabulary.txt"


def names_file() -> Path:
    return config_dir() / "my-names.txt"


def clips_dir() -> Path:
    return data_dir() / "clips"


def ladder_file() -> Path:
    return data_dir() / "ladder.json"


def pid_file() -> Path:
    return data_dir() / "dictation.pid"


def log_file() -> Path:
    return data_dir() / "dictation.log"
