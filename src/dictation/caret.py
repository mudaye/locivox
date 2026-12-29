"""Where the text cursor is on the screen, in whichever Windows program is in front."""

from __future__ import annotations

import ctypes
import logging
import sys
import threading
import time
from typing import Callable, Optional, Tuple

logger = logging.getLogger("locivox.dictation.caret")

Place = Tuple[int, int, int]  # left, top and height, in pixels
HEIGHTS = range(6, 200)  # anything else is a program reporting nonsense
OBJID_CARET = 0xFFFFFFF8
ACC_LOCATION = 22  # position of IAccessible::accLocation in its table of functions


class _Rect(ctypes.Structure):
    _fields_ = [(n, ctypes.c_long) for n in ("left", "top", "right", "bottom")]


class _Point(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


class _ThreadInfo(ctypes.Structure):
    _fields_ = [
        ("size", ctypes.c_uint32),
        ("flags", ctypes.c_uint32),
        *((n, ctypes.c_void_p) for n in ("active", "focus", "capture", "menu", "move", "caret")),
        ("rect", _Rect),
    ]


class _Guid(ctypes.Structure):
    _fields_ = [
        ("a", ctypes.c_uint32),
        ("b", ctypes.c_uint16),
        ("c", ctypes.c_uint16),
        ("d", ctypes.c_ubyte * 8),
    ]


class _Variant(ctypes.Structure):
    _fields_ = [
        ("kind", ctypes.c_uint16),
        ("reserved", ctypes.c_uint16 * 3),
        ("value", ctypes.c_longlong),
        ("more", ctypes.c_void_p),
    ]


IACCESSIBLE = _Guid(
    0x618736E0, 0x3C3D, 0x11CF, (ctypes.c_ubyte * 8)(0x81, 0x0C, 0, 0xAA, 0, 0x38, 0x9B, 0x71)
)
_VT_I4 = 3


def sensible(left: int, top: int, height: int) -> Optional[Place]:
    return (left, top, height) if height in HEIGHTS and (left or top) else None


def find() -> Optional[Place]:
    """None if the program does not say. Call it from a thread prepared by `Watcher`."""
    user32 = ctypes.windll.user32
    info = _ThreadInfo(size=ctypes.sizeof(_ThreadInfo))
    if not user32.GetGUIThreadInfo(0, ctypes.byref(info)):  # 0 is the program in front
        return None
    if info.caret:
        corner = _Point(info.rect.left, info.rect.top)
        user32.ClientToScreen(ctypes.c_void_p(info.caret), ctypes.byref(corner))
        place = sensible(corner.x, corner.y, info.rect.bottom - info.rect.top)
        if place:
            return place
    window = info.focus or info.active
    return _ask_accessibility(window) if window else None


def _ask_accessibility(window: int) -> Optional[Place]:
    """Programs that draw their own cursor, as browsers do, may still tell a screen reader."""
    caret = ctypes.c_void_p()
    failed = ctypes.windll.oleacc.AccessibleObjectFromWindow(
        ctypes.c_void_p(window), ctypes.c_uint32(OBJID_CARET),
        ctypes.byref(IACCESSIBLE), ctypes.byref(caret),
    )
    if failed or not caret:
        return None
    table = ctypes.cast(caret, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    number = ctypes.POINTER(ctypes.c_long)
    locate = ctypes.WINFUNCTYPE(
        ctypes.c_long, ctypes.c_void_p, number, number, number, number, _Variant
    )(table[ACC_LOCATION])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])
    left, top, width, height = (ctypes.c_long() for _ in range(4))
    try:
        itself = _Variant(kind=_VT_I4)
        failed = locate(caret, *map(ctypes.byref, (left, top, width, height)), itself)
    finally:
        release(caret)
    return None if failed else sensible(left.value, top.value, height.value)


class Watcher:
    """
    Keeps `place` up to date while it is wanted. It has a thread of its own, because a
    program that hangs would otherwise hang whoever asks it.
    """

    EVERY = 0.05

    def __init__(self, look: Callable[[], Optional[Place]] = find):
        self.place: Optional[Place] = None
        self._look = look
        self._wanted = threading.Event()
        if sys.platform == "win32" or look is not find:
            threading.Thread(target=self._run, name="caret", daemon=True).start()

    def want(self, wanted: bool) -> None:
        if wanted:
            self._wanted.set()
        else:
            self._wanted.clear()
            self.place = None

    def _run(self) -> None:
        if sys.platform == "win32":
            ctypes.windll.ole32.CoInitialize(None)
        while True:
            self._wanted.wait()
            try:
                place = self._look()
            except Exception:  # whatever another program does must not end this
                logger.exception("Could not find the text cursor")
                place = None
            self.place = place if self._wanted.is_set() else None
            time.sleep(self.EVERY)
