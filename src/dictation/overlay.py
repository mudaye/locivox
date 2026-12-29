"""
The small pill at the bottom of the screen that shows what Locivox is doing.

Windows hides new tray icons and may mute notifications, so without this a
person can hold the hotkey and see nothing at all. The window runs as its own
process, because it and the tray icon each need a main thread.
"""

from __future__ import annotations

import json
import logging
import queue
import subprocess
import sys
import threading
from typing import Optional

from src.dictation.caret import Watcher

logger = logging.getLogger("locivox.dictation.overlay")


class Overlay:
    """The app's side: sends what to show, and never waits for the window."""

    def __init__(self) -> None:
        self._messages: "queue.Queue[Optional[dict]]" = queue.Queue()
        self._process: Optional[subprocess.Popen] = None

    def open(self) -> None:
        if sys.platform == "darwin":
            return  # there, a second Python process would take focus from the app in front
        try:
            self._process = subprocess.Popen(
                [sys.executable, "-m", "src.dictation.overlay"],
                stdin=subprocess.PIPE,
                encoding="utf-8",
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError:
            logger.exception("Could not open the status window")
            return
        threading.Thread(target=self._send, name="overlay", daemon=True).start()

    @property
    def visible(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def show(self, text: str, colour: str, seconds: float = 0, meter: bool = False) -> None:
        """Show a line of text. With no `seconds`, it stays until the next message."""
        self._messages.put({"text": text, "colour": colour, "seconds": seconds, "meter": meter})

    def level(self, loudness: float) -> None:
        self._messages.put({"level": round(loudness, 4)})

    def words(self, settled: str, rest: str, at_cursor: bool = False) -> None:
        """
        What was heard so far, under the line of text, until the next one is shown. Or at the
        text cursor of the program in front, if that can be found.
        """
        self._messages.put({"settled": settled, "rest": rest, "at_cursor": at_cursor})

    def hide(self) -> None:
        self._messages.put({"hide": True})

    def close(self) -> None:
        self._messages.put(None)

    def _send(self) -> None:
        pipe = self._process.stdin
        try:
            while True:
                message = self._messages.get()
                if message is None:
                    pipe.close()
                    return
                pipe.write(json.dumps(message) + "\n")
                pipe.flush()
        except (OSError, ValueError):
            logger.warning("The status window closed")


BACK, FRONT, DIM = "#202124", "#f1f3f4", "#5f6368"
BARS = 5
SOFT = "#9aa0a6"  # for words that may still change
MOST_COMING = 12  # at the cursor, where a long line would be in the way
MOST_WORDS = 30  # about three lines


def beside(left: int, top: int, height: int, width: int, tall: int, screen: int, gap: int):
    """Where words go: on the same line, after the cursor, or below it if they do not fit."""
    # Below 0 is a second screen, to the left of the main one.
    if left < 0 or left + gap + width <= screen:
        return left + gap, top + (height - tall) // 2
    return max(0, screen - width), top + height + gap


class _Window:
    under = True  # words are shown under the line of text, not at the cursor

    def __init__(self) -> None:
        if sys.platform == "win32":
            import ctypes

            ctypes.windll.shcore.SetProcessDpiAwareness(1)  # sharp text on scaled screens
        import tkinter as tk

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True, "-alpha", 0.95)
        self.root.configure(bg=BACK)
        self.unit = max(1.0, self.root.winfo_fpixels("1i") / 96)
        side = self._px(18)
        self.dot = tk.Canvas(
            self.root, width=side, height=side, bg=BACK, highlightthickness=0
        )
        self.circle = self.dot.create_oval(
            self._px(3), self._px(3), self._px(15), self._px(15), width=0
        )
        self.label = tk.Label(
            self.root,
            bg=BACK,
            fg=FRONT,
            font=("Segoe UI" if sys.platform == "win32" else "", 11),
            wraplength=self._px(520),
            justify="left",
        )
        self.meter = tk.Canvas(
            self.root, width=self._px(8 * BARS), height=side, bg=BACK, highlightthickness=0
        )
        self.bars = [
            self.meter.create_rectangle(0, 0, 0, 0, fill=FRONT, width=0) for _ in range(BARS)
        ]
        self.dot.grid(row=0, column=0, padx=(self._px(14), self._px(8)), pady=self._px(10))
        self.label.grid(row=0, column=1, padx=(0, self._px(16)), sticky="w")
        self.root.columnconfigure(1, weight=1)
        self.words = tk.Text(
            self.root,
            bg=BACK,
            fg=FRONT,
            font=self.label.cget("font"),
            width=60,
            height=1,
            wrap="word",
            borderwidth=0,
            highlightthickness=0,
        )
        self.words.tag_configure("rest", foreground=SOFT)
        self.coming = tk.Toplevel(self.root, bg=BACK)  # the words at the cursor
        self.coming.withdraw()
        self.coming.overrideredirect(True)
        self.coming.attributes("-topmost", True, "-alpha", 0.9)
        self.coming_label = tk.Label(self.coming, bg=BACK, fg=SOFT, font=self.label.cget("font"))
        self.coming_label.pack(padx=self._px(6), pady=self._px(1))
        self.coming_text = ""
        self.caret = Watcher()
        self.levels = [0.0] * BARS
        self.hiding: Optional[str] = None
        self.incoming: "queue.Queue[Optional[dict]]" = queue.Queue()

    def _px(self, size: float) -> int:
        return round(size * self.unit)

    def _never_take_focus(self, of=None) -> None:
        """Text is pasted into the app in front, so this window must never be it."""
        if sys.platform != "win32":
            return
        import ctypes

        user32 = ctypes.windll.user32
        user32.GetAncestor.restype = ctypes.c_void_p
        inner = (of or self.root).winfo_id()
        window = ctypes.c_void_p(user32.GetAncestor(ctypes.c_void_p(inner), 2))
        extended, click_through, no_activate = -20, 0x20, 0x8000000
        style = user32.GetWindowLongW(window, extended)
        user32.SetWindowLongW(window, extended, style | click_through | no_activate)

    def run(self) -> None:
        threading.Thread(target=self._read, daemon=True).start()
        self._poll()
        self.root.mainloop()

    def _read(self) -> None:
        for line in sys.stdin:
            self.incoming.put(json.loads(line))
        self.incoming.put(None)  # Locivox has quit

    def _poll(self) -> None:
        while True:
            try:
                message = self.incoming.get_nowait()
            except queue.Empty:
                break
            if message is None:
                self.root.destroy()
                return
            self._handle(message)
        self._place_coming()
        self.root.after(50, self._poll)

    def _handle(self, message: dict) -> None:
        if "level" in message:
            self.levels = self.levels[1:] + [message["level"]]
            self._draw_levels()
            return
        if "settled" in message:
            self.coming_text = message["rest"] if message["at_cursor"] else ""
            self.caret.want(message["at_cursor"])
            self.under = not message["at_cursor"] or self.caret.place is None
            self._show_words(message["settled"], message["rest"] if self.under else "")
            return
        self.coming_text = ""  # any other message means that these words are done with
        self.caret.want(False)
        if self.hiding:
            self.root.after_cancel(self.hiding)
            self.hiding = None
        if message.get("hide"):
            self._hide()
            return
        self.words.grid_remove()
        self.dot.itemconfigure(self.circle, fill=message["colour"])
        self.label.configure(text=message["text"])
        if message["meter"]:
            self.levels = [0.0] * BARS
            self._draw_levels()
            self.meter.grid(row=0, column=2, padx=(0, self._px(16)))
        else:
            self.meter.grid_remove()
        self._place()
        if message["seconds"]:
            self.hiding = self.root.after(int(message["seconds"] * 1000), self._hide)

    def _place_coming(self) -> None:
        """Follow the text cursor, which moves on with each paste."""
        place = self.caret.place
        if not self.coming_text or place is None:
            if self.coming.winfo_viewable():
                self.coming.withdraw()
            if self.coming_text and not self.under:  # the cursor was lost: use the usual place
                self.under = True
                self._show_words("", self.coming_text)
            return
        if self.under:  # they are not to be seen twice
            self.under = False
            self._show_words("", "")
        left, top, height = place
        self.coming_label.configure(text=" ".join(self.coming_text.split()[-MOST_COMING:]))
        self.coming.update_idletasks()
        width, tall = self.coming.winfo_reqwidth(), self.coming.winfo_reqheight()
        x, y = beside(left, top, height, width, tall, self.root.winfo_vrootwidth(), self._px(3))
        self.coming.geometry(f"{width}x{tall}{x:+d}{y:+d}")
        if not self.coming.winfo_viewable():
            self.coming.deiconify()
            self._never_take_focus(self.coming)

    def _show_words(self, settled: str, rest: str) -> None:
        if not settled and not rest:
            self.words.grid_remove()
            self._place()
            return
        new = rest.split()[-MOST_WORDS:]
        old = settled.split()
        kept = old[max(0, len(old) - (MOST_WORDS - len(new))) :]
        self.words.delete("1.0", "end")
        self.words.insert("end", " ".join(kept) + (" " if kept and new else ""))
        self.words.insert("end", " ".join(new), "rest")
        self.words.grid(
            row=1, column=0, columnspan=3, padx=self._px(16), pady=(0, self._px(12)), sticky="w"
        )
        self.root.update_idletasks()  # the lines can only be counted once it has a width
        lines = self.words.count("1.0", "end-1c", "displaylines")
        lines = lines[0] if isinstance(lines, tuple) else lines
        self.words.configure(height=min(5, (lines or 0) + 1))
        self._place()

    def _draw_levels(self) -> None:
        for i, (bar, level) in enumerate(zip(self.bars, self.levels)):
            # Ordinary speech is around 0.02 to 0.1, so the scale is not linear.
            half = self._px(1 + 8 * min(1.0, (level / 0.1) ** 0.5))
            x, middle = self._px(8 * i + 1), self._px(9)
            self.meter.coords(bar, x, middle - half, x + self._px(5), middle + half)
            self.meter.itemconfigure(bar, fill=FRONT if level > 0.0015 else DIM)

    def _place(self) -> None:
        self.root.update_idletasks()
        width, height = self.root.winfo_reqwidth(), self.root.winfo_reqheight()
        x = (self.root.winfo_screenwidth() - width) // 2
        y = self.root.winfo_screenheight() - height - self._px(80)  # clear of the taskbar
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        # Tk gives the keyboard focus to windows it shows, but not to borderless ones.
        self.root.deiconify()
        self._never_take_focus()

    def _hide(self) -> None:
        self.hiding = None
        self.root.withdraw()


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    _Window().run()
