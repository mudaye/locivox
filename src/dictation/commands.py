"""
Spoken instructions to Locivox itself, such as "switch to Tamil".

They are always English, and heard by an English model whichever language is being
dictated. The model for that language gets a second try: to the Hindi one, an Indian accent
is no obstacle, and "स्विच टू मराठी" is easy to turn back into English.

A dictation is an instruction only if all of it is one, so "we should switch to Tamil" is
typed as usual. They may start with "Locivox", but only the few that
people might well dictate word for word, such as "write in Hindi", have to: many cannot
say the name so that a model hears it. For the rest, "type that" brings the words back.
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from src.dictation.catalog import FIRST, LANGUAGES, SPOKEN, has_scripts, resolve
from src.dictation.settings import Settings
from src.dictation.text import sound

LONGEST = 8.0  # seconds; time to say it twice
# Words for the English model to expect.
# The languages left out were not heard any better with one.
HINTS = (
    *("English", "Hindi", "Marathi", "Hinglish", "Gujarati", "Kannada", "Tamil", "Bengali"),
    *("Telugu", "Malayalam", "Punjabi", "Konkani", "Nepali", "Odia", "Bodo", "Manipuri"),
    *("Sindhi", "Kashmiri"),
)


@dataclass(frozen=True)
class Command:
    kind: str  # change | undo | type | settings | help | missing
    changes: Dict[str, str] = field(default_factory=dict)  # setting -> new value
    language: str = ""  # the one asked for, if it is missing


# The models hear "Hinglish" and "Minglish" as "English", so those have other names too.
_LANGUAGE_NAMES = {
    "indian english": "english",
    "an english": "english",
    "mixed hindi": "hinglish",
    "hindi mixed": "hinglish",
    "hindi english": "hinglish",
    "hindi and english": "hinglish",
    "hindi with english": "hinglish",
    "hindi and to english": "hinglish",
    "mixed marathi": "minglish",
    "marathi mixed": "minglish",
    "marathi english": "minglish",
    "marathi and english": "minglish",
    "marathi with english": "minglish",
    "marathi and to english": "minglish",
    # How the small English model wrote these when it misheard them.
    "canada": "kannada",
    "tunnel": "tamil",
    "tumble": "tamil",
    "tumbl": "tamil",
    "tummel": "tamil",
    "bangla": "bengali",
    # Other names, and other spellings.
    "gurmukhi": "punjabi",
    "gurumukhi": "punjabi",
    "oriya": "odia",
    "meitei": "manipuri",
    "meetei": "manipuri",
    # How it wrote these when a synthetic voice said them.
    **dict.fromkeys(("cash mary", "cash merry"), "kashmiri"),
    **dict.fromkeys(("come honey", "com connie", "corn connie"), "konkani"),
    **dict.fromkeys(("mally allum", "melly allum", "mally alum"), "malayalam"),
    **dict.fromkeys(("ordea", "odea"), "odia"),
    **dict.fromkeys(("or do", "ord do", "or two"), "urdu"),
    **dict.fromkeys(("send tolly", "san tolly", "sand tali", "sand holly"), "santali"),
    **dict.fromkeys(("mightily", "my tilly"), "maithili"),
    **dict.fromkeys(("doggy", "dougie"), "dogri"),
    "smes": "assamese",
    **{name: name for name in SPOKEN},
}


# Languages that people may ask for, to be told that they are not there.
_MISSING = (
    "bhojpuri tulu marwari rajasthani haryanvi spanish french german arabic chinese japanese korean russian "
    "portuguese italian"
).split()


def _alike(heard: str, name: str) -> float:
    return difflib.SequenceMatcher(None, sound(heard), sound(name), False).ratio()


def _missing(words: str) -> str:
    best = max(_MISSING, key=lambda name: _alike(words, name))
    return best.capitalize() if _alike(words, best) >= 0.8 else ""


def _close_enough(name: str) -> float:
    """
    How much of a language's name has to be heard. The later ones are asked for less often,
    and the short ones sound like ordinary words: "Bodo" like "body".
    """
    if name in FIRST:
        return 0.72
    return 0.8 if len(sound(name)) >= 6 else 0.9


def _language(words: str) -> Optional[str]:
    if words in _LANGUAGE_NAMES:
        return _LANGUAGE_NAMES[words]
    mixed = re.fullmatch(r"(mix(?:ed)? )?(\w+)( mixed| and english| with english| english)?", words)
    if mixed is None:
        return None
    heard = sound(mixed[2])
    scores = {name: _alike(mixed[2], name) for name in SPOKEN if heard[:1] == sound(name)[:1]}
    best = max(scores, key=scores.__getitem__, default="")
    if not best or scores[best] < _close_enough(best):
        return None
    if mixed[1] or mixed[3]:
        return {"hindi": "hinglish", "marathi": "minglish"}.get(best)
    return best


def _is_locivox(words: str) -> bool:
    """The name is misheard differently each time: "Lo Civics", "Lizzie Vox", "Losbox"."""
    return words == "muslims" or _alike(words, "Locivox") >= 0.62


def _is_devanagari(words: str) -> bool:
    """Heard as "dernagri" or "Dave Noggery", and never once as itself."""
    heard = sound(words)
    return heard[:1] == "d" and "g" in heard and _alike(words, "Devanagari") >= 0.6


_SWITCH = re.compile(
    r"(?:(?:\w+ )?(?:the |my )?language to|(?:change|changed) to"
    r"|(?:s?witch|switched|twitch) (?:to|the|too|two)) (.+)"
)
# The start of the first word is easily lost, and "switch" then becomes "pitch" or "kuch".
# With nothing else but the name of a language, it is still clear what was meant.
_SWITCH_CUT = re.compile(r"(?:(?:\w{0,2}[iu]t?ch+|kutch|kuchh) )?(?:to|too|two|tu) (.+)")
_GUESSES = (
    "canada",
    "tunnel",
    "tumble",
    "or do",
    "or two",
    "doggy",
    "dougie",
    "mightily",
    "smes",
)  # words of their own, so not without "switch"
_SWITCH_NAMED = re.compile(
    r"(?:write in|type in|speak|speak in|use|listen for|listen to|listen in) (.+)"
)
_WRITE = r"(?:\w+ ){0,2}(?:write|right|wright|white|fight|byte|bite|type) (?:in|into|and)"
_SCRIPT = re.compile(rf"(?:{_WRITE}|in|use|switch to|change to) (.+?) (?:script|letters|alphabet)")
_WRITE_IN = re.compile(rf"{_WRITE} (.+)")
_LATIN = ("latin", "roman", "english", "the latin", "the english", "the roman")
_OWN = (
    "its own|is own|it is own|their own|the original|original|native|the native|own"
    "|school|its cool"  # both are "its own", misheard
).split("|")
_UNDO = re.compile(r"(?:undo|undue|and do|i do)(?: that| it)?|(?:go|switch|change) (?:it )?back")
_TYPE = re.compile(r"(?:just )?type (?:it|that|this)")
_NO = r"(?:off|of)"
_VOICE = r"(?:the )?(?:voice|boys|wise|vice|his) (?:commands?|commanders|control|calmed)"
_OFF = re.compile(
    rf"(?:turn|turned|switch|switched|stop) (?:{_NO} )?{_VOICE}|off {_VOICE}"
    rf"|(?:(?:turn|switch) )?{_VOICE} {_NO}"
)

_SETTINGS = r"(?:settings?|sittings?|ceilings?)"
_QUESTION = re.compile(
    r"(?:(?:what|which)(?:s| is| are)?|are|show(?: me)?|tell me)(?: the| my| your| all)*"
    rf"(?: current)?(?: dictation| detition| decision| voice)? {_SETTINGS}(?: now)?"
    r"|(?:what|which)(?:s| is)?(?: the| my| your)?(?: current)? (?:language|script|mode|model)"
    r"(?: is| are| am| this| that| it| you| i| on| in| now| set| using| active| selected)*"
)
_HELP = re.compile(r"(?:show |what are )?(?:the |my )?voice commands")
_HELP_NAMED = re.compile(r"help(?: me)?|what can (?:i|you) (?:say|do)|(?:what|which) commands.*")

_MICROPHONE = r"(?:the )?(?:microphone|mic|mike)"
_DO = r"(?:keep|leave|turn|turned|switch|give|put)"
_CHANGES: Tuple[Tuple["re.Pattern", Dict[str, str]], ...] = (
    (
        re.compile(
            rf"(?:{_DO} )?{_MICROPHONE} {_NO}|(?:(?:turn|turned|switch) )?{_NO} {_MICROPHONE}"
            rf"|(?:do not|dont|stop) (?:keep|keeping|leave|leaving) {_MICROPHONE} on"
        ),
        {"microphone_stays_on": "off"},
    ),
    (
        re.compile(rf"(?:{_DO} )?{_MICROPHONE} on|(?:turn|turned|switch) on {_MICROPHONE}"),
        {"microphone_stays_on": "on"},
    ),
    (
        re.compile(
            r"(?:use )?(?:h?old|hole?|whole)(?: the keys?)? (?:to|in) (?:talk|top|speak|dictate)"
            r"|hold mode"
        ),
        {"mode": "hold"},
    ),
    (
        re.compile(
            r"(?:use )?press(?: the keys?)? (?:to|in) (?:talk|speak|dictate|start)|press mode"
        ),
        {"mode": "toggle"},
    ),
)


def _script(words: str, settings: Settings) -> Optional[Command]:
    match = _SCRIPT.fullmatch(words)
    wanted = match[1] if match else ""
    if wanted in _LATIN:
        return Command("change", {"script": "latin"})
    own = Command("change", {"script": "devanagari"})
    if wanted in _OWN:
        return own if settings.language != "english" else None
    write_in = _WRITE_IN.fullmatch(words)
    if _is_devanagari(wanted) or (write_in and _is_devanagari(write_in[1])):
        # In Hinglish or Marathi this is about the script, and the language stays.
        chosen = LANGUAGES[settings.language]
        same = chosen.script == "Devanagari" and settings.language != "english"
        return own if same else Command("change", {"language": "hindi", **own.changes})
    language = _language(wanted)
    if language is None or language == "english":
        return None
    if LANGUAGES[language].code == LANGUAGES[settings.language].code:
        return own
    return Command("change", {"language": language, **own.changes})


def _instruction(words: str, settings: Settings, named: bool, can_undo: bool) -> Optional[Command]:
    if can_undo and _UNDO.fullmatch(words):
        return Command("undo")
    if can_undo and _TYPE.fullmatch(words):
        return Command("type")
    if _OFF.fullmatch(words):
        return Command("change", {"voice_commands": "off"})
    script = _script(words, settings)
    if script:
        return script
    match = _SWITCH.fullmatch(words) or (_SWITCH_NAMED.fullmatch(words) if named else None)
    if match:
        language = _language(match[1])
        if language:
            return Command("change", {"language": language})
        missing = _missing(match[1])
        return Command("missing", language=missing) if missing else None
    cut = _SWITCH_CUT.fullmatch(words)
    if cut and cut[1] not in _GUESSES:
        language, missing = _language(cut[1]), _missing(cut[1])
        if language:
            return Command("change", {"language": language})
        return Command("missing", language=missing) if missing else None
    if _QUESTION.fullmatch(words):
        return Command("settings")
    if _HELP.fullmatch(words) or (named and _HELP_NAMED.fullmatch(words)):
        return Command("help")
    for pattern, changes in _CHANGES:
        if pattern.fullmatch(words):
            return Command("change", dict(changes))
    return None


def _words(heard: str) -> List[str]:
    return re.sub(r"[^a-z ]", "", heard.lower().replace("-", " ")).split()


def _once(heard: str, settings: Settings, can_undo: bool) -> Optional[Command]:
    words = _words(heard)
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


def understand(heard: str, settings: Settings, can_undo: bool = False) -> Optional[Command]:
    """The instruction in what a model heard, or None if it is to be typed."""
    command = _once(heard, settings, can_undo)
    if command:
        return command
    # People who are not sure they were heard say it again.
    said = [part for part in re.split(r"[.?!]", heard) if _words(part)]
    commands = [_once(part, settings, can_undo) for part in said]
    if len(commands) > 1 and commands[0] and all(c == commands[0] for c in commands):
        return commands[0]
    return None


_ATTEMPT = re.compile(
    r"(?:switch|change) (?:to|the language)\b.*|(?:write|type) in\b.*|.*\bvoice commands?"
    r"|.*\b(?:microphone|settings)(?: on| off)?|(?:h?old|press)(?: the)? (?:\w+ )?(?:to |in )?talk"
)


def looks_like_one(heard: str) -> bool:
    """Whether typed speech may have been meant as an instruction, so that a hint helps."""
    words = _words(heard)
    if not 2 <= len(words) <= 8:
        return False
    named = any(_is_locivox(" ".join(words[:size])) for size in (1, 2))
    return named or bool(_ATTEMPT.fullmatch(" ".join(words)))


_FIRST = frozenset(
    "switch switched twitch witch pitch change changed write right type use speak listen keep "
    "leave turn turned stop undo undue what which show tell help hold old press voice "
    "microphone mic please hey ok okay".split()
)


def may_become_one(heard: str) -> bool:
    """Whether these first words could still turn into an instruction, and so must wait."""
    words = _words(heard)
    if len(words) >= 7:
        return False
    named = any(_is_locivox(" ".join(words[:size])) for size in (1, 2))
    to = any(word in ("to", "too", "two", "tu", "in") for word in words[1:3])
    return len(words) < 3 or named or to or words[0] in _FIRST or words[1] in _FIRST


_TO = ("to", "too", "two", "tu", "the")
LONGEST_SWITCH = 6  # words, as in "switch to Hindi and English please"


def switch_starts(words: List[str]) -> Optional[int]:
    """Where the last of these words may be "switch to Tamil", said right after other speech."""
    for i in range(len(words) - 1, max(-1, len(words) - 1 - LONGEST_SWITCH), -1):
        word, after = "".join(_words(words[i])), "".join(_words("".join(words[i + 1 : i + 2])))
        alike = 1.0 if word in ("change", "changed") else _alike(word, "switch")
        # "Which" and "pitch" are how a model may hear it, but only "to" makes that likely.
        if alike >= (0.65 if after in _TO[:-1] else 0.72) and (not after or after in _TO):
            return i
        if word.endswith(("to", "tu")) and _alike(word, "switch to") >= 0.6:
            return i
    return None


def describe_language(settings: Settings) -> str:
    language = LANGUAGES[resolve(settings.language, settings.script)]
    if settings.language == "english":
        return "Indian English"
    only = "" if has_scripts(settings.language) else " only"
    script = "Latin letters" if language.latin else language.script + only
    return f"{language.name.split(' (')[0]}, in {script}"


def available() -> str:
    names = ", ".join(LANGUAGES[name].name for name in FIRST)
    return f"{names}, and {len(SPOKEN) - len(FIRST)} more in the tray menu"


HELP = (
    'Say "switch to Tamil", "write in Tamil script", "write in Latin letters", '
    '"what are the settings?", "keep the microphone on" or "undo".'
)
