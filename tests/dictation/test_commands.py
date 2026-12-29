import pytest

from src.dictation import app as app_module
from src.dictation import engines
from src.dictation.commands import understand
from src.dictation.settings import Settings
from src.dictation.store import ModelStore
from tests.dictation.test_audio import speech


def heard(text, can_undo=False, **settings):
    command = understand(text, Settings(**settings), can_undo)
    return command and (command.changes or command.kind)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Switch to Gujarati.", {"language": "gujarati"}),
        ("Please change the language to Hindi.", {"language": "hindi"}),
        ("Switch to mixed Hindi.", {"language": "hinglish"}),
        ("Switch to Marathi and English", {"language": "minglish"}),
        ("Write in Latin letters.", {"script": "latin"}),
        ("Write in its own script.", {"script": "devanagari"}),
        ("Write in Tamil script.", {"script": "devanagari"}),
        ("Write in Hindi script.", {"language": "hindi", "script": "devanagari"}),
        ("Turn off voice commands.", {"voice_commands": "off"}),
        ("What are my dictation settings?", "settings"),
        ("Locivox, what are the current settings?", "settings"),
        ("Locivox, which language is on?", "settings"),
        ("Locivox, what can I say?", "help"),
        ("Locivox, write in Kannada.", {"language": "kannada"}),
        ("Locivox, keep the microphone on.", {"microphone_stays_on": "on"}),
        ("Locivox, don't keep the microphone on.", {"microphone_stays_on": "off"}),
        ("Hey Locivox, press to talk", {"mode": "toggle"}),
    ],
)
def test_commands(text, expected):
    assert heard(text, language="tamil") == expected


# As the small English model really wrote them, from synthetic voices.
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Switch to tunnel.", {"language": "tamil"}),
        ("Switch to Mix Marathi.", {"language": "minglish"}),
        ("What are my decision settings?", "settings"),
        ("Lucivok switched to Canada.", {"language": "kannada"}),
        ("Lizzie Vox switched to Marty.", {"language": "marathi"}),
        ("Locivox switch to handy.", {"language": "hindi"}),
        ("Ting the language to English.", {"language": "english"}),
        ("Write in Tumbl script.", {"language": "tamil", "script": "devanagari"}),
        ("Lo Civics, what are the current settings?", "settings"),
        ("Osives, what are the current settings?", "settings"),
        ("Blue Sidox, which language is on?", "settings"),
    ],
)
def test_misheard_commands(text, expected):
    assert heard(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Locivox",
        "Locivox is working well today.",
        "We should switch to Hindi for the meeting.",
        "Switch to Tamil and then send it to me.",
        "Switch to the main branch.",
        "Switch to Spanish.",
        "Please switch to the other account.",
        "Can you change the language to simple English?",
        "I want to write in English.",
        "Write in English.",
        "Write in short sentences.",
        "What are the current settings?",
        "What are the current settings of the server?",
        "Keep the microphone on.",
        "What can I say?",
        "Undo that.",
    ],
)
def test_ordinary_speech_is_typed(text):
    assert heard(text, language="tamil") is None


def test_undo_only_right_after_a_command():
    assert heard("Undo that.", can_undo=True) == "undo"
    assert heard("Undo the last change in the file.", can_undo=True) is None


def test_hinglish_keeps_its_language_when_its_script_changes():
    assert heard("Write in Hindi script", language="hinglish") == {"script": "devanagari"}


@pytest.fixture
def app(monkeypatch, tmp_path):
    """The whole app but for the tray, keys, screen, microphone and models."""
    monkeypatch.setenv("LOCIVOX_HOME", str(tmp_path))
    monkeypatch.setattr(ModelStore, "install", lambda self, spec, progress=None: tmp_path)
    says = {}

    class Microphone:
        def __init__(self, *args):
            pass

        def start(self, on_audio):
            on_audio(speech(2))

        def stop(self):
            pass

        finish = prepare = stop

    class Engine:
        def transcribe(self, audio, language, names=()):
            return says["text"]

    monkeypatch.setattr(app_module, "Microphone", Microphone)
    defaults = tuple(
        (lambda *a: Engine()) if d is engines.create else d
        for d in app_module.Dictation.__init__.__defaults__
    )
    monkeypatch.setattr(app_module.Dictation.__init__, "__defaults__", defaults)
    running = app_module.App(Settings(auto_upgrade=False, voice_commands=True))
    running.shown, running.typed = [], []
    monkeypatch.setattr(running.overlay, "show", lambda text, *a, **k: running.shown.append(text))
    monkeypatch.setattr(running.paster, "paste", lambda text: running.typed.append(text) or True)

    def say(text):
        says["text"] = text
        running.toggle()
        running.toggle()
        running.dictation.wait()
        running.dictation.wait()  # a command asks for one more job
        return running.shown[-1]

    running.say = say
    yield running
    running.dictation.close()


def test_change_ask_and_undo_by_voice(app):
    assert app.say("Switch to Tamil.").startswith("Now: Tamil, in Latin letters.")
    assert app.language == "tamil-latin" and Settings.load().language == "tamil"
    assert app.say("Locivox, what are the settings?").startswith("Tamil, in Latin letters. ")
    app.say("Write in Tamil script.")
    assert app.language == "tamil"
    app.say("Undo.")
    assert app.language == "tamil-latin"
    assert app.typed == []
    app.say("Undo.")
    assert app.typed == ["Undo. "]


def test_asking_for_what_is_already_so(app):
    assert app.say("Switch to English.").startswith("Already: Indian English.")
    app.say("Undo.")
    assert app.typed == ["Undo. "]


def test_nothing_is_a_command_when_switched_off(app):
    assert "tray menu" in app.say("Turn off voice commands.")
    app.say("Switch to Tamil.")
    assert app.typed == ["Switch to Tamil. "]
    assert not Settings.load().voice_commands


def test_voice_commands_are_off_at_first():
    assert not Settings().voice_commands
