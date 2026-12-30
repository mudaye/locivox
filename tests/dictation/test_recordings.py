import sys
from types import SimpleNamespace

import numpy as np
import pytest

from src.dictation import app as app_module
from src.dictation import recordings
from src.dictation.audio import RATE, load_wav
from src.dictation.recordings import Recording, Recordings
from src.dictation.settings import Settings
from tests.dictation.test_audio import noise, speech
from tests.dictation.test_commands import app  # noqa: F401
from tests.dictation.test_dictation import world  # noqa: F401


class Menu(tuple):
    SEPARATOR = "-"

    def __new__(cls, *items):
        return super().__new__(cls, items)


def recent(app):  # noqa: F811
    """What is under "Recent recordings": the recordings, and how many to keep."""
    item = lambda text, action, **more: (text, action, more)  # noqa: E731
    entries = app._menu(SimpleNamespace(MenuItem=item, Menu=Menu))
    inside = next(e[1] for e in entries if e[0] == "Recent recordings")
    split = inside.index("-")
    return inside[:split], {e[0]: e for e in inside[split + 1][1]}


def test_only_so_many_are_kept():
    kept = Recordings(3)
    for number in range(5):
        kept.add(Recording("english", speech(1), str(number)))
    assert [r.text for r in kept.newest_first()] == ["4", "3", "2"]
    kept.keep(1)
    assert [r.text for r in kept.newest_first()] == ["4"]


def test_long_ones_push_out_the_oldest_but_never_the_newest(monkeypatch):
    monkeypatch.setattr(recordings, "LONGEST", 10)
    kept = Recordings(10)
    for seconds in (4, 4, 4):
        kept.add(Recording("english", speech(seconds)))
    assert len(kept.newest_first()) == 2
    kept.add(Recording("english", speech(12)))
    assert [r.seconds for r in kept.newest_first()] == [12]


def test_older_ones_take_half_the_memory_and_sound_the_same():
    kept, sound = Recordings(2), speech(1)
    kept.add(Recording("english", sound))
    kept.add(Recording("english", speech(1)))
    older = kept.newest_first()[1]
    assert older.sound.nbytes == sound.nbytes / 2
    assert np.abs(older.audio - np.clip(sound, -1, 1)).max() < 1e-4


def test_each_is_kept_with_its_text(world):  # noqa: F811
    world.dictation.recordings.keep(10)
    world.dictate(speech(2))
    world.dictate(noise(2))
    world.dictation.on_command = lambda text: True
    world.dictate(speech(3))
    found = [(r.text, r.command, r.seconds) for r in world.dictation.recordings.newest_first()]
    assert found == [("", True, 3), ("", False, 2), ("hello there", False, 2)]


def test_one_that_failed_is_kept(world):  # noqa: F811
    world.dictate(speech(1))
    world.dictation._engine.transcribe = lambda *a: 1 / 0
    world.dictate(speech(2))
    assert world.states[-1] == "error"
    assert [r.seconds for r in world.dictation.recordings.newest_first()] == [2]


def test_phrases_pasted_while_speaking_are_all_in_the_text(world):  # noqa: F811
    world.dictation.paste_phrase = lambda text, space=True: True
    world.dictate(np.concatenate([speech(3), noise(1.5), speech(3)]))
    kept = world.dictation.recordings.newest_first()[0]
    assert kept.text == world.dictation.last.text and kept.seconds == 7.5


def test_pick_an_older_one_from_the_tray(app, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(app_module.os, "startfile", lambda file: None, raising=False)
    app.say("Tea & biscuits.")
    app.say("The second one, which goes on for longer than fits in a menu.")
    entries, _ = recent(app)
    assert entries[0][0].endswith("s: The second one, which goes on for longer...")
    sign = "&&" if sys.platform == "win32" else "&"
    assert entries[1][0].endswith(f"s: Tea {sign} biscuits.")
    folder = app_module.paths.data_dir() / "recordings"
    assert not folder.exists()  # nothing is saved unasked
    older = app.dictation.recordings.newest_first()[1]
    dict(e[:2] for e in entries[1][1])["Save and play"]()
    (file,) = folder.iterdir()
    assert len(load_wav(file)) == len(older.sound) + RATE

    asked = []
    monkeypatch.setattr(app, "_ask", lambda window, request: asked.append((window, request)))
    monkeypatch.setattr(app_module.threading.Thread, "start", lambda self: self.run())
    dict(e[:2] for e in entries[1][1])["See what Locivox wrote..."]()
    assert asked[0][0] == "recording_window" and asked[0][1]["text"] == "Tea & biscuits."
    assert asked[0][1]["about"].endswith("Indian English")


def test_choose_how_many_to_keep(app):  # noqa: F811
    for _ in range(12):
        app.say("Hello there.")
    entries, choices = recent(app)
    assert len(entries) == 10 and choices["The last 10"][2]["checked"](None)
    choices["Only the last one"][1]()
    entries, choices = recent(app)
    assert len(entries) == 1 and choices["Only the last one"][2]["checked"](None)
    assert Settings.load().keep_recordings == 1


def test_number_to_keep_has_limits():
    assert Settings().change("keep_recordings", "7").keep_recordings == 7
    for wrong in ("0", "51", "many"):
        with pytest.raises(ValueError):
            Settings().change("keep_recordings", wrong)
