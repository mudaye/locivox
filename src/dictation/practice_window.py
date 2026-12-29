"""
The window for practising phrases: listen, repeat, compare. Runs as its own process, started
from the tray menu or with `python -m src.dictation practice marathi`.
"""

from __future__ import annotations

import logging
import queue
import sys
import threading
from typing import Callable, List, Set

import numpy as np

from src.dictation.catalog import LANGUAGES, MODELS, PRACTISED, VOICES
from src.dictation.practice import (
    CLOSE,
    HEARD,
    MISSED,
    Attempt,
    Coach,
    Marks,
    Phrase,
    phrases,
)

logger = logging.getLogger("locivox.dictation.practice")

LONGEST = 10  # seconds of recording
# Each result has a sign too, so that it does not depend on seeing colours.
SHOWN = {
    HEARD: ("#1e7145", "\u2713 recognised"),
    CLOSE: ("#8a5a00", "\u2248 nearly"),
    MISSED: ("#b3261e", "? not recognised"),
}
WRONG = "\u2717 wrong mark"
CAUTION = (
    "Locivox only checks whether each word can be recognised. It often misses fine differences, "
    "such as {pair}, and can mishear good {name}. Your ear is the better judge."
)
PAIRS = {"bn": "b and bh", "mr": "b and bh", "ta": "the two kinds of n"}
DISPUTE = "Is a mark wrong? Click the word, or press its number. Copy marks collects them all."
KEYS = "Keys: L listen, S slowly, R record and stop, B both, arrows for the next phrase"


def prepare(language: str, report: Callable[[str], None]) -> Coach:
    """Get the models, downloading them the first time. Slow."""
    import sounddevice as sd

    from src.dictation import engines, hardware
    from src.dictation.audio import Microphone
    from src.dictation.settings import Settings, data_dir
    from src.dictation.store import ModelStore
    from src.dictation.voice import Voice

    settings = Settings.load()
    store, computer = ModelStore(settings.models_dir), hardware.detect()

    def install(spec):
        def progress(done: int, total: int) -> None:
            if total:
                report(f"Downloading {spec.name}, once: {100 * done // total}%")

        return store.install(spec, progress)

    code = LANGUAGES[language].code
    voice_folder, model = install(VOICES[code]), MODELS[f"indic-{code}"]
    model_folder = install(model)
    report("Getting ready...")

    def play(audio: np.ndarray, rate: int) -> None:
        sd.stop()
        if len(audio):
            sd.play(audio, rate)

    return Coach(
        language,
        engines.create(model, model_folder, computer),
        Voice(voice_folder, computer.threads),
        Microphone(settings.microphone, way=settings.microphone_way),
        play,
        Marks(data_dir() / f"practice-{language}.jsonl", language),
    )


class Window:
    def __init__(
        self,
        language: str,
        prepare: Callable[[str, Callable[[str], None]], Coach] = prepare,
    ):
        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._jobs: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._answers: "queue.Queue[Callable[[], None]]" = queue.Queue()
        self._coach: Coach = None  # type: ignore[assignment]  # until it is ready
        self._recording = self._busy = False
        self._limit = None
        self._results: List[str] = []
        self._wrong: Set[int] = set()  # words whose mark the person says is wrong
        self._all = phrases(language)
        self._topics = list(dict.fromkeys(p.topic for p in self._all))
        self._place = 0

        spoken = LANGUAGES[language]
        self.root = root = tk.Tk()
        root.title(f"Practise {spoken.name}")
        root.minsize(680, 470)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(1, weight=1)

        top = ttk.Frame(root, padding=(16, 12))
        top.grid(sticky="ew")
        top.columnconfigure(2, weight=1)
        self._topic = tk.StringVar(value=self._topics[0])
        choice = ttk.Combobox(top, textvariable=self._topic, values=self._topics, width=26)
        choice.configure(state="readonly")
        choice.bind("<<ComboboxSelected>>", self._choose_topic)
        choice.grid(row=0, column=0)
        self._count = ttk.Label(top)
        self._count.grid(row=0, column=1, padx=12)
        self._speaker = tk.IntVar(value=0)
        for number in (0, 1):
            button = ttk.Radiobutton(
                top, text=f"Voice {number + 1}", variable=self._speaker, value=number
            )
            button.grid(row=0, column=3 + number, padx=4)

        middle = ttk.Frame(root, padding=(16, 4))
        middle.grid(sticky="nsew")
        middle.columnconfigure(0, weight=1)
        middle.rowconfigure(0, weight=1)
        self._words = ttk.Frame(middle)
        self._words.grid(row=0)
        self._english = ttk.Label(middle, font=("", 14))
        self._english.grid(row=1, pady=(8, 0))
        self._note = ttk.Label(middle, foreground="#5f6368")
        self._note.grid(row=2)
        self._message = ttk.Label(middle, wraplength=580, justify="center", font=("", 11))
        self._message.grid(row=3, pady=(12, 0))
        self._heard = ttk.Label(middle, wraplength=580, justify="center", foreground="#5f6368")
        self._heard.grid(row=4, pady=(4, 8))

        bottom = ttk.Frame(root, padding=(16, 8))
        bottom.grid()
        self._buttons = {}
        for column, (name, text, action) in enumerate(
            (
                ("back", "\u2190 Back", lambda: self._go(-1)),
                ("listen", "Listen", self._listen),
                ("slowly", "Slowly", lambda: self._listen(slowly=True)),
                ("record", "Record", self._record),
                ("both", "Play both", self._both),
                ("next", "Next \u2192", lambda: self._go(1)),
                ("copy", "Copy marks", self._copy_marks),
            )
        ):
            button = ttk.Button(bottom, text=text, command=action, takefocus=True)
            button.grid(row=0, column=column, padx=3)
            self._buttons[name] = button
        for key, name in {
            "l": "listen", "s": "slowly", "r": "record", "b": "both",
            "Left": "back", "Right": "next",
        }.items():  # fmt: skip
            root.bind(f"<{key}>", lambda _, name=name: self._buttons[name].invoke())
        for number in range(1, 10):
            root.bind(f"<Key-{number}>", lambda _, i=number - 1: self._dispute(i))
        small = {"wraplength": 600, "justify": "center", "foreground": "#5f6368"}
        caution = CAUTION.format(pair=PAIRS[spoken.code], name=spoken.name)
        ttk.Label(root, text=caution, **small).grid(padx=16)
        ttk.Label(root, text=DISPUTE, **small).grid(padx=16, pady=(4, 0))
        ttk.Label(root, text=KEYS, **small).grid(padx=16, pady=(4, 12))

        self._show_phrase()
        self._busy = True
        self._refresh()
        self._message.configure(text="Getting ready...")
        threading.Thread(target=self._work, name="practice", daemon=True).start()
        self._jobs.put(lambda: self._get_ready(lambda report: prepare(language, report)))
        root.after(50, self._collect)

    # -- the worker thread -----------------------------------------------------

    def _work(self) -> None:
        while True:
            job = self._jobs.get()
            try:
                job()
            except Exception as e:
                logger.exception("Practice failed")
                self._answers.put(lambda e=e: self._failed(e))

    def _get_ready(self, prepare) -> None:
        last: List[str] = []

        def report(text: str) -> None:
            if last != [text]:
                last[:] = [text]
                self._answers.put(lambda: self._message.configure(text=text))

        coach = prepare(report)

        def ready() -> None:
            self._coach = coach
            self._message.configure(text="Listen first, then record yourself saying it.")
            self._done()

        self._answers.put(ready)

    def _run(self, action: Callable[[], object], then: Callable[[object], None]) -> None:
        """Do something slow without freezing the window."""
        self._busy = True
        self._refresh()

        def job() -> None:
            answer = action()
            self._answers.put(lambda: (self._done(), then(answer)))

        self._jobs.put(job)

    # -- the window's own thread -----------------------------------------------

    def _collect(self) -> None:
        while True:
            try:
                self._answers.get_nowait()()
            except queue.Empty:
                break
        self.root.after(50, self._collect)

    def _failed(self, error: Exception) -> None:
        self._recording = False
        again = "" if self._coach else " Close this window, then open it again to retry."
        self._message.configure(text=f"That did not work: {error}.{again}")
        self._done()

    def _done(self) -> None:
        self._busy = False
        self._refresh()

    def _refresh(self) -> None:
        free = self._coach is not None and not self._busy
        can = {
            "back": not self._recording and not self._busy or self._coach is None,
            "listen": free and not self._recording,
            "slowly": free and not self._recording,
            "record": free,
            "both": free and not self._recording and self._coach.recorded(self._phrase),
        }
        can["next"] = can["back"]
        can["copy"] = free and not self._recording
        for name, button in self._buttons.items():
            button.state(["!disabled" if can[name] else "disabled"])
        self._buttons["record"].configure(text="Stop" if self._recording else "Record")

    @property
    def _phrase(self) -> Phrase:
        return self._all[self._place]

    def _go(self, step: int) -> None:
        self._place = (self._place + step) % len(self._all)
        self._show_phrase()

    def _choose_topic(self, event) -> None:
        if self._recording or self._busy and self._coach is not None:
            self._topic.set(self._phrase.topic)
            return
        self._place = next(i for i, p in enumerate(self._all) if p.topic == self._topic.get())
        event.widget.selection_clear()
        self.root.focus_set()  # so that the keys work again
        self._show_phrase()

    def _show_phrase(self) -> None:
        phrase = self._phrase
        same = [p for p in self._all if p.topic == phrase.topic]
        self._topic.set(phrase.topic)
        self._count.configure(text=f"{same.index(phrase) + 1} of {len(same)}")
        self._english.configure(text=phrase.english)
        self._note.configure(text=f"({phrase.note})" if phrase.note else "")
        if self._coach is not None:
            self._message.configure(text="")
        self._heard.configure(text="")
        self._show_words([])
        self._refresh()

    def _show_words(self, results: List[str]) -> None:
        self._results, self._wrong = results, set()
        self._draw_words()

    def _dispute(self, i: int) -> None:
        """Say that the mark of a word is wrong, or take that back."""
        if i < len(self._results) and not self._busy and not self._recording:
            self._wrong ^= {i}
            self._coach.marks.dispute(self._wrong)
            self._draw_words()

    def _copy_marks(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self._coach.marks.report())
        self._message.configure(text="Copied. Paste it wherever you want to report it.")

    def _draw_words(self) -> None:
        tk, results = self._tk, self._results
        for child in self._words.winfo_children():
            child.destroy()
        words = list(zip(self._phrase.text.split(), self._phrase.latin.split()))
        big = 28 if len(words) < 5 else 20
        for i, (word, latin) in enumerate(words):
            colour, sign = SHOWN[results[i]] if results else ("#202124", "")
            if i in self._wrong:
                colour, sign = "#5f6368", WRONG
            for row, (text, size) in enumerate(((word, big), (latin, big // 2 + 2), (sign, 9))):
                label = tk.Label(self._words, text=text, font=("", size), fg=colour)
                label.grid(row=row, column=i, padx=6)
                if results:
                    label.configure(cursor="hand2")
                    label.bind("<Button-1>", lambda _, i=i: self._dispute(i))

    def _listen(self, slowly: bool = False) -> None:
        phrase, speaker = self._phrase, self._speaker.get()
        self._run(lambda: self._coach.listen(phrase, speaker, slowly), lambda _: None)

    def _both(self) -> None:
        phrase, speaker = self._phrase, self._speaker.get()
        self._run(lambda: self._coach.play_both(phrase, speaker), lambda _: None)

    def _record(self) -> None:
        if self._recording:
            self.root.after_cancel(self._limit)
            self._recording = False
            self._message.configure(text="Comparing...")
            phrase = self._phrase
            self._run(lambda: self._coach.finish(phrase), self._show_attempt)
            return
        self._show_words([])
        self._heard.configure(text="")
        self._message.configure(text="Wait, opening the microphone...")
        self._run(self._coach.start, self._started)

    def _started(self, _) -> None:
        self._recording = True
        self._limit = self.root.after(LONGEST * 1000, self._record)
        self._message.configure(text="Speak now, then press Stop.")
        self._refresh()

    def _show_attempt(self, attempt: Attempt) -> None:
        self._show_words(attempt.results)
        self._message.configure(text=attempt.message)
        self._heard.configure(text=f"Locivox heard: {attempt.heard}" if attempt.heard else "")
        self._refresh()


def main(language: str) -> None:
    from src.dictation.app import start_logging
    from src.dictation.settings import data_dir

    start_logging(data_dir() / "practice.log")
    Window(language).root.mainloop()


if __name__ == "__main__":
    main(sys.argv[1] if sys.argv[1:] and sys.argv[1] in PRACTISED else PRACTISED[0])
