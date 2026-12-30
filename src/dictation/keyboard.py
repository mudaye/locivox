"""The global hotkey, and typing the result into whichever app is in front."""

from __future__ import annotations

import ctypes
import logging
import os
import shutil
import subprocess
import sys
import time
from typing import Callable, Iterable

logger = logging.getLogger("locivox.dictation.keyboard")

TYPED_CHARACTER = 0xE7  # what Windows reports for text that a program types
_WIDE = ctypes.sizeof(ctypes.c_void_p) == 8
UNUSED_KEY = 0xE8  # a Windows key code that no keyboard or program uses


class _KeyInput(ctypes.Structure):
    _fields_ = [
        ("key", ctypes.c_uint16),
        ("character", ctypes.c_uint16),
        ("flags", ctypes.c_uint32),
        ("time", ctypes.c_uint32),
        ("extra", ctypes.c_void_p),
    ]


class _AnyInput(ctypes.Union):
    # Windows wants room for its mouse events, which are larger.
    _fields_ = [("key", _KeyInput), ("mouse", ctypes.c_uint32 * (8 if _WIDE else 6))]


class _Input(ctypes.Structure):
    """Windows' INPUT."""

    _fields_ = [("kind", ctypes.c_uint32), ("input", _AnyInput)]


def _typed(code: int, up: bool) -> _Input:
    keyboard, unicode, released = 1, 4, 2
    key = _KeyInput(character=code, flags=unicode | (released if up else 0))
    return _Input(kind=keyboard, input=_AnyInput(key=key))


def on_wayland() -> bool:
    return sys.platform.startswith("linux") and bool(os.environ.get("WAYLAND_DISPLAY"))


class Chord:
    """
    Follows key presses and works out when to start, stop or cancel. Keys can be
    any hashable value, so this has no dependency on a real keyboard.
    """

    STALE = 5.0

    def __init__(
        self,
        keys: Iterable,
        mode: str,
        start: Callable[[], None],
        stop: Callable[[], None],
        cancel: Callable[[], None],
        escape: object = None,
        clock: Callable[[], float] = time.monotonic,
    ):
        self.keys = frozenset(keys)
        self.mode = mode
        self.start, self.stop, self.cancel = start, stop, cancel
        self.escape = escape
        self.clock = clock
        self._pressed_at: dict = {}
        self.recording = False
        self._armed = True

    @property
    def down(self) -> set:
        return set(self._pressed_at)

    def press(self, key) -> None:
        now = self.clock()
        if not self.recording:
            # Locking the screen with Win+L hides the key releases from us. Without
            # this, those keys would count as held down from then on.
            stale = [k for k, at in self._pressed_at.items() if now - at > self.STALE]
            for k in stale:
                del self._pressed_at[k]
            self._armed = self._armed or not self.keys & self.down
        if key in self._pressed_at:
            self._pressed_at[key] = now
            return  # the keyboard repeating a held key
        self._pressed_at[key] = now
        if self.recording and key == self.escape:
            self._end(self.cancel)
        elif self.recording and self.mode == "hold" and key not in self.keys:
            # Another shortcut that starts with the same keys, such as Ctrl+Win+Left.
            self._end(self.cancel)
        elif self._armed and self.down == self.keys:
            self._armed = False
            if self.recording:
                self._end(self.stop)
            else:
                self.recording = True
                self.start()

    def release(self, key) -> None:
        self._pressed_at.pop(key, None)
        if key in self.keys:
            if self.recording and self.mode == "hold":
                self._end(self.stop)
            if not self.keys & self.down:
                self._armed = True

    def _end(self, action: Callable[[], None]) -> None:
        self.recording = False
        action()


class Hotkey:
    def __init__(self, combination: str, mode: str, start, stop, cancel):
        from pynput import keyboard

        self._listener = keyboard.Listener(
            on_press=self._press,
            on_release=self._release,
            # Words that are being typed are nobody's hotkey, and there are many of them.
            win32_event_filter=lambda _, data: data.vkCode != TYPED_CHARACTER,
        )
        canonical = self._listener.canonical
        self.attention = Attention()
        self._enter = keyboard.Key.enter
        self.chord = Chord(
            keyboard.HotKey.parse(combination),
            mode,
            start,
            stop,
            cancel,
            escape=canonical(keyboard.Key.esc),
        )

    def _press(self, key) -> None:
        if getattr(key, "vk", None) == UNUSED_KEY:
            return
        if key == self._enter:
            self.attention.entered = True
        self.chord.press(self._listener.canonical(key))

    def _release(self, key) -> None:
        if getattr(key, "vk", None) == UNUSED_KEY:
            return
        self.chord.release(self._listener.canonical(key))

    def start(self) -> None:
        self._listener.start()
        self._listener.wait()  # raises if the system refused to let us listen

    def keep_start_menu_closed(self) -> None:
        """
        Letting go of Win on its own opens the Start menu, which would then
        receive the text. Any other key pressed in between prevents that.
        """
        if sys.platform == "win32":
            from pynput.keyboard import Controller, KeyCode

            Controller().tap(KeyCode.from_vk(UNUSED_KEY))

    def stop(self) -> None:
        self._listener.stop()

    def wait_until_released(self, timeout: float = 1.5) -> None:
        """Pasting while Ctrl or Win is still held would trigger another shortcut."""
        end = time.monotonic() + timeout
        while self.chord.down & self.chord.keys and time.monotonic() < end:
            time.sleep(0.01)


class Attention:
    """Notices when the person sends or clicks something, or goes to another window."""

    CLICK = 1  # Windows' number for the left button

    def __init__(self) -> None:
        self.entered = False  # Enter was pressed
        self._elsewhere = False
        self._window = 0

    def begin(self) -> None:
        self.entered = self._elsewhere = False
        self._window = self._window_in_front()
        self._clicked()  # forget earlier ones

    def moved(self) -> bool:
        if self._clicked() or self._window != self._window_in_front():
            self._elsewhere = True
        return self.entered or self._elsewhere

    @staticmethod
    def _window_in_front() -> int:
        if sys.platform != "win32":
            return 0
        import ctypes

        return ctypes.windll.user32.GetForegroundWindow()

    def _clicked(self) -> bool:
        """Since the last time this was asked. Watching every click would slow the mouse."""
        if sys.platform != "win32":
            return False
        import ctypes

        return bool(ctypes.windll.user32.GetAsyncKeyState(self.CLICK) & 0x8001)


class Paster:
    """
    Pastes through the clipboard, and leaves the text there. Putting back what was there before
    is not safe: a program that is slow to paste would then get that instead, and it may be
    something private. Nothing tells when a program has read the clipboard.
    """

    TRIES = 3

    def __init__(self, keys: str = "ctrl+v"):
        self.keys = keys

    def paste(self, text: str) -> bool:
        """Returns False if the text could only be left on the clipboard."""
        import pyperclip

        for _ in range(self.TRIES):
            pyperclip.copy(text)
            time.sleep(0.05)
            try:
                there = pyperclip.paste().replace("\r\n", "\n") == text
            except pyperclip.PyperclipException:
                there = True  # it can be written but not read here
            if there:
                return self._press_keys()
        logger.warning("Something else keeps changing the clipboard")
        pyperclip.copy(text)
        return False

    def type(self, text: str) -> bool:
        """
        Types the text as key presses. A program that is slow gets every word, once and in the
        right order. With the clipboard, it can miss a phrase and paste the next one twice.
        """
        if sys.platform != "win32":
            return self.paste(text)
        units = text.encode("utf-16-le")
        codes = [int.from_bytes(units[i : i + 2], "little") for i in range(0, len(units), 2)]
        events = [_typed(code, up) for code in codes for up in (False, True)]
        array = (_Input * len(events))(*events)
        size = ctypes.sizeof(_Input)
        return ctypes.windll.user32.SendInput(len(events), array, size) == len(events)

    def _press_keys(self) -> bool:
        if on_wayland():
            return self._press_wayland()
        from pynput.keyboard import Controller, Key, KeyCode

        # By position, not by letter, so it works with a Hindi or Marathi layout.
        v = {"win32": KeyCode.from_vk(0x56), "darwin": KeyCode.from_vk(9)}.get(sys.platform, "v")
        control = Key.cmd if sys.platform == "darwin" else Key.ctrl
        held, key = {
            "ctrl+v": ([control], v),
            "ctrl+shift+v": ([control, Key.shift], v),
            "shift+insert": ([Key.shift], getattr(Key, "insert", v)),
        }[self.keys]
        keyboard = Controller()
        with keyboard.pressed(*held):
            keyboard.tap(key)
        return True

    def enter(self) -> bool:
        time.sleep(0.15)  # some programs take a moment to paste
        if on_wayland():
            if not shutil.which("wtype"):
                return False
            return subprocess.run(["wtype", "-k", "Return"], check=False).returncode == 0
        from pynput.keyboard import Controller, Key

        Controller().tap(Key.enter)
        return True

    def _press_wayland(self) -> bool:
        if not shutil.which("wtype"):
            return False
        held = {"ctrl+v": ["ctrl"], "ctrl+shift+v": ["ctrl", "shift"], "shift+insert": ["shift"]}
        modifiers = held[self.keys]
        command = ["wtype"]
        for m in modifiers:
            command += ["-M", m]
        command += ["-k", "Insert" if self.keys == "shift+insert" else "v"]
        for m in modifiers:
            command += ["-m", m]
        return subprocess.run(command, check=False).returncode == 0
