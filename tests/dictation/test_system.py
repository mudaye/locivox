import hashlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from src.dictation import store as store_module
from src.dictation.catalog import ModelSpec
from src.dictation.keyboard import Chord
from src.dictation.settings import Settings
from src.dictation.store import ModelStore, ModelUnavailable


class Keys:
    def __init__(self, mode="hold"):
        self.log = []
        self.time = 0.0
        self.chord = Chord(
            {"ctrl", "win"},
            mode,
            lambda: self.log.append("start"),
            lambda: self.log.append("stop"),
            lambda: self.log.append("cancel"),
            escape="esc",
            clock=lambda: self.time,
        )

    def play(self, moves):
        for move in moves.split():
            (self.chord.press if move[0] == "+" else self.chord.release)(move[1:])
        return self.log


@pytest.mark.parametrize(
    "moves, expected",
    [
        ("+ctrl +win -win -ctrl", ["start", "stop"]),
        ("+win +ctrl +ctrl +ctrl -win -ctrl", ["start", "stop"]),
        ("+ctrl +c -c -ctrl", []),
        ("+ctrl +win +left -left -win -ctrl", ["start", "cancel"]),
        ("+ctrl +win +esc -esc -win -ctrl", ["start", "cancel"]),
        ("+ctrl +win -win +win -win -ctrl", ["start", "stop"]),
        ("+shift +ctrl +win -win -ctrl -shift", []),
    ],
)
def test_hold(moves, expected):
    assert Keys().play(moves) == expected


def test_toggle():
    keys = Keys("toggle")
    assert keys.play("+ctrl +win -win -ctrl +h -h") == ["start"]
    assert keys.play("+ctrl +win -win -ctrl") == ["start", "stop"]


def test_releases_missed_while_the_screen_was_locked():
    keys = Keys()
    keys.play("+win +l")  # Windows locks the screen and hides both releases
    keys.time += 60
    assert keys.play("+ctrl +c -c -ctrl") == []
    assert keys.play("+ctrl +win -win -ctrl") == ["start", "stop"]


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCIVOX_HOME", str(tmp_path))
    return tmp_path


def test_settings_round_trip(home):
    assert Settings.load() == Settings()
    changed = Settings().change("time_limit", "1.5").change("save_clips", "on")
    changed = changed.change("language", "hinglish")
    changed.save()
    assert Settings.load() == changed
    assert changed.time_limit == 1.5 and changed.save_clips is True


@pytest.mark.parametrize(
    "name, value",
    [("language", "french"), ("nope", "1"), ("save_clips", "maybe"), ("time_limit", "0")],
)
def test_bad_settings_are_refused(name, value):
    with pytest.raises(ValueError):
        Settings().change(name, value)


BODY = b"model" * 1000


@pytest.fixture
def server(monkeypatch):
    options = {"sha": hashlib.sha256(BODY).hexdigest(), "status": 200}

    class Handler(BaseHTTPRequestHandler):
        def _headers(self):
            self.send_response(options["status"])
            self.send_header("X-Linked-Etag", f'"{options["sha"]}"')
            self.send_header("Content-Length", str(len(BODY)))
            self.end_headers()

        do_HEAD = _headers

        def do_GET(self):
            self._headers()
            self.wfile.write(BODY)

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    url = f"http://127.0.0.1:{httpd.server_port}/model.bin"
    options["spec"] = ModelSpec("m", "Model", "whisper-cpp", 1, 1, (("model.bin", url),))
    yield options
    httpd.shutdown()


def test_download(server, tmp_path):
    store = ModelStore(tmp_path)
    assert not store.installed(server["spec"])
    folder = store.install(server["spec"])
    assert (folder / "model.bin").read_bytes() == BODY
    assert store.installed(server["spec"])


@pytest.mark.parametrize("change", [{"sha": "0" * 64}, {"status": 404}])
def test_bad_download_is_not_kept(server, tmp_path, change):
    server.update(change)
    store = ModelStore(tmp_path)
    with pytest.raises(ModelUnavailable):
        store.install(server["spec"])
    assert not store.installed(server["spec"])
    assert not (tmp_path / "m" / "model.bin").exists()


def test_full_disk_is_reported(server, tmp_path, monkeypatch):
    usage = type("Usage", (), {"free": 0})
    monkeypatch.setattr(store_module.shutil, "disk_usage", lambda path: usage)
    with pytest.raises(ModelUnavailable, match="free"):
        ModelStore(tmp_path).install(server["spec"])
