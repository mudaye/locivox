"""The tray icon and hotkey, joined to the dictation engine."""

from __future__ import annotations

import json
import logging
import logging.handlers
import os
import queue
import signal
import subprocess
import sys
import threading
from typing import Callable, Optional

import psutil

from src.dictation import hardware, settings as paths
from src.dictation.audio import Microphone
from src.dictation.catalog import LANGUAGES, SPOKEN, ModelSpec, resolve
from src.dictation.clips import ClipStore
from src.dictation.dictation import Dictation
from src.dictation.keyboard import Hotkey, Paster, on_wayland
from src.dictation.ladder import Ladder
from src.dictation.settings import Settings
from src.dictation.store import ModelStore
from src.dictation.text import Vocabulary
from src.dictation.tuner import Tuner

logger = logging.getLogger("locivox.dictation.app")

IDLE = 90  # seconds without dictation before testing a new model
CHECK_EVERY = 30
COLOURS = {
    "ready": "#2f7d5b",
    "recording": "#d13438",
    "working": "#c98a00",
    "downloading": "#3a6ea5",
    "error": "#7a7a7a",
}


def build_ladder(settings: Settings, store: ModelStore) -> Ladder:
    return Ladder(
        paths.ladder_file(),
        hardware.detect(),
        settings.time_limit,
        settings.max_download_mb,
        store.installed,
    )


def running_pid() -> Optional[int]:
    """The process id of a running Locivox dictation, if there is one."""
    try:
        saved = json.loads(paths.pid_file().read_text(encoding="utf-8"))
        # Ids are reused, so the start time has to match as well.
        if abs(psutil.Process(saved["pid"]).create_time() - saved["started"]) < 1:
            return int(saved["pid"])
    except (OSError, ValueError, KeyError, TypeError, psutil.Error):
        pass
    return None


class App:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.store = ModelStore(settings.models_dir)
        self.ladder = build_ladder(settings, self.store)
        self.clips = ClipStore(paths.clips_dir())
        self.vocabulary = Vocabulary(paths.vocabulary_file())
        self.paster = Paster(settings.paste_keys)
        self.hotkey: Optional[Hotkey] = None
        self.icon = None
        self.state = "downloading"
        self.dictation = Dictation(
            self.ladder,
            self.store,
            self.vocabulary,
            Microphone(settings.microphone),
            self._deliver,
            self._notify,
            self._show_state,
        )
        self.tuner = Tuner(self.ladder, self.store, self.clips, lambda: self.dictation.busy)
        self._closing = threading.Event()
        self._controls: "queue.Queue[Callable[[], None]]" = queue.Queue()

    @property
    def language(self) -> str:
        return resolve(self.settings.language, self.settings.script)

    # -- running ---------------------------------------------------------------

    def run(self) -> None:
        paths.pid_file().parent.mkdir(parents=True, exist_ok=True)
        me = {"pid": os.getpid(), "started": psutil.Process().create_time()}
        paths.pid_file().write_text(json.dumps(me), encoding="utf-8")
        threading.Thread(target=self._control, name="controls", daemon=True).start()
        self._listen()
        self.dictation.prepare(self.language)
        if self.settings.auto_upgrade:
            threading.Thread(target=self._upgrade_loop, name="upgrades", daemon=True).start()
        try:
            self._run_tray()
        finally:
            self._closing.set()
            if self.hotkey:
                self.hotkey.stop()
            self.dictation.close()
            paths.pid_file().unlink(missing_ok=True)

    def _control(self) -> None:
        """
        Opening a microphone can take a quarter of a second. Windows stops calling
        a keyboard hook that is that slow, so the hook only leaves a note here.
        """
        while True:
            action = self._controls.get()
            try:
                action()
            except Exception:
                logger.exception("A hotkey action failed")

    def _listen(self) -> None:
        if hasattr(signal, "SIGUSR2"):
            signal.signal(signal.SIGUSR2, lambda *_: self._controls.put(self.toggle))
        if on_wayland():
            logger.info("Wayland hides global hotkeys from apps. Bind 'locivox-dictate toggle'.")
            return
        self.hotkey = Hotkey(
            self.settings.hotkey,
            self.settings.mode,
            lambda: self._controls.put(lambda: self.dictation.start(self.language)),
            lambda: self._controls.put(self.dictation.stop),
            lambda: self._controls.put(self.dictation.cancel),
        )
        self.hotkey.start()

    def toggle(self) -> None:
        if self.state == "recording":
            self.dictation.stop()
        else:
            self.dictation.start(self.language)

    def _deliver(self, text: str) -> bool:
        if self.hotkey:
            self.hotkey.wait_until_released()
        # The space keeps the next dictation from running into this one.
        return self.paster.paste(text + " ")

    # -- upgrades --------------------------------------------------------------

    def _upgrade_loop(self) -> None:
        while not self._closing.wait(CHECK_EVERY):
            idle = self.dictation.clock() - self.dictation.last_used
            if idle < IDLE or self.dictation.busy:
                continue
            if not hardware.plugged_in() or hardware.cpu_busy():
                continue
            language = self.language
            try:
                better = self.tuner.run_once(language, self.dictation.recent.get(language, ()))
            except Exception:
                logger.exception("Testing a new model failed")
                continue
            if better is not None:
                self._notify(f"Upgraded {LANGUAGES[language].name} to {better.name}.")
                self.dictation.prepare(language)
                self._refresh()

    # -- tray ------------------------------------------------------------------

    def _run_tray(self) -> None:
        import pystray

        self.icon = pystray.Icon(
            "locivox", self._picture(), "Locivox", pystray.Menu(lambda: self._menu(pystray))
        )
        self.icon.run()

    def _menu(self, pystray):
        item, menu = pystray.MenuItem, pystray.Menu

        def language(choice: str):
            return item(
                LANGUAGES[choice].name,
                lambda: self._change(language=choice),
                checked=lambda _: self.settings.language == choice,
                radio=True,
            )

        how = "Hold" if self.settings.mode == "hold" else "Press"
        yield item(f"{how} {readable(self.settings.hotkey)} to dictate", None, enabled=False)
        yield item(f"Model: {self.ladder.current(self.language).name}", None, enabled=False)
        yield menu.SEPARATOR
        for choice in SPOKEN:
            yield language(choice)
        yield item(
            "Write Hindi and Marathi words in Devanagari",
            lambda: self._change(
                script="latin" if self.settings.script == "devanagari" else "devanagari"
            ),
            checked=lambda _: self.settings.script == "devanagari",
            visible=self.settings.language in ("hinglish", "minglish"),
        )
        yield menu.SEPARATOR
        yield item("Fix the last dictation...", self._fix, enabled=self.dictation.last is not None)
        for spec in self.ladder.needs_install(self.language):
            yield item(f"How to add {spec.name}", self._explain(spec))
        yield item("Quit", lambda: self.icon.stop())

    def _explain(self, spec: ModelSpec):
        return lambda: self._notify(
            f"Run: locivox-dictate install {spec.id} ({spec.download_mb} MB)"
        )

    def _change(self, **values: str) -> None:
        for name, value in values.items():
            self.settings = self.settings.change(name, value)
        self.settings.save()
        self.dictation.prepare(self.language)
        self._refresh()

    def _refresh(self) -> None:
        if self.icon is not None:
            self.icon.update_menu()

    def _picture(self):
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((2, 2, 62, 62), fill=COLOURS[self.state])
        draw.rounded_rectangle((25, 13, 39, 38), 7, fill="white")
        draw.arc((19, 22, 45, 46), 0, 180, fill="white", width=4)
        draw.line((32, 46, 32, 53), fill="white", width=4)
        return image

    def _show_state(self, state: str) -> None:
        self.state = state
        if self.icon is not None:
            self.icon.icon = self._picture()
            self.icon.title = f"Locivox: {state}"
            if state == "ready":
                self._refresh()

    def _notify(self, message: str) -> None:
        logger.info("%s", message)
        if self.icon is not None and self.icon.HAS_NOTIFICATION:
            try:
                self.icon.notify(message, "Locivox")
            except Exception:
                logger.exception("Could not show a notification")

    # -- corrections -----------------------------------------------------------

    def _fix(self) -> None:
        threading.Thread(target=self._fix_last, name="fix", daemon=True).start()

    def _fix_last(self) -> None:
        last = self.dictation.last
        if last is None:
            return
        # A separate process, because the tray and the window each need a main thread.
        window = subprocess.run(
            [sys.executable, "-m", "src.dictation.fix_window"],
            input=json.dumps({"text": last.text, "can_save": self.settings.save_clips}),
            capture_output=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
        if window.returncode != 0:
            logger.error("The correction window failed: %s", window.stderr[-500:])
            self._notify("The correction window could not be opened.")
            return
        if not window.stdout.strip():
            return  # closed without saving
        answer = json.loads(window.stdout)
        for wrong, right in answer["learn"]:
            self.vocabulary.add(wrong, right)
        if self.settings.save_clips and len(last.audio) <= 25 * 16000:
            self.clips.add(last.language, last.audio, answer["text"])
        if answer["learn"]:
            self._notify(f"Learned {len(answer['learn'])} correction(s).")


def readable(hotkey: str) -> str:
    names = {"cmd": "Win" if sys.platform == "win32" else "Cmd"}
    keys = (k.strip("<>") for k in hotkey.split("+"))
    return "+".join(names.get(k, k.capitalize()) for k in keys)


def start_logging() -> None:
    paths.log_file().parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        paths.log_file(), maxBytes=1_000_000, backupCount=1, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("locivox.dictation")
    root.setLevel(logging.INFO)
    root.addHandler(handler)
