"""
Writes Indian languages in Latin letters, and gives English words their spelling back.

The Hindi and Marathi models write everything in Devanagari, English included, so
"What do you mean" arrives as "व्हेट दो यू मीं". Each word is therefore scored two ways:

- as Hindi or Marathi, by how common the word is in that language;
- as English, by how common the word is after the one before it, less a penalty for
  how far its sound is from what was written.

The best path through the sentence wins. Staying in one language costs nothing and
switching does, which is what settles words that exist in both, such as "तो" and "to".

The other languages work the same way. Unicode lays the letters of Indian scripts out in the
same order as Devanagari's, so they are moved there first, and everything after that is shared.

The data comes from `tools/build_latin_data.py`. Its sources and licences are in
`latin_data/README.md`.
"""

from __future__ import annotations

import gzip
import math
import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from src.dictation.catalog import Language
from src.dictation.text import clean

DATA = Path(__file__).with_name("latin_data")

# -- scripts ---------------------------------------------------------------------------

# Where each script starts: Bengali and Assamese, Gurmukhi, Gujarati, Odia, Tamil, Telugu,
# Kannada, Malayalam. Devanagari's own begins at 0x0900.
_BLOCKS = (0x0980, 0x0A00, 0x0A80, 0x0B00, 0x0B80, 0x0C00, 0x0C80, 0x0D00)
_TO_DEVANAGARI = {
    start + i: 0x0900 + i for start in _BLOCKS for i in range(0x70) if i not in (0x64, 0x65)
}
# Kannada's length marks, and Tamil's, are already part of the letter before them.
_TO_DEVANAGARI.update({0x0CD5: None, 0x0CD6: None, 0x0BD7: None, 0x0CDE: 0x0934})
# So are Telugu's. Malayalam's stands for the whole vowel "au".
_TO_DEVANAGARI.update({0x0C55: None, 0x0C56: None, 0x0D57: 0x094C})
_TO_DEVANAGARI.update({ord("ৰ"): 0x0930, ord("ৱ"): 0x0935, ord("ୱ"): 0x0935})
_TO_DEVANAGARI.update({ord("ੰ"): 0x0902, ord("ੲ"): 0x0907, ord("ੳ"): 0x0909})


def as_devanagari(text: str) -> str:
    """Text in another script with each letter replaced by its Devanagari twin."""
    if not re.search("[\u0980-\u0dff]", text):
        return text
    text = unicodedata.normalize("NFC", text).replace("ৎ", "ত্").replace("ৰ", "র")
    # Bengali says "j" for its twin of "y", except in clusters or with a dot: "যদি" is "jodi".
    text = re.sub("(?<!্)য(?!়)", "জ", text)
    text = text.replace("র্য", "র্জ")
    if re.search("[\u0a00-\u0a7f\u0b00-\u0b7f\u0c00-\u0c7f\u0d00-\u0d7f]", text):
        text = _simpler(text)
    # Tamil has no letter for F, and writes a dotted sign before its P.
    return text.replace("ஃப", "\u095e").translate(_TO_DEVANAGARI)


# Malayalam's letters without a vowel. The mark after them says that no short "u" follows, as
# it does in "ആണ്" ("aanu").
_CHILLUS = dict(zip("ൺൻർൽൾൿ", "ണനരലളക"))


def _simpler(text: str) -> str:
    """Gurmukhi, Odia, Telugu and Malayalam spelled with letters that Devanagari has too."""
    text = text.replace("ਸ\u0a3c", "\u0a36").replace("ਲ\u0a3c", "ਲ")
    # Gurmukhi's sign for a double letter: "ਬੱਸ" is "bass".
    text = re.sub("ੱ([ਕ-ਹ])", lambda m: f"{_SINGLE.get(m[1], m[1])}੍{m[1]}", text)
    # Odia has a "y" with a dot, and one without that is a "j", as in Bengali.
    text = re.sub("(?<!୍)ଯ(?!\u0b3c)", "ଜ", text).replace("ଯ\u0b3c", "ଯ")
    text = re.sub("(?<=[ସଶଦଜ]୍)ବ", "ଵ", text)
    # "മീറ്റിംഗ്" is "meeting" and "എൻ്റെ" is "ente".
    text = re.sub("([ണനരലളക]്)\u200d", lambda m: _CHILLU_OF[m[1][0]], text)
    text = re.sub("ന്റ|ൻ്?റ", "ന്ട", text.replace("റ്റ", "ട്ട"))
    text = re.sub("[ൺൻർൽൾൿ]", lambda m: _CHILLUS[m[0]] + "്\u200c", text)
    text = re.sub("്\u200c(?=[ാ-്])", "", text)  # a slip of the model: "ജോയിൻായി"
    text = re.sub("\u200c(?=[അ-ഹ])", "", text)
    return re.sub("(?<=[\u0a00-\u0a7f\u0b00-\u0b7f\u0c00-\u0c7f])[\u200c\u200d]", "", text)


_CHILLU_OF = {letter: chillu for chillu, letter in _CHILLUS.items()}
_SINGLE = dict(zip("ਖਘਛਝਠਢਥਧਫਭ", "ਕਗਚਜਟਡਤਦਪਬ"))


# -- sounds ----------------------------------------------------------------------------

# One letter per sound. Capitals: T D as in "tea" and "day", H as in "thin", S as in "she",
# A as in "father", O as in "hot", E as in "cat".
SOUNDS = "kgcjTDtdHnpbfmyrlvsShzaAiueoOE"
VOWELS = "aAiueoOE"

_HALANT, _NUKTA = "\u094d", "\u093c"
# Letters that carry a dot, each as one character.
_DOTTED = "\u0931\u0929\u0934\u0958\u0959\u095a\u095b\u095c\u095d\u095e\u095f"
_NUKTAS = dict(zip("रनळकखगजडढफय", _DOTTED))

_CONSONANTS = {
    **dict(zip("कखगघङ", "kkggn")),
    **dict(zip("चछजझञ", "ccjjn")),
    **dict(zip("टठडढण", "TTDDn")),
    **dict(zip("तथदधन", "tHddn")),
    **dict(zip("पफबभम", "pfbbm")),
    **dict(zip("यरलळवशषसह", "yrllvSSsh")),
    **dict(zip(_DOTTED, "rnlkkgzrrfy")),
}
_FULL_VOWELS = dict(zip("अआइईउऊएऐओऔऑऍॲऋऎऒ", "aAiiuueEoOOEEreo"))
_SIGNS = dict(zip("ािीुूेैोौॉॅृॆॊ", "AiiuueEoOOEreo"))


def _tidy(word: str) -> str:
    """One way of writing each sound: a letter and its dot as one character, and "व्ह" as "व"."""
    word = re.sub(f"(.){_NUKTA}", lambda m: _NUKTAS.get(m[1], m[1]), word)
    return word.replace("व्ह", "व")


_SOUTHERN = ("kn", "ta", "te", "ml")
_EASTERN = ("bn", "as")

# Tamil words never end in "t" or two hard sounds, or begin with a cluster or "t". Nor do they
# have the borrowed letters "sh" and "f". One that does is usually English.
_NOT_TAMIL = re.compile("(?:[टङस]|्[कचतप])्$|^[क-ह]्|^ट|[शष\u095e]")


def heard(word: str, language: str = "") -> str:
    """The sounds of a word written in Devanagari."""
    out: List[str] = []
    word = _tidy(word)
    if language in _EASTERN:
        word = re.sub("ओ\u095f(?=[ािीुूेैोौ])", "व", re.sub("^[अए]्या", "ऍ", word))
        word = _without_silent(re.sub("(?<=.)्या", "ॅ", word))
    if language in _SOUTHERN:
        # Hindi spells "bank" with the sign that these use to spell "time".
        word = re.sub("[ऐै]", lambda m: {"ऐ": "आइ", "ै": "ाइ"}[m[0]], word)
        word = re.sub("[औौ]", lambda m: {"औ": "आउ", "ौ": "ाउ"}[m[0]], word)
        word = re.sub("(?<=.)्या", "ॅ", re.sub("^[अआ]्या", "ऍ", word))
    for i, c in enumerate(word):
        if c in _CONSONANTS:
            out.append(_CONSONANTS[c])
            following = word[i + 1 : i + 2]
            if following and following not in _SIGNS and following != _HALANT:
                out.append("O" if language in _EASTERN else "a")
        elif c in _SIGNS:
            out.append(_SIGNS[c])
        elif c in _FULL_VOWELS:
            out.append("O" if language in _EASTERN and c == "अ" else _FULL_VOWELS[c])
        elif c == "ं" and language in _EASTERN:
            out.append("ng")
        elif c in "ंँ":
            out.append("" if language in _EASTERN else "n")
        elif c == "ः":
            out.append("h")
    sounds = "".join(out)
    if language == "ta" and _NOT_TAMIL.search(word):
        # "மேட்டிங்" is "meeting": in English words, doubling only shows how a letter is said.
        return re.sub(r"([^aeiouAEO])\1+", r"\1", sounds)
    if language == "pa":  # "ਬੱਸ" and "ਚੈੱਕ", but not "ਪੱਕਾ"
        return re.sub(r"([^aeiouAEO])\1+$|(?<=[EO])([^aeiouAEO])\2+", r"\1\2", sounds)
    return sounds.replace("TT", "T") if language == "ml" else sounds


# Between two spoken vowels, a Bengali "o" that is not written is not said: "আপনার" is "apnar".
# Before H, or in a word that only gained a case ending or "-na", it is: "শহরে", "ঘটনা".
_LETTER_CLASS = r"[क-ह\u0958-\u095f]"
_SILENT = re.compile(
    r"(?<=[ािीुूेैोौॅअ-औक-ह\u0958-\u095f])(?![हङ])" + _LETTER_CLASS + r"(?!ह)"
    r"(?![नणरमष\u095c\u095f]ेर?$|नो$)(?!(?<!आप)[नण]ा(?:\u095f|र)?$)(?="
    + _LETTER_CLASS
    + "[ािीुूेैोौॅ])"
)


def _without_silent(word: str) -> str:
    """The same word with each "o" that nobody says marked as absent."""
    parts, last = [], 0
    for match in _SILENT.finditer(word):
        if match.start() < last + 1 and last:
            continue  # two in a row cannot both be silent
        parts += [word[last : match.end()], _HALANT]
        last = match.end()
    return "".join([*parts, word[last:]])


def _table(script: str = "") -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """What it costs to hear one sound as another, to add one, and to lose one."""
    n = len(SOUNDS)
    change = np.full((n + 1, n + 1), 2.5, np.float32)
    vowels = [SOUNDS.index(v) for v in VOWELS]
    change[np.ix_(vowels, vowels)] = 1.0
    np.fill_diagonal(change, 0)
    for pair, cost in {
        "tT": 0.3, "dD": 0.3, "tH": 0.3, "TH": 0.5, "zj": 0.4, "zs": 0.3, "sS": 0.8, "cS": 1.0,
        "pf": 0.8, "bv": 0.8, "nm": 1.0, "vu": 0.8, "vo": 1.0, "yi": 0.3, "ye": 0.6, "fv": 0.9,
        "kg": 1.0, "td": 1.2, "TD": 1.2, "pb": 1.2, "cj": 1.2, "sc": 1.2, "Hd": 0.5, "rD": 1.0,
        "jy": 1.2, "ks": 1.8, "lr": 1.8, "nl": 1.8,
        "aA": 0.35, "OA": 0.3, "Oo": 0.35, "Oa": 0.6, "Ee": 0.35, "EA": 0.5, "Ea": 0.5,
        "ie": 0.6, "ae": 0.4, "au": 0.7, "ai": 0.7, "uo": 0.6, "iu": 1.5, "io": 1.5,
    }.items():  # fmt: skip
        a, b = SOUNDS.index(pair[0]), SOUNDS.index(pair[1])
        change[a, b] = change[b, a] = cost
    if script == "ta":
        # One Tamil letter covers each of these groups: "பஸ்" is "bus", "டாக்டர்" is "doctor".
        for group in ("kg", "TD", "tdH", "pbf", "csSj"):
            for a in group:
                for b in group:
                    i, j = SOUNDS.index(a), SOUNDS.index(b)
                    change[i, j] = min(change[i, j], SAME_LETTER)
    if script in _EASTERN:
        for pair in ("bv", "jz", "sS", "pf", *(("cs", "cS") if script == "as" else ())):
            # "ভিডিও", "জুম", "সেশন", and in Assamese also "ক্লাছ"
            i, j = SOUNDS.index(pair[0]), SOUNDS.index(pair[1])
            change[i, j] = change[j, i] = SAME_LETTER
    extra = np.full(n + 1, 1.8, np.float32)  # written, but not in the English word
    lost = np.full(n + 1, 1.8, np.float32)  # in the English word, but not written
    for c in VOWELS:
        extra[SOUNDS.index(c)], lost[SOUNDS.index(c)] = 0.9, 0.9
    for c, more, less in (("a", 0.15, 0.4), ("h", 1.0, 0.9), ("y", 0.4, 0.7), ("r", 1.5, 0.9)):
        extra[SOUNDS.index(c)], lost[SOUNDS.index(c)] = more, less
    return change, extra, lost


SAME_LETTER = 0.15
_CHANGE, _EXTRA, _LOST = _table()
_OWN_CHANGE = {script: _table(script)[0] for script in ("ta", "bn", "as")}
_CLASSES = {
    c: group[0] for group in ("kg", "cjzsS", "TDtdH", "pbfv", "mn", "r", "l") for c in group
}
_CLASS_NAMES = sorted(set(_CLASSES.values()))


def skeleton(sounds: str) -> str:
    """Consonants only, with similar ones merged. Used to find words worth comparing."""
    return re.sub(r"(.)\1+", r"\1", "".join(_CLASSES.get(c, "") for c in sounds))


def encode(sounds: Sequence[str]) -> Tuple[np.ndarray, np.ndarray]:
    width = max(map(len, sounds), default=0)
    codes = np.full((len(sounds), width), len(SOUNDS), np.int8)
    for row, s in enumerate(sounds):
        codes[row, : len(s)] = [SOUNDS.index(c) for c in s]
    return codes, np.array([len(s) for s in sounds], np.int16)


def distances(
    word: str, codes: np.ndarray, lengths: np.ndarray, change: np.ndarray = _CHANGE
) -> np.ndarray:
    """How far each of many English pronunciations is from the sounds that were written."""
    codes = codes[:, : int(lengths.max(initial=0))].astype(np.intp)
    rows = np.arange(len(codes))
    lost = _LOST[codes]
    row = np.concatenate([np.zeros((len(codes), 1), np.float32), np.cumsum(lost, 1)], 1)
    for c in word:
        i = SOUNDS.index(c)
        above = np.minimum(row[:, 1:] + _EXTRA[i], row[:, :-1] + change[i][codes])
        new = np.empty_like(row)
        new[:, 0] = row[:, 0] + _EXTRA[i]
        for j in range(codes.shape[1]):
            new[:, j + 1] = np.minimum(above[:, j], new[:, j] + lost[:, j])
        row = new
    return row[rows, lengths]


# -- Hindi and Marathi spelling --------------------------------------------------------

_W = "\ue000"  # stands for a "व" that is typed "w"
_LATIN_CONSONANTS = {
    _W: "w",
    **dict(zip("कखगघङ", ("k", "kh", "g", "gh", "n"))),
    **dict(zip("चछजझञ", ("ch", "chh", "j", "jh", "n"))),
    **dict(zip("टठडढण", ("t", "th", "d", "dh", "n"))),
    **dict(zip("तथदधन", ("t", "th", "d", "dh", "n"))),
    **dict(zip("पफबभम", ("p", "f", "b", "bh", "m"))),
    **dict(zip("यरलळवशषसह", ("y", "r", "l", "l", "v", "sh", "sh", "s", "h"))),
    **dict(zip(_DOTTED, ("r", "n", "l", "k", "kh", "g", "z", "d", "dh", "f", "y"))),
}
_LATIN_VOWELS = {
    **dict(zip("अआइईउऊएऐओऔऑऍॲऋऎऒ", "a a i i u u e ai o au o a a ru e o".split())),
    **dict(zip("ािीुूेैोौॉॅृॆॊ", "a i i u u e ai o au o a ru e o".split())),
}


# Their first "a" is always said and typed: "घोड्यावरून" is "ghodyavarun".
_MARATHI_ENDING = re.compile("(?<=..)(वर(ून|ती|ील)?|मध(ून|ला|ली|ले|ल्या)|कड(े|ून|ची|चा|चे|ील))$")


@dataclass
class _Syllable:
    consonants: List[str]
    vowel: str = "a"
    ending: str = ""
    implied: bool = True  # the vowel is not written


_SAY_EVERY_A = (*_SOUTHERN, "or", "sa")


def spell(word: str, language: str) -> str:
    """How people usually type a word, judging by its letters alone."""
    word = as_devanagari(word)
    if language == "bn":
        return _spell_bengali(word)
    if language == "as":
        return _spell_assamese(word)
    if language in ("gu", "kok", "or", *_SOUTHERN):
        # "Dwarka", "swalpa", "Eshwar", but "tatva" and "sarva".
        word = re.sub("(?<=[दसशज]्)व", _W, word)
    if language in _SAY_EVERY_A:
        return _spell_southern(word, language)
    ending = _MARATHI_ENDING.search(word) if language == "mr" else None
    if ending:
        stem = word[: ending.start()]
        nasal = "n" if stem.endswith("ं") else ""  # "पत्रांवरून" is "patranvarun"
        return spell(stem, language) + nasal + spell(ending[0], language)
    word = _tidy(word).replace(
        "ज्ञ",
        {"hi": "ग्य", "mr": "द्न्य", "kok": "द्न्य", "pa": "ग्य", "ne": "ग्य", "mai": "ग्य"}.get(
            language, "ग्न"
        ),
    )
    if language == "kok":
        return _spell_konkani(word)
    if language == "ne":
        word = re.sub("[ंँ]$", "", word).replace("ङ", "ंग").replace("छ", "च")
        word = re.sub("(?<=[ैेए])न$", "ना", word)  # "chha" is typed "cha", and "chhaina" "chaina"
    if language == "pa":
        word = re.sub("(?<=[ीू])[ंँ]$", "", word)  # "tusi", "nu", but "main", "haan"
        word = re.sub(f"(.){_HALANT}\\1({_HALANT}ह)?$", r"\1", word)  # "vich", "gal", "kal"
        word = re.sub("ं([नम])$", r"\1", word)  # "tin", "kam"
    if language == "gu":
        word = word.replace("झ", "ज़")  # said and typed "z", as in "ઓઝા"
        if word.startswith("आ"):
            return "a" + _spell_northern(word, language)  # "aapo", "aave"
    return _spell_northern(word, language)


def _spell_northern(word: str, language: str) -> str:
    syllables: List[_Syllable] = []
    joined = False
    for c in word:
        if c in _LATIN_CONSONANTS:
            if joined and syllables:
                syllables[-1].consonants.append(_LATIN_CONSONANTS[c])
                syllables[-1].vowel, syllables[-1].implied = "a", True
            else:
                syllables.append(_Syllable([_LATIN_CONSONANTS[c]]))
        elif c in _FULL_VOWELS:
            syllables.append(_Syllable([], _LATIN_VOWELS[c], implied=False))
        elif c.isdigit():
            syllables.append(_Syllable([str(int(c))], "", implied=False))
        elif syllables:
            if c == _HALANT or c in _SIGNS:
                syllables[-1].vowel, syllables[-1].implied = _LATIN_VOWELS.get(c, ""), False
            elif c in "ंँ":
                syllables[-1].ending = "n"
            elif c == "ः":
                syllables[-1].ending = "h"
        joined = c == _HALANT

    for s, after in zip(syllables, [*syllables[1:], None]):
        if s.ending == "n":
            follows = "".join(after.consonants)[:1] if after else ""
            if follows and follows in ("pbmsv" if language == "gu" else "pbm"):
                s.ending = "m"
            elif language not in ("hi", "pa", "mai") and (
                after is None or (follows and follows in "yhrl")
            ):
                s.ending = ""  # "काहीं", "सांगायचंय": there the dot only marks a vowel
                if after is None and language == "mr":
                    s.implied = False  # "हवं" is "hava"

    # An implied "a" is silent at the end of a word and between two spoken syllables:
    # "करणार" is "karnar".
    for i in range(len(syllables) - 1, 0, -1):
        s = syllables[i]
        if not s.implied or s.ending:
            continue
        if i == len(syllables) - 1:
            silent = len(s.consonants) == 1 or s.consonants[-1] not in ("y", "r", "l", "v", "w")
            silent = silent and not (language == "ne" and s.consonants[1:] == ["ch"])  # "garcha"
        else:
            before, after = syllables[i - 1], syllables[i + 1]
            silent = (
                len(s.consonants) == 1
                and len(after.consonants) == 1
                and bool(after.vowel)
                and bool(before.vowel)
            )
        if silent:
            s.vowel = ""
    latin = "".join("".join(s.consonants) + s.vowel + s.ending for s in syllables)
    if language in ("pa", "mai", "kok", "ne"):
        latin = latin.replace("chchh", "chh").replace("chch", "cch")  # "achha", "baccha"
    return latin


_LONG = dict(zip("आाईीऊू", ("aa", "aa", "ee", "ee", "oo", "oo")))
_LONG_OR_SHORT = {"aa": "a", "ee": "i", "oo": "u"}
_NASALS = "ङञणनमऩ"


def _spell_southern(word: str, language: str) -> str:
    """
    The southern languages, Odia and Sanskrit. Every "a" is said, unlike in Hindi. In the
    south, long vowels are typed double in the first syllable, where they matter most:
    "vaanga", but "irukkirargal".
    """
    letters: List[str] = []  # as written, with each implied "a" added
    for c in word:
        if c in _LATIN_CONSONANTS:
            letters += [c, "अ"]
        elif c == _HALANT or c in _SIGNS:
            if letters and letters[-1] == "अ":
                letters.pop()
            letters += [c] if c in _SIGNS else []
        elif c in _FULL_VOWELS or c in "ंः" or c.isdigit():
            letters.append(c)

    out: List[str] = []
    first = language in _SOUTHERN
    for i, c in enumerate(letters):
        before = letters[i - 1] if i else ""
        after = letters[i + 1] if i + 1 < len(letters) else ""
        if c in _LATIN_VOWELS:
            out.append(_LONG[c] if first and c in _LONG else _LATIN_VOWELS[c])
            first = False
        elif c.isdigit():
            out.append(str(int(c)))
        elif c == "ं":
            out.append("n" if after and after in "कखगघचछजझटठडढतथदधन" else "m")
        elif c == "ः":
            out.append("" if language == "ta" else "h")
        elif language == "ta":
            out.append(_tamil(c, before, after))
        elif language == "ml":
            out.append(_malayalam(c, before, after))
        else:
            out.append(_LATIN_CONSONANTS[c])
    latin = "".join(out)
    if language == "ml":
        latin = latin.replace("thth", "th").replace("chch", "cch").replace("ngng", "ng")
        latin = latin.replace("njnj", "nj")
        # A short "u" that is not written: "ആണ്" is "aanu".
        return latin + "u" if word.endswith(_HALANT) else latin
    if language == "or":
        latin = latin[:-1] + "ng" if word.endswith("ं") else latin
    if language == "sa":
        latin = latin.replace("ru", "ri") if re.search("[ऋृ]", word) else latin
    if language in ("te", "or", "sa"):
        return latin.replace("chchh", "cch").replace("chch", "cch").replace("jn", "gn")
    if language == "kn":
        return latin.replace("jn", "gn")
    # "paathu", "vecchu", "poi"
    latin = latin.replace("thth", "th").replace("chch", "cch")
    return re.sub("(?<=[aeiou])y(?![aeiouy])", "i", latin)


def _tamil(c: str, before: str, after: str) -> str:
    """Tamil has one letter for K and G. Which is meant depends on the letters around it."""
    joined = before in _LATIN_CONSONANTS  # no vowel between them
    ends = after == "" or after in _LATIN_CONSONANTS
    hard = not before or after == c or (joined and before not in _NASALS)
    if c == "क":
        soft = joined and before in "यरलळऴ" and after != c  # "avargal", but "sorkkam"
        return "g" if soft or (after and not hard) else "k"
    if c == "च":
        if joined and before == "ञ":
            return "j"
        return "ch" if after == c or (joined and before in "चटऱ") else "s"
    if c == "ट":
        return "t" if hard or ends else "d"
    if c == "त":
        return "th"
    if c == "प":
        return "p" if hard or ends else "b"
    if c == "ऱ":
        return "t" if after == c else "dr" if before == "ऩ" else "r"
    if c == "ङ" or c == "ञ":
        return "n" if after in _LATIN_CONSONANTS else {"ङ": "ng", "ञ": "gn"}[c]
    return "zh" if c == "ऴ" else _LATIN_CONSONANTS[c]


def _malayalam(c: str, before: str, after: str) -> str:
    joined = before in _LATIN_CONSONANTS  # no vowel between them
    if c == "ट":  # "veedu", "undu", but "pattu"
        return "t" if not before or (joined and before != "ण") or after == c else "d"
    if c == "प" and before == "म" and joined:
        return "b"  # "ambalam"
    if c == "ङ":  # "njangal", "enkil"
        return "n" if after in ("क", "ग") else "ng"
    if c == "ञ":
        return "n" if after in ("च", "ज") else "nj"
    return {"त": "th", "ऴ": "zh"}.get(c) or _LATIN_CONSONANTS[c]


def _spell_konkani(word: str) -> str:
    """As in Goa, where Konkani is also written in Latin letters: "kitem", "mhaka", "zata"."""
    word = word.replace("झ", "\u095b")
    ends = re.search("[ािीुूेैोौ][ंँ]$", word)
    return _spell_northern(word[:-1], "kok") + "m" if ends else _spell_northern(word, "kok")


_BENGALI_CONSONANTS = {
    **_LATIN_CONSONANTS, "ङ": "ng", "छ": "ch", "\u095d": "r", "\u095c": "r", "\u095f": "y",
}  # fmt: skip
_BENGALI_VOWELS = {**_LATIN_VOWELS, "अ": "o", "ऐ": "oi", "ै": "oi", "औ": "ou", "ौ": "ou",
                   "ऋ": "ri", "ृ": "ri"}  # fmt: skip


def _spell_bengali(word: str) -> str:
    """The vowel that is not written is an "o" here, and letters in a cluster change each other."""
    word = _tidy(word).replace("\u200d", "").replace("\u200c", "")
    if len(word) > 2 and re.search(_LETTER_CLASS + "[इओ]$", word):
        # "খুবই" is "khubi" and "আরও" is "aro", but "বই" is "boi".
        stem = _spell_bengali(word[:-1])
        ends = word[-1] == "ओ" and stem.endswith("o")
        return stem if ends else stem + _BENGALI_VOWELS[word[-1]]
    # The last "o" is said after a cluster or an H and in some endings: "জন্ম" is "jonmo",
    # "শিক্ষিত" is "shikkhito", but "ঘর" is "ghor". Borrowed words end in T and D: "স্ট্যান্ড".
    open_end = re.search(
        rf"[{_HALANT}ं][क-ह\u0958-\u095f]$|ह$|[िी]\u095f$|(?:[\u093f\u0943]|्.|्या)त$|^.त$", word
    )
    open_end = open_end and not re.search(f"[नरसकपल]{_HALANT}[टड]$", word)
    # "হাওয়া" is "hawa", and "অ্যাপ" is "ap".
    word = re.sub("^[अए]्या", "आ", re.sub(r"ओ\u095f(?=[ािीुूेैोौ])", _W, word))
    word = re.sub("^ज्ञ", "ग्य", word).replace("ज्ञ", "ग्ग")  # "gyan", "biggan"
    word = re.sub("^क्ष", "ख", word).replace("क्ष", "क्ख")  # "khoma", "shikkha"
    # "songe", "onko", "songroho", "shonkha"
    word = re.sub("ङ्ग|ंग", "ङ", re.sub("[ङं]्?(?=[कख])", "न्", word))
    word = word.replace("त्ब", "त्त")  # "dayitto"
    word = re.sub("(?<=[सशदजध]्)ब", _W, word)  # "bishwas"
    # A "y" after another letter doubles it: "জন্য" is "jonno". In the first one it is "ya".
    word = re.sub(f"^({_LETTER_CLASS})्य(?=[^ािीुूेैोौ])", r"\1्या", word)
    word = re.sub("(?<=[^्])([क-ह])्य(?!ा)", lambda m: f"{_PLAIN.get(m[1], m[1])}्{m[1]}", word)
    letters: List[str] = []
    for c in _without_silent(word):
        if c in _BENGALI_CONSONANTS:
            letters += [_BENGALI_CONSONANTS[c], "o"]
        elif c == _HALANT or c in _SIGNS:
            if letters and letters[-1] == "o":
                letters.pop()
            letters.append(_BENGALI_VOWELS.get(c, ""))
        elif c in _FULL_VOWELS:
            letters.append(_BENGALI_VOWELS[c])
        elif c == "ं":
            letters.append("ng")
        elif c.isdigit():
            letters.append(str(int(c)))
    if len(letters) > 2 and re.search(f"[क-ह\\u0958-\\u095f{_W}]$", word) and not open_end:
        letters.pop()
    return "".join(letters).replace("chch", "cch")


_ANY_O = "ô"  # the vowel of a consonant that has none written


def _spell_assamese(word: str) -> str:
    """Written like Bengali, but "শ", "ষ" and "স" are said like a soft "h", typed "x"."""
    word = _tidy(word)
    word = re.sub("^क्ष", "ख", word).replace("क्ष", "क्ख").replace("ज्ञ", "ग्य")
    letters: List[str] = []
    for i, c in enumerate(word):
        if c in _BENGALI_CONSONANTS:
            joined = word[i - 1 : i] == _HALANT or word[i + 1 : i + 2] == _HALANT
            said = {"च": "s", "छ": "s"}.get(c) or _BENGALI_CONSONANTS[c]
            letters += ["x" if c in "शषस" and not joined else "s" if c in "शषस" else said, _ANY_O]
        elif c == _HALANT or c in _SIGNS:
            if letters and letters[-1] == _ANY_O:
                letters.pop()
            letters.append(_BENGALI_VOWELS.get(c, ""))
        elif c in _FULL_VOWELS:
            letters.append(_BENGALI_VOWELS[c])
        elif c == "ं":
            letters.append("ng")
        elif c.isdigit():
            letters.append(str(int(c)))
    if len(word) > 2 and re.search("ोँ?$", word):
        letters[-1] = "u"  # "eitu", "koru"
    # As in Bengali, the last "o" is silent except after two consonants.
    if len(letters) > 2 and letters[-1] == _ANY_O and not re.search(f"{_HALANT}.$", word):
        letters.pop()
    return "".join(letters).replace(_ANY_O, "o")


# "ধ্য" is "ddh": only the breath of the second one is heard.
_PLAIN = dict(zip("खघछझठढथधफभ", "कगचजटडतदपब"))


# -- the word lists --------------------------------------------------------------------


class English:
    """Common English words: how often each is used, what follows what, and their sounds."""

    CLOSEST = 8  # words considered for each one heard

    def __init__(self) -> None:
        with np.load(DATA / "english.npz") as data:
            self.words: List[str] = data["words"].tobytes().decode().split("\n")
            self._share = data["share"]
            self._codes, self._lengths = data["codes"], data["lengths"]
            self._word_of = data["word_of"].astype(np.int64)
            names = data["skeletons"].tobytes().decode().split("\n")
            starts = data["starts"].tolist()
            self._pairs, self._follows = data["pairs"], data["follows"]
        self._shelves = {name: range(starts[i], starts[i + 1]) for i, name in enumerate(names)}
        self._number = {w.lower(): i for i, w in enumerate(self.words)}
        self._listed = len(self.words)
        self.software: frozenset = frozenset()
        self._add_software()

    def _add_software(self) -> None:
        lines = (DATA / "software.txt").read_text(encoding="utf-8")
        said = []
        for entry in re.sub("#.*", "", lines).split():
            word, _, ways = entry.partition("=")
            if word not in self._number:
                self._number[word] = len(self.words)
                self.words.append(word)
                self._share = np.append(self._share, np.float32(SOFTWARE_SHARE))
            number = self._number[word]
            self._share[number] = max(self._share[number], SOFTWARE_SHARE)
            said += [(number, heard(way)) for way in ways.split("|")]
        self.software = frozenset(number for number, _ in said)
        codes, lengths = encode([sounds for _, sounds in said])
        width = max(codes.shape[1], self._codes.shape[1])
        self._codes, codes = (
            np.pad(c, ((0, 0), (0, width - c.shape[1])), constant_values=len(SOUNDS))
            for c in (self._codes, codes)
        )
        for row, (_, sounds) in enumerate(said, len(self._codes)):
            name = skeleton(sounds)
            self._shelves[name] = [*self._shelves.get(name, ()), row]
        self._codes = np.concatenate([self._codes, codes])
        self._lengths = np.concatenate([self._lengths, lengths])
        self._word_of = np.concatenate([self._word_of, [number for number, _ in said]])

    def number(self, word: str) -> Optional[int]:
        return self._number.get(word.lower())

    @lru_cache(maxsize=4096)
    def closest(self, sounds: str, language: str = "") -> Tuple[Tuple[int, float], ...]:
        """English words that could have been written this way, each with its distance."""
        shelves = [s for s in _nearby(skeleton(sounds)) if s in self._shelves]
        if not shelves:
            return ()
        rows = np.concatenate([np.asarray(self._shelves[s]) for s in shelves])
        rows = rows[np.abs(self._lengths[rows] - len(sounds)) <= 5]
        if not len(rows):
            return ()
        change = _OWN_CHANGE.get(language, _CHANGE)
        far = distances(sounds, self._codes[rows], self._lengths[rows], change)
        words = self._word_of[rows]
        found: Dict[int, float] = {}
        for i in np.argsort(far * CLOSENESS - self._share[words], kind="stable"):
            found.setdefault(int(words[i]), float(far[i]))
            if len(found) == self.CLOSEST:
                break
        return tuple(found.items())

    def likely(self, word: int, previous: Optional[int]) -> float:
        """Log of the chance of `word`, given the word before it."""
        alone = float(self._share[word])
        if previous is None:
            return alone
        return math.log((1 - ALONE) * self._after(previous, word) + ALONE * math.exp(alone))

    def _after(self, previous: int, word: int) -> float:
        if max(previous, word) >= self._listed:
            return 0.0  # added from software.txt, so nothing is known about its neighbours
        key = np.uint32(previous * self._listed + word)
        i = int(np.searchsorted(self._pairs, key))
        return float(self._follows[i]) if i < len(self._pairs) and self._pairs[i] == key else 0.0


def _nearby(shape: str) -> Iterable[str]:
    """A skeleton, and those with one consonant more or less."""
    yield from dict.fromkeys(
        re.sub(r"(.)\1+", r"\1", s)
        for s in (
            shape,
            *(shape[:i] + shape[i + 1 :] for i in range(len(shape))),
            *(shape[:i] + c + shape[i:] for i in range(len(shape) + 1) for c in _CLASS_NAMES),
        )
    )


class Native:
    """The words of one language: how often each is used, and how people type it."""

    def __init__(self, language: str):
        self.language = language
        self._words: Dict[str, Tuple[str, int]] = {}
        with gzip.open(DATA / f"{language}.tsv.gz", "rt", encoding="utf-8") as lines:
            self._total = int(next(lines))
            for line in as_devanagari(lines.read()).splitlines():
                word, latin, seen = line.split("\t")
                self._words[word] = (latin, int(seen))
        everyday = (DATA / f"everyday-{language}.txt").read_text(encoding="utf-8")
        _, _, loans = everyday.partition("\n# English words")
        self.loans = dict(e.partition("=")[::2] for e in as_devanagari(loans).split())
        for entry in as_devanagari(re.sub("#.*", "", everyday)).split():
            word, _, latin = entry.partition("=")
            known, seen = self._words.get(word, ("", 0))
            self._words[word] = (latin or known, max(seen, int(self._total * EVERYDAY_SHARE)))

    def spelling(self, word: str) -> str:
        latin = self._words.get(word, ("", 0))[0] or spell(word, self.language)
        if self.language == "hi" and re.search("[क-ह]ह[क-ह]", word):
            # Written "कहना", but said and typed "kehna". "Sahyog" keeps its "a".
            latin = re.sub("(?<!s)ah(?=[bcdfgjklmnpqrstvz])", "eh", latin)
        return latin

    def borrowed(self, stem: str) -> str:
        """The English spelling of a word that people are known to type as English."""
        for word in (stem, stem + _HALANT):
            latin = self._words.get(word, ("", 0))[0]
            if len(latin) > 2 and english().number(latin) is not None:
                return latin
        return ""

    def unlike(self, word: str, sounds: str, matches: Iterable[Tuple[int, float]]) -> bool:
        """True for a word of the list that no English word sounds just like."""
        if not self.seen(word) or self.borrowed(word):
            return False
        limit = 0.05 if len(sounds) < 6 else 0.17  # a long word is hardly ever alike by chance
        return all(far > limit * len(sounds) for _, far in matches)

    def everyday(self, word: str) -> bool:
        return self.seen(word) >= int(self._total * EVERYDAY_SHARE)

    def seen(self, word: str) -> int:
        return self._words.get(word, ("", 0))[1]

    def likely(self, word: str) -> float:
        seen = self.seen(word)
        if seen:
            return math.log(seen / self._total)
        # Never seen: long words are, one by one, rarer.
        return UNSEEN - UNSEEN_PER_SOUND * len(heard(word))


@lru_cache(maxsize=None)
def english() -> English:
    return English()


@lru_cache(maxsize=None)
def native(language: str) -> Native:
    return Native(language)


# -- choosing --------------------------------------------------------------------------

# Set on half of the mixed recordings and sentences described in DICTATION.md, and
# checked on the other half. All but the shares are on the scale of natural logs.
CLOSENESS = 6.0  # penalty for each unit of distance between the sounds
SWITCH = 1.5  # penalty for changing language between two words
UNSEEN, UNSEEN_PER_SOUND = -15.0, 0.7  # a Hindi or Marathi word that is in no list
BORROWED = 3.0  # penalty for "Hindi" that sounds just like a long English word
LONG = 5  # sounds
EVERYDAY = 2.0  # bonus for the most common Hindi and Marathi words
EVERYDAY_SHARE = 0.001  # how often each word in everyday-*.txt is taken to occur, at least
SUFFIX = 1.0  # penalty for reading a word as English with a Marathi ending
KNOWN = 2.0  # bonus for a word that is in the word list, in the languages with fewer English words
JOINED = 3.0  # penalty for reading one word as two English ones
SOFTWARE_SHARE = -10.5  # how common each word of software.txt is taken to be, at least
SURE = 5.0  # bonus for a long software word, if the word that was written is in no list
ALONE = 0.15  # weight of an English word's own frequency, against what it follows

# Marathi joins these to English words too: "मीटिंगला" is "meetingla".
_SUFFIXES = {
    "mr": "मध्ये मधून मधल्या मधला मधली साठी मुळे पासून पर्यंत वरून वरती वर कडे कडून ला ना ने नी चा ची चे चं "
    "च्या चां त ही शी".split(),
    "hi": [],
}  # fmt: skip
# The same for the others, with how each is typed. In Kannada and Tamil an extra "u" at the
# end is only there to make the word easier to say: "ಬಸ್ಸು" is "bus".
_TYPED_SUFFIXES = {
    "gu": "માંથી=mathi માં=ma મા=ma વાળા=vala વાળી=vali વાળો=valo નો=no ની=ni નું=nu ના=na નાં=na ને=ne "
    "થી=thi",
    "kn": "ಗಳನ್ನು=galannu ಗಳಲ್ಲಿ=galalli ಗಳಿಗೆ=galige ಗಳಿಂದ=galinda ಗಳು=galu ಗಳ=gala ಿನಲ್ಲಿ=inalli "
    "ನಲ್ಲಿ=nalli ದಲ್ಲಿ=dalli ಲ್ಲಿ=alli ಿನಿಂದ=ininda ಿಂದ=inda ಿಗೆ=ige ಗೆ=ge ನ್ನು=annu ಿನ=ina ನ=na ಾಗಿ=aagi "
    "ು=",
    "te": "లకు=laku లలో=lalo లను=lanu నుంచి=nunchi నుండి=nundi కోసం=kosam తోనే=thone తో=tho లో=lo కి=ki కు=ku "
    "ని=ni ను=nu గా=ga ులు=ulu లు=lu ుల=ula ల=la ు=",
    "ml": "ിലേക്ക്=ilekku ിലേയ്ക്ക്=ilekku ിൽനിന്ന്=ilninnu ുകളിൽ=ukalil ുകളുടെ=ukalude ുകൾ=ukal കൾ=kal ിലുള്ള=ilulla "
    "ിലെ=ile ിൽ=il ിന്റെ=inte യുടെ=yude ിനെ=ine ിന്=inu ിനും=inum ക്ക്=kku ോട്=odu ാണ്=aanu ും=um ായി=aayi ു= ്=",
    "pa": "ਾਂ=an",
    "or": "ଗୁଡ଼ିକ=gudika ମାନେ=mane ଟାକୁ=taku ଟାରେ=tare ଟିକୁ=tiku ଟିରେ=tire ଟିଏ=tie ଟା=ta ଟି=ti ରେ=re ରୁ=ru କୁ=ku ର=ra",
    "as": "বোৰত=burot বোৰৰ=buror বোৰ=bur খনত=khonot খনৰ=khonor খন=khon টোত=tut টোৰ=tur টো=tu লৈ=loi ৰে=re "
    "ত=ot ৰ=or ক=ok",
    "kok": "ांनी=amni ांचें=anchem ांचे=anche ांक=ank ांत=ant ाचें=achem ाचो=acho ाची=achi ाचे=ache ाक=ak ान=an "
    "ार=ar ां=am ांनीं=amnim",
    "ne": "हरूको=haruko हरूलाई=harulai हरूमा=haruma हरूले=harule हरू=haru हरु=haru लाई=lai बाट=bata सँग=sanga को=ko "
    "का=ka की=ki मा=ma ले=le",
    "mai": "केँ=ken सँ=san मे=me के=ke",
    "sa": "",
    "bn": "গুলোতে=gulote গুলোর=gulor গুলোকে=guloke গুলো=gulo গুলি=guli টাকে=take টাতে=tate টার=tar "
    "টাই=tai টা=ta টির=tir টি=ti তেও=teo তে=te কে=ke ের=er েও=eo েই=ei ে=e র=r ও=o ই=i",
    "ta": "ுக்கு=ukku க்கு=ukku ிலிருந்து=ilirundhu ிலேயே=ileye ில்=il ேல=la ுல=ula ல=la ோட=oda "
    "ையுமே=aiyume ேயுமே=eyume ையும்=aiyum ேயும்=eyum "
    "ை=ai ெல்லாம்=ellam லாம்=laam களை=galai கள்=gal ும்=um ான=aana ாக=aaga ின்=in ுன்னு=unnu ன்னு=unnu "
    "ுங்க=unga ு=",
}  # fmt: skip


@lru_cache(maxsize=None)
def _suffixes(language: str) -> List[Tuple[str, str]]:
    typed = as_devanagari(_TYPED_SUFFIXES.get(language, "")).split()
    pairs = [(suffix, latin) for suffix, _, latin in (t.partition("=") for t in typed)]
    pairs += [(suffix, native(language).spelling(suffix)) for suffix in _SUFFIXES.get(language, ())]
    return pairs


def _join(word: str, suffix: str) -> str:
    """ "office" and "ige" are typed "officege"."""
    return word + (suffix[1:] if word[-1] == "e" and suffix[:1] in ("e", "i", "u") else suffix)


STEM = 0.15  # how far each sound of the word before such an ending may be
# "He" or "that" in Gujarati, "that" and "this" in Kannada. Not the English "a", which is "અ".
_NEVER_ENGLISH = {
    "gu": ("ए",),
    "kn": ("आ", "ई"),
    "bn": ("ए", "ओ", "ई", "इ"),
    "ta": ("आ", "अतु", "इतु"),
    "te": ("आ", "ई", "ए"),
    "ml": ("आ", "ई"),
    "or": ("ए", "ई", "आ"),
    "as": ("ए", "इ", "ई"),
    "pa": ("ए", "इ"),
    "kok": ("ए",),
    "ne": ("ए",),
    "mai": ("ई", "ए"),
    "sa": (),
}
# English that these models write as it is said, which is closer to another word.
_MISHEARD = {
    "fasT": "first",
    "leT": "late",
    "vik": "week",
    "reT": "rate",
    "let": "late",
    "meTin": "meeting",
}
_LETTERS = {
    "A": "ए", "B": "बी", "C": "सी", "D": "डी", "E": "ई", "F": "एफ", "G": "जी", "H": "एच",
    "I": "आई|आय", "J": "जे", "K": "के", "L": "एल", "M": "एम", "N": "एन", "O": "ओ", "P": "पी",
    "Q": "क्यू", "R": "आर", "S": "एस", "T": "टी", "U": "यू|यु", "V": "वी|व्ही",
    "W": "डब्ल्यू|डब्लू", "X": "एक्स", "Y": "वाई|वाय", "Z": "ज़ेड|झेड|जेड",
}  # fmt: skip
_LETTER_OF = {name: letter for letter, names in _LETTERS.items() for name in names.split("|")}
_LETTER = re.compile("|".join(sorted(_LETTER_OF, key=len, reverse=True)))
_BENGALI_LETTER_OF = {
    name: letter
    for letter, names in zip(
        "ABCDEFGHIJKLMNOPQRSTUVWXYZ",
        as_devanagari(
            "এ বি|বী সি|সী ডি|ডী ই এফ জি|জী এইচ|এচ আই|আয় জে কে এল এম এন ও পি|পী কিউ আর এস টি|টী ইউ "
            "ভি|ভী ডব্লিউ|ডাব্লিউ|ডাবলু|ডব্লু এক্স ওয়াই জেড"
        ).split(),
    )
    for name in names.split("|")
}
_BENGALI_LETTER = re.compile("|".join(sorted(_BENGALI_LETTER_OF, key=len, reverse=True)))

_WORD = re.compile("[\u0900-\u0963\u0970-\u097f\u200c\u200d]+|[A-Za-z]+(?:'[A-Za-z]+)?")


# English words so common that they would win over almost any short word that sounds like one.
_SMALL_WORDS = frozenset(
    "a an the this that these those then than them they their there it its is in as at on of or are was were we he "
    "she him her his me my to do be by no not so if up us you your who what when where why how have has had i i'm "
    "one but and all can will well".split()
)


class _Option(NamedTuple):
    text: str
    score: float
    word: Optional[int]  # its number in the English list
    foreign: bool


def initials(word: str, language: str = "") -> str:
    """ "जीपीएस" is "GPS": three or more letter names in a row."""
    pattern, names = _LETTER, _LETTER_OF
    if language in _EASTERN:
        pattern, names = _BENGALI_LETTER, _BENGALI_LETTER_OF
    if language in ("te", "ml"):  # these end a letter's name without a vowel: "ఎస్"
        word = word.replace("\u200c", "").replace(_HALANT, "").replace("ऎ", "ए").replace("ऒ", "ओ")
    letters = "".join(names[name] for name in pattern.findall(word))
    return letters if len(letters) >= 3 and pattern.sub("", word) == "" else ""


def _options(word: str, language: str) -> List[_Option]:
    english_words, native_words = english(), native(language)
    if word.isascii():
        return [_Option(word, 0.0, english_words.number(word), True)]
    careful = language not in ("hi", "mr", "gu", "kn", "ta")
    strict = careful and language != "bn"
    if careful and native_words.loans.get(word):  # "ভিডিও" also spells "VDO"
        known = native_words.loans[word]
        return [_Option(known, 0.0, english_words.number(known), True)]
    # In Bengali, "এটিকে" ("this one") also spells "ATK".
    if initials(word, language) and not (careful and native_words.everyday(word)):
        return [_Option(initials(word, language), 0.0, None, True)]
    found = [_Option(native_words.spelling(word), native_words.likely(word), None, False)]
    sounds = heard(word, language)
    newer = language in _TYPED_SUFFIXES
    if newer and len(word) == 1 and word in _CONSONANTS:
        return found  # a stray letter, not "a"
    if word in _NEVER_ENGLISH.get(language, ()):
        return found
    matches = english_words.closest(sounds, language)
    if newer:
        cluster = re.sub("^([pbfkgtTdDsS])i(?=[lr])", r"\1", sounds)
        if language == "ta" and cluster != sounds:  # "பிளாங்க்" is "blank"
            matches += english_words.closest(cluster, language)
        meant = english_words.number(_MISHEARD.get(sounds, ""))
        matches = ((meant, 0.0),) if meant is not None else matches
        if native_words.everyday(word):
            known = native_words.loans.get(word)
            if known:  # there is nothing to guess: "டீ" is "tea"
                return [_Option(known, 0.0, english_words.number(known), True)]
            sounds, matches = "", () if strict else matches[:2]
        elif strict:
            words, native_word = english_words.words, bool(native_words.seen(word))
            matches = tuple(
                (number, far)
                for number, far in matches
                if not (native_word and words[number].lower() in _SMALL_WORDS)
                and not (
                    word[0] in _FULL_VOWELS
                    and len(sounds) <= 5
                    and words[number][0] not in "aeiouAEIOUhHsS"
                )
            )
    if language == "ta" and len(sounds) >= 3 and matches and _NOT_TAMIL.search(word):
        found[0] = found[0]._replace(score=found[0].score - BORROWED)
    elif len(sounds) >= LONG and any(
        far <= (0.17 if strict and len(sounds) >= 7 else 0.1) * len(sounds) for _, far in matches
    ):
        # Too long to be a coincidence: an English word that Hindi or Marathi has borrowed.
        found[0] = found[0]._replace(score=found[0].score - BORROWED)
    elif found[0].score > math.log(EVERYDAY_SHARE) - 1:
        found[0] = found[0]._replace(score=found[0].score + EVERYDAY)
    if strict and native_words.unlike(word, sounds, matches):
        found[0] = found[0]._replace(score=found[0].score + KNOWN)
    unknown = len(sounds) >= 8 and not native_words.seen(word)
    for number, far in matches:
        score = -CLOSENESS * far
        if unknown and number in english_words.software and far <= 0.25 * len(sounds):
            score += SURE
        found.append(_Option(english_words.words[number], score, number, True))
    for suffix, latin in _suffixes(language) if sounds else ():
        if not word.endswith(suffix):
            continue
        stem = heard(word[: -len(suffix)], language)
        known = native_words.borrowed(word[: -len(suffix)]) if newer else ""
        if known and len(stem) >= 4:
            # Better evidence than sound: "ಮೊಬೈಲ್" is known, so "ಮೊಬೈಲನ್ನು" is "mobileannu".
            return [_Option(_join(known, latin), 0.0, None, True)]
        if len(stem) >= (4 if newer else 3):
            close = english_words.closest(stem, language)[:2]
            if strict and native_words.unlike(word[: -len(suffix)], stem, close):
                break
            for number, far in close:
                sure = len(stem) >= 8 and number in english_words.software
                if newer and far > (0.25 if sure else STEM) * len(stem):
                    continue
                text = _join(english_words.words[number], latin)
                score = english_words.likely(number, None) - CLOSENESS * far - SUFFIX
                score += SURE if sure and unknown else 0.0
                found.append(_Option(text, score, None, True))
            break
    joined = None if native_words.seen(word) or len(sounds) < 8 else _two_words(word, language)
    if joined:
        found.append(joined)
    return found


def _two_words(word: str, language: str) -> Optional[_Option]:
    """The speech models sometimes join English words: "बिंजवॉचिंग" is "binge watching"."""
    words = english()
    best = None
    for i in range(2, len(word) - 1):
        if word[i] not in _CONSONANTS and word[i] not in _FULL_VOWELS or word[i - 1] == _HALANT:
            continue
        halves = heard(word[:i], language), heard(word[i:], language)
        if min(map(len, halves)) < 4:
            continue
        # Short words match almost anything, so both halves have to sound right.
        first, second = (
            [(n, far) for n, far in words.closest(half, language) if far <= 0.1 * len(half)]
            for half in halves
        )
        for a, far_a in first:
            for b, far_b in second:
                score = words.likely(a, None) + words.likely(b, a) - JOINED
                score -= CLOSENESS * (far_a + far_b)
                if best is None or score > best.score:
                    best = _Option(f"{words.words[a]} {words.words[b]}", score, None, True)
    return best


def choose(words: Sequence[str], language: str) -> List[_Option]:
    """The best reading of each word, taking its neighbours into account."""
    paths: List[Tuple[float, List[_Option]]] = [(0.0, [])]
    for word in words:
        longer = []
        for option in _options(word, language):
            best = None
            for score, path in paths:
                last = path[-1] if path else None
                if option.word is not None:
                    score += english().likely(option.word, last.word if last else None)
                if last is not None and last.foreign != option.foreign:
                    score -= SWITCH
                if best is None or score > best[0]:
                    best = (score, path)
            longer.append((best[0] + option.score, [*best[1], option]))
        paths = longer
    return max(paths, key=lambda p: p[0])[1]


# "Try", as the models may write it, before the verb "do" of each language. "Three" has a long
# vowel.
_TRIED = re.compile("(?<!\\S)[तट]्रि(?=\\s+(?:माड|कर|पण्ण|चेय|चेस|चॆय|गर))")


def in_latin(text: str, language: str) -> str:
    """`text` with every word in Latin letters."""
    if language not in _SUFFIXES and language not in _TYPED_SUFFIXES:
        language = "hi"  # there is no word list: only for finding English in Devanagari
    text = as_devanagari(text)
    if not re.search("[\u0900-\u097f]", text):
        return text
    text = text.replace("ॐ", "om")
    text = _TRIED.sub("ट्राइ", text)
    chosen = iter(choose(_WORD.findall(text), language))
    text = _WORD.sub(lambda _: next(chosen).text, text)
    # Heard as two words. "Over right now" and the like are left alone.
    text = re.sub(r"\bover (?:right|write)\b(?! (?:now|away|there|here|after))", "overwrite", text)
    return re.sub("[०-९]", lambda digit: str(int(digit[0])), text).replace("।", ".")


def mostly_english(text: str, language: str) -> bool:
    """
    Whether an English model would do better. It ruins any Hindi or Marathi in the speech,
    so a few English words, or a very short reply, are not enough.
    """
    words = _WORD.findall(as_devanagari(clean(text)))
    if len(words) < 4:
        return False
    return sum(option.foreign for option in choose(words, language)) >= 0.7 * len(words)


# Names that the word list has in small letters only.
_CAPITALS = "Hindi Telugu Windows Whatsapp Gmail Python Excel Zoom Ram".split()


def go_on(text: str, names: Sequence[str] = ()) -> str:
    """
    The same without the capital that English models give the first word of any piece of
    speech, for a piece that goes on with a sentence. Names keep theirs.
    """
    first, space, rest = text.partition(" ")
    bare = first.strip(".,;:?!")
    number = english().number(bare) if bare[1:].islower() or bare == "A" else None
    if number is None or not english().words[number].islower():
        return text
    if bare in _CAPITALS or any(bare == part for name in names for part in name.split()):
        return text
    return first.lower() + space + rest


def mend(text: str) -> str:
    """
    The Bengali model sometimes writes one vowel twice, or its nasal dot too early. Any
    Indian model may double a dot, or the sign that joins two letters. No script allows it.
    """
    text = re.sub("([\u094d\u09cd\u0a4d\u0acd\u0b4d\u0bcd\u0c4d\u0ccd\u0d4d])\\1+", r"\1", text)
    text = re.sub(
        "([\u0901-\u0903\u0981-\u0983\u0a02\u0a82\u0b02\u0b82\u0c02\u0c82\u0d02])\\1+", r"\1", text
    )
    text = re.sub("ঁ([া-ৌ])", r"\1ঁ", text)
    return re.sub("([া-ৌ])ঁ?[া-ৌ]+(ঁ?)", r"\1\2", text)


def plain_sanskrit(text: str) -> str:
    """
    The model puts the pitch marks of Vedic texts on a few words, as in "सह॑", and spells Om
    in three ways. Nobody dictates either.
    """
    text = re.sub("[\u0951-\u0954]", "", text)
    return re.sub("(?<!\\S)(?:ओ३?म्|ओम|ओं)(?=[।॥,.!?]*(?:\\s|$))", "ॐ", text)


def tidy(text: str, language: Language) -> str:
    """What a model heard, as the person wants it written."""
    text = mend(clean(plain_sanskrit(text) if language.code == "sa" else text))
    return in_latin(text, language.code) if language.latin else text
