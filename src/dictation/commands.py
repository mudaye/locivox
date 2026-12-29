"""
Spoken instructions to Locivox itself, such as "switch to Tamil".

They are always English, and always heard by an English model, whichever language is
being dictated. A dictation is an instruction only if all of it is one, so "we should
switch to Tamil" is typed as usual. What people might well dictate word for word, such
as "what are the settings?", also has to start with "Locivox".
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from src.dictation.catalog import LANGUAGES, SPOKEN, resolve
from src.dictation.settings import Settings
from src.dictation.text import sound

LONGEST = 6.0  # seconds; no instruction takes longer to say
# Words for the English model to expect.
HINTS = ("English", "Hindi", "Marathi", "Hinglish", "Gujarati", "Kannada", "Tamil")


@dataclass(frozen=True)
class Command:
    kind: str  # change | undo | settings | help
    changes: Dict[str, str] = field(default_factory=dict)  # setting -> new value


# The models hear "Hinglish" and "Minglish" as "English", so those have other names too.
_LANGUAGE_NAMES = {
    "indian english": "english",
    "an english": "english",
    "mixed hindi": "hinglish",
    "hindi mixed": "hinglish",
    "hindi english": "hinglish",
    "hindi and english": "hinglish",
    "hindi with english": "hinglish",
    "mixed marathi": "minglish",
    "marathi mixed": "minglish",
    "marathi english": "minglish",
    "marathi and english": "minglish",
    "marathi with english": "minglish",
    # How the small English model wrote these when it misheard them.
    "canada": "kannada",
    "tunnel": "tamil",
    "tumble": "tamil",
    "tumbl": "tamil",
    "tummel": "tamil",
    **{name: name for name in SPOKEN},
}


def _language(words: str) -> Optional[str]:
    if words in _LANGUAGE_NAMES:
        return _LANGUAGE_NAMES[words]
    mixed = re.fullmatch(r"(mix(?:ed)? )?(\w+)( mixed| and english| with english| english)?", words)
    if mixed is None:
        return None
    heard = sound(mixed[2])
    scores = {
        name: difflib.SequenceMatcher(None, heard, sound(name), False).ratio()
        for name in SPOKEN
        if heard[:1] == sound(name)[:1]
    }
    best = max(scores, key=scores.__getitem__, default="")
    if not best or scores[best] < 0.72:
        return None
    if mixed[1] or mixed[3]:
        return {"hindi": "hinglish", "marathi": "minglish"}.get(best)
    return best


def _is_locivox(words: str) -> bool:
    """The name is misheard differently each time: "Lo Civics", "Lizzie Vox", "Losbox"."""
    heard, name = sound(words), sound("Locivox")
    return difflib.SequenceMatcher(None, heard, name, False).ratio() >= 0.62


_SWITCH = re.compile(
    r"(?:(?:s?witch|switched|twitch|change|changed) to|(?:\w+ )?(?:the |my )?language to) (.+)"
)
_SWITCH_NAMED = re.compile(
    r"(?:write in|type in|speak|speak in|use|listen for|listen to|listen in) (.+)"
)
_SCRIPT = re.compile(r"(?:\w+ in|use|switch to|change to) (.+?) (?:script|letters|alphabet)")
_LATIN = ("latin", "roman", "english", "the latin", "the english", "the roman")
_OWN = ("its own", "their own", "the original", "original", "native", "the native", "own")
_UNDO = re.compile(r"(?:undo|undue|and do|i do)(?: that| it)?|(?:go|switch|change) (?:it )?back")
_OFF = re.compile(r"(?:turn|turned|switch|switched) off (?:the )?voice (?:commands?|control)")

_QUESTION = re.compile(
    r"(?:(?:what|which)(?:s| is| are)?|show(?: me)?|tell me)"
    r"(?: the| my| your| all)*(?: current)?( dictation| detition| decision| voice)? settings?"
    r"(?: now)?"
)
_QUESTION_NAMED = re.compile(
    r"(?:what|which)(?:s| is)?(?: the| my| your)?(?: current)? (?:language|script|mode|model)"
    r"(?: is| are| am| this| that| it| you| i| on| in| now| set| using| active| selected)*"
)
_HELP_NAMED = re.compile(r"help(?: me)?|what can (?:i|you) (?:say|do)|(?:what|which) commands.*")

_NAMED_CHANGES: Tuple[Tuple["re.Pattern", Dict[str, str]], ...] = (
    (
        re.compile(r"(?:keep|leave|turn|switch) (?:the )?(?:microphone|mic|mike) on"),
        {"microphone_stays_on": "on"},
    ),
    (
        re.compile(
            r"(?:turn|switch|turned) (?:the )?(?:microphone|mic|mike) off"
            r"|(?:turn|switch|turned) off (?:the )?(?:microphone|mic|mike)"
            r"|(?:do not|dont) keep (?:the )?(?:microphone|mic|mike) on"
        ),
        {"microphone_stays_on": "off"},
    ),
    (re.compile(r"(?:use )?hold(?: the keys?)? to (?:talk|speak|dictate)"), {"mode": "hold"}),
    (
        re.compile(r"(?:use )?press(?: the keys?)? to (?:talk|speak|dictate|start)"),
        {"mode": "toggle"},
    ),
)


def _instruction(words: str, settings: Settings, named: bool, can_undo: bool) -> Optional[Command]:
    if can_undo and _UNDO.fullmatch(words):
        return Command("undo")
    if _OFF.fullmatch(words):
        return Command("change", {"voice_commands": "off"})

    match = _SCRIPT.fullmatch(words)
    if match:
        if match[1] in _LATIN:
            return Command("change", {"script": "latin"})
        if match[1] in _OWN and settings.language != "english":
            return Command("change", {"script": "devanagari"})
        language = _language(match[1])
        if language is None or language == "english":
            return None
        # In Hinglish, "write in Hindi script" is about the script, not about leaving Hinglish.
        if LANGUAGES[language].code == LANGUAGES[settings.language].code:
            return Command("change", {"script": "devanagari"})
        return Command("change", {"language": language, "script": "devanagari"})

    match = _SWITCH.fullmatch(words) or (_SWITCH_NAMED.fullmatch(words) if named else None)
    if match:
        language = _language(match[1])
        return Command("change", {"language": language}) if language else None

    match = _QUESTION.fullmatch(words)
    if match and (named or match[1]):
        return Command("settings")
    if not named:
        return None
    if _QUESTION_NAMED.fullmatch(words):
        return Command("settings")
    if _HELP_NAMED.fullmatch(words):
        return Command("help")
    for pattern, changes in _NAMED_CHANGES:
        if pattern.fullmatch(words):
            return Command("change", dict(changes))
    return None


def understand(heard: str, settings: Settings, can_undo: bool = False) -> Optional[Command]:
    """The instruction in what the English model heard, or None if it is to be typed."""
    plain = re.sub(r"[^a-z ]", "", heard.lower().replace("-", " "))
    words: List[str] = plain.split()
    if words and words[-1] in ("please", "now"):
        words = words[:-1]
    for size in range(min(4, len(words))):
        before = " ".join(words[:size])
        named = bool(size) and _is_locivox(re.sub(r"^(hey|hi|ok|okay) ", "", before))
        if size and not named and before not in ("please", "okay", "ok"):
            continue
        rest = words[size:]
        if named and rest[0] == "please":
            rest = rest[1:]
        command = _instruction(" ".join(rest), settings, named, can_undo)
        if command:
            return command
    return None


def describe_language(settings: Settings) -> str:
    language = LANGUAGES[resolve(settings.language, settings.script)]
    if settings.language == "english":
        return "Indian English"
    name = LANGUAGES[settings.language].name
    return f"{name}, in {'Latin letters' if language.latin else language.script}"


HELP = (
    'Say "switch to Tamil", "write in Tamil script", "write in Latin letters" or "undo". '
    'Or start with "Locivox": "what are the settings?", "keep the microphone on".'
)
