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
import time
from collections import deque
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional

import numpy as np
import psutil

from src.dictation import hardware, microphone_test, settings as paths
from src.dictation.audio import RATE, Microphone, save_wav
from src.dictation.catalog import (
    FIRST,
    LANGUAGES,
    PRACTISED,
    SPOKEN,
    ModelSpec,
    has_scripts,
    label,
    resolve,
)
from src.dictation.commands import (
    HELP,
    available,
    describe_language,
    looks_like_one,
    understand,
)
from src.dictation.clips import ClipStore
from src.dictation.dictation import Dictation
from src.dictation.keyboard import Hotkey, Paster, on_wayland
from src.dictation.ladder import Ladder
from src.dictation.overlay import Overlay
from src.dictation.recordings import Recording
from src.dictation.settings import Settings
from src.dictation.store import ModelStore
from src.dictation.text import Vocabulary
from src.dictation.tuner import Tuner
from src.dictation.version import version

logger = logging.getLogger("locivox.dictation.app")

SILENCES = (0, 2, 3, 5, 8)  # seconds before Enter is pressed, to choose from
KEEP = (1, 3, 5, 10, 20)  # recordings to keep, to choose from
IDLE = 90  # seconds without dictation before testing a new model
CHECK_EVERY = 30
STUCK_AFTER = 15.0  # seconds; nothing the hotkey starts should take this long
EARLY_STARTS = 3  # recordings that began mid-speech, before suggesting a setting
RESTART = 75  # exit code that asks start-dictation.bat to start Locivox again
COLOURS = {
    "ready": "#2f7d5b",
    "opening": "#c98a00",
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
        self.vocabulary = Vocabulary(paths.vocabulary_file(), paths.names_file())
        self.paster = Paster(settings.paste_keys)
        self.hotkey: Optional[Hotkey] = None
        self.icon = None
        self.state = "downloading"
        self.version = version()
        self.overlay = Overlay()
        self._percent = -1
        self._pasted = ""  # shown once the dictation is done
        self._answer = ""  # to a spoken instruction, shown once it has been carried out
        self._undo: Optional[Dict[str, str]] = None  # what the command just said changed, if any
        self._command = ""  # its words, in case they were meant to be typed
        self._hint = ""  # shown once after typing, in place of the typed text
        self._unsure: List[str] = []  # what each model heard, when it was no command
        # The last short dictations that were typed, for reporting a command that failed.
        # Only ever held in memory.
        self._heard: Deque[str] = deque(maxlen=10)
        self._greeted = False
        self._practice: Dict[str, subprocess.Popen] = {}  # a practice window for each language
        self.dictation = Dictation(
            self.ladder,
            self.store,
            self.vocabulary,
            self._microphone(),
            self._deliver,
            self._notify,
            self._show_state,
            on_level=self.overlay.level,
            on_download=self._show_download,
        )
        self.dictation.recordings.keep(settings.keep_recordings)
        self._set_fade()
        self._set_voice_commands()
        self._set_experiments()
        self.tuner = Tuner(self.ladder, self.store, self.clips, lambda: self.dictation.busy)
        self._closing = threading.Event()
        self._controls: "queue.Queue[Callable[[], None]]" = queue.Queue()

    @property
    def language(self) -> str:
        return resolve(self.settings.language, self.settings.script)

    # -- running ---------------------------------------------------------------

    def run(self) -> None:
        logger.info("Locivox dictation, version %s", self.version)
        paths.pid_file().parent.mkdir(parents=True, exist_ok=True)
        me = {"pid": os.getpid(), "started": psutil.Process().create_time()}
        paths.pid_file().write_text(json.dumps(me), encoding="utf-8")
        threading.Thread(target=self._control, name="controls", daemon=True).start()
        self.overlay.open()
        self._say("Getting ready...", COLOURS["downloading"])
        self._controls.put(self.dictation.ready_microphone)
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
            self.overlay.close()
            paths.pid_file().unlink(missing_ok=True)

    def _control(self) -> None:
        """
        Opening a microphone can take a quarter of a second. Windows stops calling
        a keyboard hook that is that slow, so the hook only leaves a note here.
        """
        while True:
            action = self._controls.get()
            watchdog = threading.Timer(STUCK_AFTER, self._restart)
            watchdog.daemon = True
            watchdog.start()
            try:
                action()
            except Exception:
                logger.exception("A hotkey action failed")
            finally:
                watchdog.cancel()

    def _restart(self) -> None:
        """
        The audio system can hang for good when a microphone is changed or removed.
        Nothing in this process can undo that, so a new process has to take over.
        """
        logger.error("The microphone is stuck")
        if not os.environ.get("LOCIVOX_CAN_RESTART"):
            self._notify("The microphone is stuck. Please quit Locivox and start it again.")
            return
        self._say("The microphone is stuck. Restarting Locivox...", COLOURS["error"])
        self._closing.wait(2)  # long enough to read
        paths.pid_file().unlink(missing_ok=True)
        os._exit(RESTART)

    def _listen(self) -> None:
        if hasattr(signal, "SIGUSR2"):
            signal.signal(signal.SIGUSR2, lambda *_: self._controls.put(self.toggle))
        if on_wayland():
            logger.info("Wayland hides global hotkeys from apps. Bind 'locivox-dictate toggle'.")
            return
        self.hotkey = Hotkey(
            self.settings.hotkey,
            self.settings.mode,
            lambda: self._controls.put(self._start),
            lambda: self._controls.put(self._stop),
            lambda: self._controls.put(self.dictation.cancel),
        )
        self.hotkey.start()

    def _start(self) -> None:
        self.hotkey.keep_start_menu_closed()
        self.dictation.start(self.language)

    def _stop(self) -> None:
        if self.settings.mode == "toggle":
            self.hotkey.keep_start_menu_closed()  # the keys were pressed a second time
        self.dictation.stop()

    def toggle(self) -> None:
        if self.dictation.recording:
            self.dictation.stop()
        else:
            self.dictation.start(self.language)

    def _deliver(self, text: str) -> bool:
        if self.hotkey:
            self.hotkey.wait_until_released()
        # The space keeps the next dictation from running into this one.
        pasted = self.paster.paste(text + " ")
        self._pasted = text if pasted else ""
        self._undo = None  # "undo" is ordinary text again
        self._remember(text)
        if not self._hint:
            self._hint = self._microphone_advice()
        return pasted

    def _microphone_advice(self) -> str:
        """Turning it on stays the person's choice, so this only says that they can."""
        settings = self.settings
        if settings.microphone_stays_on or not settings.microphone_advice:
            return ""
        if self.dictation.early_starts < EARLY_STARTS:
            return ""
        self.settings = settings.change("microphone_advice", "off")
        self.settings.save()
        return 'First words missing? Tick "Keep the microphone on" in the Locivox tray menu.'

    # -- spoken instructions ---------------------------------------------------

    def _obey(self, heard: str) -> bool:
        """Carry out an instruction. False if this was ordinary speech, to be typed."""
        heard = self.vocabulary.apply(heard)
        command = understand(heard, self.settings, self._undo is not None)
        if command is None:
            self._unsure.append(heard)
            return False
        self._unsure = []
        logger.info("Voice command: %s %s", command.kind, command.changes)
        if command.kind == "type":
            changes, words = self._undo or {}, self._command
            if changes:
                self._change(**changes)
            self._deliver(words)
            self.dictation.prepare(self.language)
            return True
        if command.kind != "undo":
            self._command = heard
        if command.kind == "settings":
            self._undo = self._undo or {}
            self._answer = self.summary
        elif command.kind == "missing":
            self._undo = self._undo or {}
            self._answer = f"{command.language} is not available. You can use: {available()}."
        elif command.kind == "help":
            self._undo = self._undo or {}
            self._answer = HELP
        else:
            changes = (self._undo or {}) if command.kind == "undo" else command.changes
            before = {name: _typed(getattr(self.settings, name)) for name in changes}
            changes = {name: value for name, value in changes.items() if value != before[name]}
            self._answer = (
                self._describe(changes or before, already=not changes)
                if command.changes or changes
                else "There is nothing to undo."
            )
            undone = command.kind == "undo"
            self._undo = None if undone else {name: before[name] for name in changes}
            if self._undo and "voice_commands" not in changes:
                self._answer += ' Say "undo" to go back.'
            if changes:
                self._say("One moment...", COLOURS["working"])
                self._change(**changes)
                return True
        self.dictation.prepare(self.language)  # which shows the answer
        return True

    def _remember(self, typed: str) -> None:
        """Keep what was heard, and say so if it may have been a command."""
        heard, self._unsure = self._unsure, []
        self._hint = ""
        if not heard or len(typed.split()) > 10:
            return
        versions = list(dict.fromkeys([*heard, typed]))
        self._heard.append(" | ".join(versions))
        likely = next((text for text in versions if looks_like_one(text)), None)
        if likely:
            self._hint = (
                f'Typed. If that was a command, I heard: "{shorten(likely)}" '
                "The tray menu can copy this."
            )

    def _copy_heard(self) -> None:
        import pyperclip

        try:
            pyperclip.copy("\n".join(self._heard))
        except pyperclip.PyperclipException as e:
            self._notify(f"Could not copy: {e}")
            return
        self._notify(f"Copied the last {len(self._heard)} short dictations, as they were heard.")

    def _describe(self, changes: Dict[str, str], already: bool) -> str:
        now = "Already" if already else "Now"
        after = self.settings
        for name, value in changes.items():
            after = after.change(name, value)
        if "voice_commands" in changes:
            return "Voice commands are off. The tray menu turns them on again."
        if "language" in changes and after.language == "english":
            # The two sound alike, and the model nearly always writes "English".
            return f'{now}: Indian English. For Hinglish, say "switch to Hindi and English".'
        if "script" in changes and after.language == "english":
            letters = "Latin letters" if after.script == "latin" else "their own scripts"
            return f"The Indian languages are {now.lower()} written in {letters}."
        if "language" in changes or "script" in changes:
            return f"{now}: {describe_language(after)}."
        if "mode" in changes:
            return f"{now}: {'hold' if after.mode == 'hold' else 'press'} the keys to dictate."
        return f"{now}: the microphone {_microphone(after)}."

    @property
    def summary(self) -> str:
        return (
            f"{describe_language(self.settings)}. {self.how_to} to dictate. "
            f"The microphone {_microphone(self.settings)}. "
            f"Model: {self.ladder.current(self.language).name}."
        )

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

        def practice(choice: str):
            return item(f"{LANGUAGES[choice].name}...", lambda: self._practise(choice))

        def sending(seconds: float):
            return item(
                f"After {seconds:g} seconds" if seconds else "Off",
                lambda: self._send_after(seconds),
                checked=lambda _: seconds
                == (self.settings.send_after if self.dictation.paste_phrase else 0),
                radio=True,
            )

        def language(choice: str):
            return item(
                label(choice),
                lambda: self._change(language=choice),
                checked=lambda _: self.settings.language == choice,
                radio=True,
            )

        def mode(choice: str, name: str):
            return item(
                name,
                lambda: self._change(mode=choice),
                checked=lambda _: self.settings.mode == choice,
                radio=True,
            )

        def recent(recording: Recording):
            return item(
                in_menu(describe(recording)),
                menu(
                    item("See what Locivox wrote...", lambda: self._show_written(recording)),
                    item("Save and play", lambda: self._save_recording(recording)),
                ),
            )

        def keep(number: int):
            return item(
                "Only the last one" if number == 1 else f"The last {number}",
                lambda: self._keep_recordings(number),
                checked=lambda _: self.settings.keep_recordings == number,
                radio=True,
            )

        yield item(f"{self.how_to} to dictate", None, enabled=False)
        yield item(f"Model: {self.ladder.current(self.language).name}", None, enabled=False)
        yield item(f"Version: {self.version}", None, enabled=False)
        yield menu.SEPARATOR
        for choice in FIRST:
            yield language(choice)
        if self.settings.language not in FIRST:
            yield language(self.settings.language)
        yield item("More languages", menu(*map(language, SPOKEN[len(FIRST) :])))
        yield item(
            f"Write {LANGUAGES[self.settings.language].name} in "
            f"{LANGUAGES[self.settings.language].script}",
            lambda: self._change(
                script="latin" if self.settings.script == "devanagari" else "devanagari"
            ),
            checked=lambda _: self.settings.script == "devanagari",
            visible=has_scripts(self.settings.language),
        )
        yield menu.SEPARATOR
        keys = readable(self.settings.hotkey)
        yield mode("hold", f"Hold {keys} while you speak")
        yield mode("toggle", f"Press {keys} to start, and again to stop")
        yield item(
            "Keep the microphone on, to catch the first word",
            self._switch_stay_on,
            checked=lambda _: self.settings.microphone_stays_on,
        )
        yield item(
            'Voice commands, such as "switch to Tamil"',
            lambda: self._change(voice_commands="off" if self.settings.voice_commands else "on"),
            checked=lambda _: self.settings.voice_commands,
        )
        yield item(
            "Copy what was heard, to report a failed command",
            self._copy_heard,
            enabled=bool(self._heard),
            visible=self.settings.voice_commands,
        )
        yield item("Test the microphone...", self._test_microphone)
        yield item(
            "Experiments",
            menu(
                item(
                    "Paste sooner, by reading during pauses",
                    lambda: self._change(
                        paste_sooner="off" if self.settings.paste_sooner else "on"
                    ),
                    checked=lambda _: self.settings.paste_sooner,
                ),
                item(
                    f"Paste while I speak (press {keys} to start and to stop)",
                    self._switch_phrases,
                    checked=lambda _: self.dictation.paste_phrase is not None,
                ),
                item(
                    "Show the words while I speak",
                    lambda: self._change(live_words="off" if self.settings.live_words else "on"),
                    checked=lambda _: self.settings.live_words,
                ),
                item(
                    "Show the words at my cursor, until they are pasted there",
                    self._switch_at_cursor,
                    checked=lambda _: self._at_cursor,
                ),
                item(
                    "Type those words as key presses, without the clipboard",
                    lambda: self._change(
                        type_phrases="off" if self.settings.type_phrases else "on"
                    ),
                    checked=lambda _: self.settings.type_phrases,
                    visible=sys.platform == "win32" and self.dictation.paste_phrase is not None,
                ),
                item("Press Enter when I stop talking", menu(*map(sending, SILENCES))),
                item(
                    "Copy how long the last dictations took",
                    self._copy_timings,
                    enabled=bool(self.dictation.timings),
                ),
            ),
        )
        yield menu.SEPARATOR
        yield item("Practise speaking: listen and repeat", menu(*map(practice, PRACTISED)))
        yield item("My names...", self._edit_names)
        yield item("Fix the last dictation...", self._fix, enabled=self.dictation.last is not None)
        yield item(
            "Save and play the last recording",
            lambda: self._save_recording(),
            enabled=self.dictation.last_audio is not None,
        )
        numbers = sorted({*KEEP, self.settings.keep_recordings})
        recordings = self.dictation.recordings.newest_first()
        yield item(
            "Recent recordings",
            menu(
                *map(recent, recordings),
                *([menu.SEPARATOR] if recordings else []),
                item("How many to keep, until Locivox closes", menu(*map(keep, numbers))),
            ),
        )
        for spec in self.ladder.needs_install(self.language):
            yield item(f"How to add {spec.name}", self._explain(spec))
        yield item("Quit", lambda: self.icon.stop())

    def _explain(self, spec: ModelSpec):
        return lambda: self._notify(
            f"Run: locivox-dictate install {spec.id} ({spec.download_mb} MB)"
        )

    def _change(self, **values: str) -> None:
        stayed_on = self.settings.microphone_stays_on
        for name, value in values.items():
            self.settings = self.settings.change(name, value)
        self.settings.save()
        if self.hotkey:
            self.hotkey.chord.mode = self.settings.mode
        stay_on = self.settings.microphone_stays_on
        if stay_on != stayed_on:
            self._set_fade()
            self._controls.put(lambda: self.dictation.microphone.set_stay_on(stay_on))
        self._set_voice_commands()
        self._set_experiments()
        self._greeted = False
        self.dictation.prepare(self.language)
        self._refresh()

    def _switch_stay_on(self) -> None:
        self._change(microphone_stays_on="off" if self.settings.microphone_stays_on else "on")

    def _set_voice_commands(self) -> None:
        self.dictation.on_command = self._obey if self.settings.voice_commands else None

    def _set_experiments(self) -> None:
        self.dictation.paste_sooner = self.settings.paste_sooner
        self.dictation.on_words = self._show_words if self.settings.live_words else None
        # Not in "hold" mode: with Ctrl and Win held down, pasting would be another shortcut.
        phrases = self.settings.paste_phrases and self.settings.mode == "toggle"
        self.dictation.paste_phrase = self._paste_phrase if phrases else None
        self.dictation.moved_on = self._moved_on
        self.dictation.press_enter = self._press_enter
        self.dictation.send_after = max(0.0, self.settings.send_after)
        self.dictation.only_new_words = phrases and self.settings.words_at_cursor

    def _show_words(self, settled: str, rest: str) -> None:
        self.overlay.words(settled, rest, self.dictation.only_new_words)

    @property
    def _at_cursor(self) -> bool:
        return self.dictation.only_new_words and self.dictation.on_words is not None

    def _switch_at_cursor(self) -> None:
        if self._at_cursor:
            self._change(words_at_cursor="off")
        else:  # it is about words on their way into another program, so it needs both
            self._change(
                words_at_cursor="on", live_words="on", paste_phrases="on", mode="toggle"
            )

    def _paste_phrase(self, text: str, space: bool = True) -> bool:
        if self.hotkey:
            self.hotkey.wait_until_released()
            if self.hotkey.chord.down & self.hotkey.chord.keys:
                return False  # it is pasted with the next phrase
            self.hotkey.attention.begin()
        self._unsure = []  # none of that was an instruction
        insert = self.paster.type if self.settings.type_phrases else self.paster.paste
        return insert(text + " " if space else text)

    def _moved_on(self) -> Optional[str]:
        """What to paste between two phrases if the person did something after the first."""
        if self.hotkey is None or not self.hotkey.attention.moved():
            return None
        return "" if self.hotkey.attention.entered else " "

    def _press_enter(self) -> bool:
        if self.hotkey:
            self.hotkey.wait_until_released()
            if self.hotkey.chord.down & self.hotkey.chord.keys:
                return False  # with these held, it would be a shortcut
        return self.paster.enter()

    def _send_after(self, seconds: float) -> None:
        if seconds:  # it is about words that are already in another program
            self._change(send_after=str(seconds), paste_phrases="on", mode="toggle")
        else:
            self._change(send_after="0")

    def _switch_phrases(self) -> None:
        if self.settings.paste_phrases and self.settings.mode == "toggle":
            self._change(paste_phrases="off")
        else:
            self._change(paste_phrases="on", mode="toggle")

    def _copy_timings(self) -> None:
        import pyperclip

        try:
            pyperclip.copy("\n".join(self.dictation.timings))
        except pyperclip.PyperclipException as e:
            self._notify(f"Could not copy: {e}")
            return
        self._notify(f"Copied how long the last {len(self.dictation.timings)} dictations took.")

    def _microphone(self) -> Microphone:
        settings = self.settings
        return Microphone(
            settings.microphone, settings.microphone_stays_on, settings.microphone_way
        )

    def _set_fade(self) -> None:
        stays_on = self.settings.microphone_stays_on
        self.dictation.fade = 0.0 if stays_on else self.settings.microphone_fade

    def _test_microphone(self) -> None:
        def test() -> None:
            self._say(
                "Count aloud without stopping, one two three..., until this goes away "
                f"(about {microphone_test.TAKES} seconds)",
                COLOURS["recording"],
            )
            request = {"name": self.settings.microphone}
            try:
                answer = self._ask("microphone_test", request, timeout=120)
            except subprocess.TimeoutExpired:
                logger.error("The microphone test took too long")
                self._notify("The microphone did not answer. Nothing was changed.")
                return
            if answer is None:
                return
            choice = microphone_test.choose(answer["lost"])
            if choice is None:
                self._notify("The test heard no speech. Try again, and count louder.")
                return
            way, fade = choice
            self._change_microphone(way, fade)
            self._notify(
                f"Done. After you press the keys, your microphone needs {fade:.1f} s before it "
                'can hear you. "Listening" now appears only then.'
            )

        threading.Thread(target=test, name="microphone test", daemon=True).start()

    def _change_microphone(self, way: str, fade: float) -> None:
        self.settings = self.settings.change("microphone_way", way)
        self.settings = self.settings.change("microphone_fade", str(round(fade, 2)))
        self.settings.save()
        self._set_fade()
        self._controls.put(lambda: self.dictation.microphone.set_way(way))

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
        if state == "error":
            self._answer = ""
        if self.icon is not None:
            self.icon.icon = self._picture()
            self.icon.title = f"Locivox: {state}"
            if state in ("ready", "error"):
                self._refresh()
        if state == "opening":
            self._unsure = []
            self.overlay.show("Wait, opening the microphone...", COLOURS[state])
        elif state == "recording":
            # An answer means that an instruction was obeyed in the middle of a recording.
            answer, self._answer = f"{self._answer} " if self._answer else "", ""
            self._say(f"{answer}Listening. {self.how_to_end}", COLOURS[state], meter=True)
        elif state == "working":
            self._say("Got it. Writing it down...", COLOURS[state])
        elif state == "ready" and self._answer:
            self._greeted = True
            self._notify(self._answer, 8)
            self._answer = ""
        elif state == "ready" and self._pasted and self._hint:
            self._say(self._hint, COLOURS[state], 8)
            self._pasted = self._hint = ""
        elif state == "ready" and self._pasted:
            words = len(self._pasted.split())
            self._say(f"Pasted {words} word{'' if words == 1 else 's'}.")
            self.overlay.show(shorten(self._pasted), COLOURS[state], 3)
            self._pasted = ""
        elif state == "ready" and not self._greeted:
            self._greeted = True
            self._say(f"Ready. {self.how_to} and speak.", COLOURS[state], 8)
        elif state == "ready":
            self.overlay.hide()

    @property
    def how_to(self) -> str:
        how = "Hold" if self.settings.mode == "hold" else "Press"
        return f"{how} {readable(self.settings.hotkey)}"

    @property
    def how_to_end(self) -> str:
        if self.settings.mode == "hold":
            return "Let go when you finish."
        return f"Press {readable(self.settings.hotkey)} again when you finish."

    def _say(self, line: str, colour: str = "", seconds: float = 0, meter: bool = False) -> None:
        """One line in the terminal and, given a colour, on the screen."""
        if sys.stdout is not None:
            print(line, flush=True)
        if colour:
            self.overlay.show(line, colour, seconds, meter)

    def _show_download(self, spec: ModelSpec, done: int, total: int) -> None:
        percent = 100 * done // total if total else 0
        if percent == self._percent or self.dictation.recording:
            return
        self._percent = percent
        self.overlay.show(
            f"Downloading {spec.name}: {percent}% of {spec.download_mb} MB. This happens once.",
            COLOURS["downloading"],
        )
        if percent % 10 == 0 and sys.stdout is not None:
            print(f"Downloading {spec.name}: {percent}%", flush=True)

    def _notify(self, message: str, seconds: float = 6) -> None:
        logger.info("%s", message)
        self._say(message, COLOURS[self.state], seconds)
        if self.overlay.visible:
            return
        if self.icon is not None and self.icon.HAS_NOTIFICATION:
            try:
                self.icon.notify(message, "Locivox")
            except Exception:
                logger.exception("Could not show a notification")

    # -- corrections -----------------------------------------------------------

    def _fix(self) -> None:
        threading.Thread(target=self._fix_last, name="fix", daemon=True).start()

    def _save_recording(self, recording: Optional[Recording] = None) -> None:
        """If a missing word can be heard in it, the model lost it; if not, the microphone did."""
        at = time.localtime(recording.at if recording else None)
        audio = recording.audio if recording else self.dictation.last_audio
        file = paths.data_dir() / "recordings" / f"{time.strftime('%Y-%m-%d %H.%M.%S', at)}.wav"
        file.parent.mkdir(parents=True, exist_ok=True)
        if recording is None or not file.exists():  # a player may still have it open
            # Speakers can be slow to wake up, which would hide the first word of the recording.
            save_wav(file, np.concatenate([np.zeros(RATE, np.float32), audio]))
        self._notify(f"Saved to {file}")
        if sys.platform == "win32":
            os.startfile(file)

    def _keep_recordings(self, number: int) -> None:
        self.settings = self.settings.change("keep_recordings", str(number))
        self.settings.save()
        self.dictation.recordings.keep(number)
        self._refresh()

    def _show_written(self, recording: Recording) -> None:
        def show() -> None:
            import pyperclip

            written = recording.text or _nothing(recording)
            about = f"{describe(recording, False)}, {LANGUAGES[recording.language].name}"
            answer = self._ask("recording_window", {"about": about, "text": written})
            if answer is None:
                return
            try:
                pyperclip.copy(written)
            except pyperclip.PyperclipException as e:
                self._notify(f"Could not copy: {e}")

        threading.Thread(target=show, name="recording", daemon=True).start()

    def _edit_names(self) -> None:
        def edit() -> None:
            answer = self._ask("names_window", {"names": self.vocabulary.my_names()})
            if answer is not None:
                self.vocabulary.set_my_names(answer["names"])
                self._notify("Saved. Locivox now listens for these names in English.")

        threading.Thread(target=edit, name="names", daemon=True).start()

    def _practise(self, language: str) -> None:
        window = self._practice.get(language)
        if window is None or window.poll() is not None:
            command = [sys.executable, "-m", "src.dictation.practice_window", language]
            hidden = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            self._practice[language] = subprocess.Popen(command, creationflags=hidden)

    def _ask(self, window: str, request: dict, timeout: Optional[float] = None) -> Optional[dict]:
        """
        Open a window and wait for the answer, which is None if it was cancelled.
        It is a separate process, because it and the tray each need a main thread.
        """
        result = subprocess.run(
            [sys.executable, "-m", f"src.dictation.{window}"],
            input=json.dumps(request),
            capture_output=True,
            encoding="utf-8",
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            timeout=timeout,
        )
        if result.returncode != 0:
            logger.error("%s failed: %s", window, result.stderr[-500:])
            self._notify("The window could not be opened.")
            return None
        return json.loads(result.stdout) if result.stdout.strip() else None

    def _fix_last(self) -> None:
        last = self.dictation.last
        if last is None:
            return
        request = {"text": last.text, "can_save": self.settings.save_clips}
        answer = self._ask("fix_window", request)
        if answer is None:
            return
        for wrong, right in answer["learn"]:
            self.vocabulary.add(wrong, right)
        if self.settings.save_clips and len(last.audio) <= 25 * 16000:
            self.clips.add(last.language, last.audio, answer["text"])
        if answer["learn"]:
            self._notify(f"Learned {len(answer['learn'])} correction(s).")


def _typed(value: object) -> str:
    """A setting's value as `Settings.change` takes it."""
    if isinstance(value, bool):
        return "on" if value else "off"
    return str(value)


def _microphone(settings: Settings) -> str:
    if settings.microphone_stays_on:
        return "stays on between dictations"
    return "is on only while you dictate"


def shorten(text: str, limit: int = 160) -> str:
    """The end of a long text, which is the part still being thought about."""
    return text if len(text) <= limit else "..." + text[-limit:].partition(" ")[2]


def _nothing(recording: Recording) -> str:
    return "(a voice command)" if recording.command else "(nothing was written)"


def describe(recording: Recording, words: bool = True) -> str:
    """When it was made, how long it is and, to tell it from the others, how its text begins."""
    minutes, seconds = divmod(round(recording.seconds), 60)
    length = f"{minutes} min {seconds} s" if minutes else f"{seconds} s"
    line = f"{time.strftime('%H:%M', time.localtime(recording.at))}, {length}"
    if not words:
        return line
    text = " ".join(recording.text.split()) or _nothing(recording)
    return f"{line}: {text if len(text) <= 40 else text[:40].rstrip() + '...'}"


def in_menu(text: str) -> str:
    """Windows underlines the letter after a single "&" instead of showing the sign."""
    return text.replace("&", "&&") if sys.platform == "win32" else text


def readable(hotkey: str) -> str:
    names = {"cmd": "Win" if sys.platform == "win32" else "Cmd"}
    keys = (k.strip("<>") for k in hotkey.split("+"))
    return "+".join(names.get(k, k.capitalize()) for k in keys)


def start_logging(file: Optional[Path] = None) -> None:
    """Each process needs a file of its own, because Windows cannot rotate one that is shared."""
    file = file or paths.log_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(
        file, maxBytes=1_000_000, backupCount=1, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger("locivox.dictation")
    root.setLevel(logging.INFO)
    root.addHandler(handler)
