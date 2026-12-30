"""
The whole app on a real Windows desktop: keys pressed, text pasted into another
program, and the status pill on screen. Only the microphone and model are fake.
"""

import ctypes
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from src.dictation import app as app_module
from src.dictation import caret, engines, overlay
from src.dictation.settings import Settings
from src.dictation.store import ModelStore
from tests.dictation.test_audio import noise, speech

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="needs a Windows desktop")

EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")

# Stands in for the person's own program. Reports what is typed into it.
EDITOR = """
import tkinter as tk
root = tk.Tk()
root.geometry("500x200+50+50")
box = tk.Text(root)
box.pack()
root.attributes("-topmost", True)
def report():
    print(ascii((root.focus_displayof() is not None, box.get("1.0", "end-1c"))), flush=True)
    root.after(100, report)
root.after(300, lambda: (root.focus_force(), box.focus_force()))
report()
root.mainloop()
"""

# The same with Windows' own text box. Tk draws one itself, and does not say where its cursor is.
STANDARD_EDITOR = """
import ctypes, tkinter as tk
user32 = ctypes.windll.user32
user32.CreateWindowExW.restype = user32.GetFocus.restype = ctypes.c_void_p
root = tk.Tk()
root.geometry("500x200+50+50")
root.attributes("-topmost", True)
root.update()
CHILD_VISIBLE_MULTILINE = 0x50000004
box = ctypes.c_void_p(user32.CreateWindowExW(
    0, "EDIT", "", CHILD_VISIBLE_MULTILINE, 0, 0, 500, 200,
    ctypes.c_void_p(root.winfo_id()), None, None, None))
def report():
    text = ctypes.create_unicode_buffer(1000)
    user32.GetWindowTextW(box, text, 1000)
    print(ascii((user32.GetFocus() == box.value, text.value)), flush=True)
    root.after(100, report)
root.after(300, root.focus_force)
root.after(600, lambda: user32.SetFocus(box))
report()
root.mainloop()
"""

# Reads the clipboard a second after being told to paste, as a busy program may.
SLOW_EDITOR = EDITOR.replace(
    "root.after(300,",
    """def paste(event):
    root.after(1000, lambda: box.insert("end", root.clipboard_get()))
    return "break"
box.bind("<<Paste>>", paste)
root.after(300,""",
)


class Editor:
    def __init__(self, program=EDITOR):
        self.process = subprocess.Popen(
            [sys.executable, "-c", program], stdout=subprocess.PIPE, text=True
        )
        self.lines = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            self.lines.put(line)

    def wait_for(self, expected, timeout=10):
        end, seen = time.monotonic() + timeout, None
        while time.monotonic() < end:
            try:
                seen = eval(self.lines.get(timeout=1))
            except queue.Empty:
                continue
            if seen == expected:
                return
        raise AssertionError(f"wanted {expected}, last saw {seen}")


class Microphone:
    def __init__(self, name="", stay_on=False, way=""):
        self.way = way

    def set_way(self, way):
        self.way = way

    def start(self, on_audio):
        on_audio(speech(2))

    def stop(self):
        pass

    finish = prepare = stop


class Engine:
    def transcribe(self, audio, language, names=()):
        return "kal meeting hai, कल"


@pytest.fixture
def editor():
    e = Editor()
    e.wait_for((True, ""))
    yield e
    e.process.kill()


@pytest.fixture
def standard_editor():
    e = Editor(STANDARD_EDITOR)
    e.wait_for((True, ""))
    yield e
    e.process.kill()


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCIVOX_HOME", str(tmp_path))
    monkeypatch.setattr(app_module, "Microphone", Microphone)
    monkeypatch.setattr(ModelStore, "install", lambda self, spec, progress=None: tmp_path)
    defaults = tuple(
        (lambda *a: Engine()) if d is engines.create else d
        for d in app_module.Dictation.__init__.__defaults__
    )
    monkeypatch.setattr(app_module.Dictation.__init__, "__defaults__", defaults)
    running = app_module.App(Settings(auto_upgrade=False))
    thread = threading.Thread(target=running.run, daemon=True)
    thread.start()
    wait_until(lambda: running.state == "ready" and running.icon is not None)
    time.sleep(1)
    yield running
    running.icon.stop()
    thread.join(10)
    assert not thread.is_alive()


def wait_until(condition, timeout=15):
    end = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.05)


def on_screen(state):
    """Whether the status pill's dot for this state can be seen."""
    from PIL import ImageGrab

    screen = ImageGrab.grab().convert("RGB")
    width, height = screen.size
    bottom = screen.crop((0, height - 200, width, height))
    wanted = app_module.COLOURS[state]
    rgb = tuple(int(wanted[i : i + 2], 16) for i in (1, 3, 5))
    colours = (c for _, c in bottom.getcolors(maxcolors=1 << 24))
    return any(max(abs(a - b) for a, b in zip(rgb, c)) <= 14 for c in colours)


@pytest.mark.parametrize("win_first", [False, True])
def test_hold_speak_release_pastes(app, editor, win_first):
    from pynput.keyboard import Controller, Key

    keyboard = Controller()
    keys = [Key.cmd, Key.ctrl] if win_first else [Key.ctrl, Key.cmd]
    assert not on_screen("recording")
    for key in keys:
        keyboard.press(key)
    wait_until(lambda: app.state == "recording")
    time.sleep(0.5)
    assert on_screen("recording")
    for key in reversed(keys):
        keyboard.release(key)
    # The editor still has the focus: neither the pill nor the Start menu took it.
    editor.wait_for((True, "kal meeting hai, कल "))
    wait_until(lambda: app.state == "ready")


def test_press_once_to_start_and_again_to_stop(app, editor):
    from pynput.keyboard import Controller, Key

    menu = {str(i): i for i in app.icon.menu.items}
    menu["Press Ctrl+Win to start, and again to stop"](app.icon)
    wait_until(lambda: app.state == "ready")
    keyboard = Controller()

    def press():
        with keyboard.pressed(Key.ctrl, Key.cmd):
            time.sleep(0.1)

    press()
    wait_until(lambda: app.state == "recording")
    time.sleep(0.5)
    assert app.state == "recording"  # letting go did not stop it
    press()
    editor.wait_for((True, "kal meeting hai, कल "))


def test_phrases_are_pasted_while_still_recording(app, editor, monkeypatch):
    from pynput.keyboard import Controller, Key

    def talk(on_audio):
        def run():
            sound = np.concatenate([speech(3), noise(1.5)])
            for i in range(0, len(sound), 800):
                on_audio(sound[i : i + 800])
                time.sleep(0.05)

        threading.Thread(target=run, daemon=True).start()

    monkeypatch.setattr(app.dictation.microphone, "start", talk)
    menu = {i.text: i for i in app.icon.menu.items}  # `str` adds what is inside a submenu
    experiments = {i.text: i for i in menu["Experiments"].submenu.items}
    experiments["Paste while I speak (press Ctrl+Win to start and to stop)"](app.icon)
    wait_until(lambda: app.state == "ready" and app.dictation.paste_phrase is not None)
    keyboard = Controller()

    def press():
        with keyboard.pressed(Key.ctrl, Key.cmd):
            time.sleep(0.1)

    press()
    editor.wait_for((True, "kal meeting hai, कल "))
    assert app.state == "recording"  # the paste did not end it
    press()
    wait_until(lambda: app.state == "ready")
    time.sleep(0.5)
    editor.wait_for((True, "kal meeting hai, कल "))  # and nothing came twice


def colour_near(place, wanted):
    """Whether this colour can be seen just after the text cursor."""
    from PIL import ImageGrab

    left, top, height = place
    area = ImageGrab.grab((left + 4, top, left + 60, top + height)).convert("RGB")
    rgb = tuple(int(wanted[i : i + 2], 16) for i in (1, 3, 5))
    colours = area.getcolors(maxcolors=1 << 24)
    return any(max(abs(a - b) for a, b in zip(rgb, c)) <= 40 for _, c in colours)


def test_a_slow_program_does_not_get_what_was_copied_before(app):
    import pyperclip

    pyperclip.copy("my password")
    editor = Editor(SLOW_EDITOR)
    try:
        editor.wait_for((True, ""))
        time.sleep(1)  # Windows is still bringing it to the front
        assert app.paster.paste("one ")
        editor.wait_for((True, "one "))
    finally:
        editor.process.kill()


MIXED = "Hello, it's 5 o'clock. कल मीटिंग है। நாளைக்கு പാർക്കലാം 😀 " * 8


def test_typed_words_arrive_whole_and_in_order(app, standard_editor):
    import pyperclip

    pyperclip.copy("mine")
    time.sleep(1)
    for part in re.findall(".{1,40}", MIXED):
        assert app.paster.type(part)
    standard_editor.wait_for((True, MIXED))
    assert pyperclip.paste() == "mine" and not app.hotkey.chord.down


def test_words_can_be_typed_into_a_browser(app, tmp_path):
    if not EDGE.exists():
        pytest.skip("no browser")
    page = tmp_path / "typing.html"
    page.write_text(
        "<title>empty</title><textarea autofocus rows=20 cols=60 "
        "oninput='document.title = value.length + value.slice(-9)'></textarea>"
    )
    options = [f"--user-data-dir={tmp_path / 'edge2'}", "--no-first-run", f"--app={page.as_uri()}"]
    process = subprocess.Popen([str(EDGE), *options])
    user32, title = ctypes.windll.user32, ctypes.create_unicode_buffer(300)

    def front():
        user32.GetWindowTextW(ctypes.c_void_p(user32.GetForegroundWindow()), title, 300)
        return title.value

    try:
        wait_until(lambda: front().startswith("empty"), timeout=20)
        time.sleep(1)
        text = "कल meeting है, " * 10 + "the end."
        for part in re.findall(".{1,40}", text):
            assert app.paster.type(part)
        wait_until(lambda: front().startswith(f"{len(text)} the end."))
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)


def test_enter_keeps_a_waiting_mark_out_of_the_next_message(app, editor, monkeypatch):
    from pynput.keyboard import Controller, Key

    monkeypatch.setattr(Engine, "transcribe", lambda *a: "It works.")
    sent = threading.Event()

    def talk(on_audio):
        def say(sound):
            for i in range(0, len(sound), 800):
                on_audio(sound[i : i + 800])
                time.sleep(0.05)

        def run():
            say(np.concatenate([speech(3), noise(0.9)]))
            sent.wait(10)
            say(np.concatenate([speech(3), noise(2)]))

        threading.Thread(target=run, daemon=True).start()

    monkeypatch.setattr(app.dictation.microphone, "start", talk)
    app._change(paste_phrases="on", mode="toggle")
    wait_until(lambda: app.state == "ready" and app.dictation.paste_phrase is not None)
    app.dictation.start(app.language)
    editor.wait_for((True, "It works"))
    Controller().tap(Key.enter)
    editor.wait_for((True, "It works\n"))
    sent.set()
    editor.wait_for((True, "It works\nIt works. "))
    app.dictation.stop()
    wait_until(lambda: app.state == "ready")


def test_enter_is_pressed_after_a_silence(app, editor, monkeypatch):
    monkeypatch.setattr(Engine, "transcribe", lambda *a: "It works.")

    def talk(on_audio):
        def run():
            sound = np.concatenate([speech(3), noise(5)])
            for i in range(0, len(sound), 800):
                on_audio(sound[i : i + 800])
                time.sleep(0.05)

        threading.Thread(target=run, daemon=True).start()

    monkeypatch.setattr(app.dictation.microphone, "start", talk)
    app._send_after(2)
    wait_until(lambda: app.state == "ready" and app.dictation.send_after == 2)
    app.dictation.start(app.language)
    editor.wait_for((True, "It works. \n"))
    time.sleep(2.5)
    app.dictation.stop()
    wait_until(lambda: app.state == "ready")
    time.sleep(0.5)
    while not editor.lines.empty():
        editor.lines.get()
    editor.wait_for((True, "It works. \n"))  # only once


def test_words_to_come_are_shown_at_the_cursor(app, standard_editor, monkeypatch):
    editor = standard_editor

    def talk(on_audio):
        def run():
            sound = np.concatenate([speech(6), noise(1.5)])
            for i in range(0, len(sound), 800):
                on_audio(sound[i : i + 800])
                time.sleep(0.05)

        threading.Thread(target=run, daemon=True).start()

    place = caret.find()
    assert place is not None and 50 <= place[0] < 550 and 50 <= place[1] < 300
    assert not colour_near(place, overlay.BACK)
    monkeypatch.setattr(app.dictation.microphone, "start", talk)
    app._switch_at_cursor()
    wait_until(lambda: app.state == "ready" and app.dictation.only_new_words)
    app.dictation.start(app.language)
    editor.wait_for((True, "kal meeting hai, "))  # the last word is not safe yet
    wait_until(lambda: colour_near(caret.find(), overlay.BACK), timeout=3)
    editor.wait_for((True, "kal meeting hai, कल "))
    wait_until(lambda: not colour_near(caret.find(), overlay.BACK), timeout=3)
    assert caret.find()[0] > place[0]
    app.dictation.stop()
    wait_until(lambda: app.state == "ready")


def test_the_cursor_is_found_in_a_browser(tmp_path):
    """Browsers draw their own, and only tell accessibility programs where it is."""
    if not EDGE.exists():
        pytest.skip("no browser")
    page = tmp_path / "page.html"
    page.write_text("<textarea autofocus rows=20 cols=60>hello</textarea>")
    options = [f"--user-data-dir={tmp_path / 'edge'}", "--no-first-run", "--window-size=700,500"]
    process = subprocess.Popen([str(EDGE), *options, f"--app={page.as_uri()}"])
    ctypes.windll.ole32.CoInitialize(None)
    try:
        wait_until(lambda: caret.find() is not None, timeout=20)
    finally:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)


def test_tap_explains_itself(app, editor, monkeypatch):
    monkeypatch.setattr(Microphone, "start", lambda self, on_audio: on_audio(speech(0.1)))
    said = []
    monkeypatch.setattr(app, "_say", lambda line, *rest, **options: said.append(line))
    app.dictation.start(app.language)
    app.dictation.stop()
    assert any("too short" in line for line in said)


# Opens the real window, types a name into it and saves.
NAMES_WINDOW = """
import tkinter as tk
from src.dictation import names_window

def parts(widget):
    yield widget
    for child in widget.winfo_children():
        yield from parts(child)

def fill_in(window):
    box = next(w for w in parts(window) if isinstance(w, tk.Text))
    box.insert("end", "\\nरोहन")
    save = next(w for w in parts(window) if isinstance(w, tk.Button) and w["text"] == "Save")
    save.invoke()

mainloop = tk.Tk.mainloop
tk.Tk.mainloop = lambda self, n=0: (self.after(300, fill_in, self), mainloop(self, n))
names_window.main()
"""


def test_my_names(app, monkeypatch):
    run = subprocess.run
    monkeypatch.setattr(
        app_module.subprocess,
        "run",
        lambda command, **options: run([sys.executable, "-c", NAMES_WINDOW], **options),
    )
    app.vocabulary.set_my_names(["Rohan Deshpande"])
    {str(i): i for i in app.icon.menu.items}["My names..."](app.icon)
    wait_until(lambda: app.vocabulary.my_names() == ["Rohan Deshpande", "रोहन"])


def test_microphone_test_is_applied(app, monkeypatch):
    lost = {"": [0.6, 0.6, 0.7], "wasapi": [0.6, 0.6, 0.6], "raw": [0.1, 0.1, 0.1]}
    monkeypatch.setattr(app, "_ask", lambda *a, **k: {"lost": lost})
    {str(i): i for i in app.icon.menu.items}["Test the microphone..."](app.icon)
    wait_until(lambda: app.dictation.microphone.way == "raw")
    saved = Settings.load()
    assert (saved.microphone_way, saved.microphone_fade) == ("raw", 0.1)


# Opens the real window and presses "Copy".
RECORDING_WINDOW = """
import tkinter as tk
from src.dictation import recording_window

def parts(widget):
    yield widget
    for child in widget.winfo_children():
        yield from parts(child)

def copy(window):
    box = next(w for w in parts(window) if isinstance(w, tk.Text))
    assert "meeting" in box.get("1.0", "end")
    next(w for w in parts(window) if isinstance(w, tk.Button) and w["text"] == "Copy").invoke()

mainloop = tk.Tk.mainloop
tk.Tk.mainloop = lambda self, n=0: (self.after(300, copy, self), mainloop(self, n))
recording_window.main()
"""


def test_what_was_written_for_a_recent_recording(app, editor, monkeypatch):
    import pyperclip
    from pynput.keyboard import Controller, Key

    with Controller().pressed(Key.ctrl, Key.cmd):
        wait_until(lambda: app.state == "recording")
        time.sleep(0.5)
    editor.wait_for((True, "kal meeting hai, कल "))
    wait_until(lambda: app.state == "ready")
    pyperclip.copy("something else")
    run = subprocess.run
    monkeypatch.setattr(
        app_module.subprocess,
        "run",
        lambda command, **options: run([sys.executable, "-c", RECORDING_WINDOW], **options),
    )
    menu = {i.text: i for i in app.icon.menu.items}
    newest = menu["Recent recordings"].submenu.items[0]
    assert "kal meeting hai" in newest.text
    {i.text: i for i in newest.submenu.items}["See what Locivox wrote..."](app.icon)
    wait_until(lambda: pyperclip.paste() == "kal meeting hai, कल")
