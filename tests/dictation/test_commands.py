import pytest

from src.dictation import app as app_module
from src.dictation import engines
from src.dictation.catalog import SPOKEN
from src.dictation.commands import understand
from src.dictation.latin import in_latin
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
        "It is in Tamil script.",
        "I want to write in Tamil script.",
        "Change the English.",
        "Switch to finish the work.",
        "Please switch to the other account.",
        "Can you change the language to simple English?",
        "I want to write in English.",
        "Write in English.",
        "Write in short sentences.",
        "What are the current settings of the server?",
        "Keep the microphone on the table.",
        "Hold the dog.",
        "Hold the talk tomorrow.",
        "Write in the diary.",
        "Write in detail.",
        "Go right into the school.",
        "Which language is best for this?",
        "Muslims in India.",
        "Type that.",
        "Go to Canada.",
        "To Canada.",
        "Translate to Hindi.",
        "Welcome to Kannada.",
        "Which to choose.",
        "Much to do.",
        "Off to work.",
        "The voice of the people.",
        "What are his commands?",
        "Are the settings right?",
        "What can I say?",
        "Undo that.",
    ],
)
def test_ordinary_speech_is_typed(text):
    assert heard(text, language="tamil") is None


# What a real person's commands were heard as, when these were still typed.
@pytest.mark.parametrize(
    "text, expected",
    [
        ("Lossbox keep the microphone off.", {"microphone_stays_on": "off"}),
        ("Lossi walks, give the microphone off.", {"microphone_stays_on": "off"}),
        ("Muslims keep the microphone off.", {"microphone_stays_on": "off"}),
        ("Lussy walks old to talk.", {"mode": "hold"}),
        ("Hold to talk.", {"mode": "hold"}),
        ("Lossi walks old in talk.", {"mode": "hold"}),
        ("Hold to talk. Lossi walks old in talk.", {"mode": "hold"}),
        ("switch the tamil", {"language": "tamil"}),
        ("lose box what are the ceilings", "settings"),
        ("what are the settings", "settings"),
        ("white what right in dernagri", {"language": "hindi", "script": "devanagari"}),
        ("right into school script", None),  # in English there is no other script
        ("switch to malayalam", {"language": "malayalam"}),
        ("switch to malyadam", {"language": "malayalam"}),
    ],
)
def test_commands_as_a_real_person_was_heard(text, expected):
    assert heard(text) == expected


# The Hindi and Marathi models' version of the same commands, some with the start cut off.
@pytest.mark.parametrize(
    "text, expected",
    [
        ("स्विच टू मलियाला", {"language": "malayalam"}),
        ("पिच टू मलयालम", {"language": "malayalam"}),
        ("कुछ तु मराठी", {"language": "marathi"}),
        ("टू मराठी", {"language": "marathi"}),
        ("स्विच टू मराठी", {"language": "marathi"}),
        ("होल् टू तॉप", {"mode": "hold"}),
        ("टर्न ऑफ वॉइस कमड", {"voice_commands": "off"}),
        ("टर्न ऑफ व्हॉइस कमांडस", {"voice_commands": "off"}),
        ("किप थे मायक्रोफोन ऑफ", {"microphone_stays_on": "off"}),
        ("व्हाट ऑरथे सेटिंग्स", "settings"),
        ("कुछ तो बोलो", None),
        ("कल मीटिंग है", None),
        ("मुझे मराठी आती है", None),
        ("माइक्रोफोन कहाँ है", None),
        ("ऐकू येतय का", None),
    ],
)
@pytest.mark.parametrize("code", ["hi", "mr"])
def test_commands_as_the_indian_models_hear_them(text, expected, code):
    assert heard(in_latin(text, code)) == expected


def test_own_script_as_a_real_person_was_heard():
    assert heard("right into school script", language="marathi") == {"script": "devanagari"}
    assert heard("what right in dernagri", language="minglish") == {"script": "devanagari"}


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
    assert app.say("Undo.") == "There is nothing to undo."


def test_nothing_is_a_command_when_switched_off(app):
    assert "tray menu" in app.say("Turn off voice commands.")
    app.say("Switch to Tamil.")
    assert app.typed == ["Switch to Tamil. "]
    assert not Settings.load().voice_commands


@pytest.mark.parametrize("language", [name for name in SPOKEN if name != "english"])
def test_every_language_can_be_asked_for(language):
    assert heard(f"Switch to {language}.") == {"language": language}


def test_ordinary_words_are_not_the_newer_languages():
    for word in ("body", "word", "order", "door", "stay", "Sunday", "center", "camera", "nearly"):
        assert heard(f"Switch to {word}.") is None
    assert heard("To or do.") is None


def test_a_language_with_only_its_own_script_says_so(app):
    assert app.say("Switch to Bodo.").startswith("Now: Bodo, in Devanagari only.")
    assert app.say("Switch to Telugu.").startswith("Now: Telugu, in Latin letters.")


def test_tray_menu_keeps_the_later_languages_together(app):
    from types import SimpleNamespace

    class Menu(tuple):
        SEPARATOR = "-"

        def __new__(cls, *items):
            return super().__new__(cls, items)

    def menu():
        item = lambda text, action, **more: (text, action, more)  # noqa: E731
        return list(app._menu(SimpleNamespace(MenuItem=item, Menu=Menu)))

    names = [entry[0] for entry in menu()]
    assert "Tamil" in names and "Telugu" not in names
    more = next(entry[1] for entry in menu() if entry[0] == "More languages")
    assert len(more) == 16 and "Kashmiri (experimental)" in [entry[0] for entry in more]
    next(entry for entry in more if entry[0] == "Sindhi (experimental)")[1]()
    assert app.settings.language == "sindhi"
    chosen = next(entry for entry in menu() if entry[0] == "Sindhi (experimental)")
    assert chosen[2]["checked"](None)
    script = next(entry for entry in menu() if entry[0].startswith("Write Sindhi"))
    assert not script[2]["visible"]


def test_voice_commands_are_off_at_first():
    assert not Settings().voice_commands


def test_missing_language_is_explained(app):
    answer = app.say("Switch to Bhojpuri.")
    assert answer.startswith("Bhojpuri is not available.") and "Kannada" in answer
    assert app.language == "english" and app.typed == []


def test_words_of_a_command_can_be_typed_after_all(app):
    app.say("Switch to Tamil.")
    app.say("Type that.")
    assert app.typed == ["Switch to Tamil. "] and app.language == "english"
    app.say("Type that.")
    assert app.typed[-1] == "Type that. "


def test_possible_command_is_typed_with_a_hint(app):
    assert 'I heard: "Keep a microphone off."' in app.say("Keep a microphone off.")
    assert app.typed == ["Keep a microphone off. "]
    assert app.say("See you tomorrow.") == "See you tomorrow."


def test_undo_after_a_question(app):
    app.say("What are the settings?")
    assert app.say("Undo.") == "There is nothing to undo."


def test_what_was_heard_can_be_copied(app, monkeypatch):
    import pyperclip

    copied = []
    monkeypatch.setattr(pyperclip, "copy", copied.append)
    app.say("Keep a microphone off.")
    app.say("See you tomorrow.")
    app.say("Switch to Tamil.")
    app._copy_heard()
    assert copied == ["Keep a microphone off.\nSee you tomorrow."]


def test_keeping_the_microphone_on_is_suggested_once(app):
    # The fake recordings all begin in the middle of speech.
    shown = [app.say("See you tomorrow.") for _ in range(5)]
    assert [i for i, text in enumerate(shown) if "Keep the microphone on" in text] == [2]
    assert not Settings.load().microphone_advice and not Settings.load().microphone_stays_on
