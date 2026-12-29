"""
Writes Hindi and Marathi in Latin letters, and gives English words their spelling back.

The Hindi and Marathi models write everything in Devanagari, English included, so
"What do you mean" arrives as "व्हेट दो यू मीं". Each word is therefore scored two ways:

- as Hindi or Marathi, by how common the word is in that language;
- as English, by how common the word is after the one before it, less a penalty for
  how far its sound is from what was written.

The best path through the sentence wins. Staying in one language costs nothing and
switching does, which is what settles words that exist in both, such as "तो" and "to".

The data comes from `tools/build_latin_data.py`. Its sources and licences are in
`latin_data/README.md`.
"""

from __future__ import annotations

import gzip
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, Iterable, List, NamedTuple, Optional, Sequence, Tuple

import numpy as np

from src.dictation.catalog import Language
from src.dictation.text import clean

DATA = Path(__file__).with_name("latin_data")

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


def heard(word: str) -> str:
    """The sounds of a word written in Devanagari."""
    out: List[str] = []
    word = _tidy(word)
    for i, c in enumerate(word):
        if c in _CONSONANTS:
            out.append(_CONSONANTS[c])
            following = word[i + 1 : i + 2]
            if following and following not in _SIGNS and following != _HALANT:
                out.append("a")
        elif c in _SIGNS:
            out.append(_SIGNS[c])
        elif c in _FULL_VOWELS:
            out.append(_FULL_VOWELS[c])
        elif c in "ंँ":
            out.append("n")
        elif c == "ः":
            out.append("h")
    return "".join(out)


def _table() -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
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
    extra = np.full(n + 1, 1.8, np.float32)  # written, but not in the English word
    lost = np.full(n + 1, 1.8, np.float32)  # in the English word, but not written
    for c in VOWELS:
        extra[SOUNDS.index(c)], lost[SOUNDS.index(c)] = 0.9, 0.9
    for c, more, less in (("a", 0.15, 0.4), ("h", 1.0, 0.9), ("y", 0.4, 0.7), ("r", 1.5, 0.9)):
        extra[SOUNDS.index(c)], lost[SOUNDS.index(c)] = more, less
    return change, extra, lost


_CHANGE, _EXTRA, _LOST = _table()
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


def distances(word: str, codes: np.ndarray, lengths: np.ndarray) -> np.ndarray:
    """How far each of many English pronunciations is from the sounds that were written."""
    codes = codes[:, : int(lengths.max(initial=0))].astype(np.intp)
    rows = np.arange(len(codes))
    lost = _LOST[codes]
    row = np.concatenate([np.zeros((len(codes), 1), np.float32), np.cumsum(lost, 1)], 1)
    for c in word:
        i = SOUNDS.index(c)
        above = np.minimum(row[:, 1:] + _EXTRA[i], row[:, :-1] + _CHANGE[i][codes])
        new = np.empty_like(row)
        new[:, 0] = row[:, 0] + _EXTRA[i]
        for j in range(codes.shape[1]):
            new[:, j + 1] = np.minimum(above[:, j], new[:, j] + lost[:, j])
        row = new
    return row[rows, lengths]


# -- Hindi and Marathi spelling --------------------------------------------------------

_LATIN_CONSONANTS = {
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


def spell(word: str, language: str) -> str:
    """How people usually type a Hindi or Marathi word, judging by its letters alone."""
    ending = _MARATHI_ENDING.search(word) if language == "mr" else None
    if ending:
        stem = word[: ending.start()]
        nasal = "n" if stem.endswith("ं") else ""  # "पत्रांवरून" is "patranvarun"
        return spell(stem, language) + nasal + spell(ending[0], language)
    word = _tidy(word).replace("ज्ञ", "ग्य" if language == "hi" else "द्न्य")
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
            if follows and follows in "pbm":
                s.ending = "m"
            elif language == "mr" and (after is None or (follows and follows in "yhrl")):
                s.ending = ""  # "काहीं", "सांगायचंय": there the dot only marks a vowel

    # An implied "a" is silent at the end of a word and between two spoken syllables:
    # "करणार" is "karnar".
    for i in range(len(syllables) - 1, 0, -1):
        s = syllables[i]
        if not s.implied or s.ending:
            continue
        if i == len(syllables) - 1:
            silent = len(s.consonants) == 1 or s.consonants[-1] not in ("y", "r", "l", "v")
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
    return "".join("".join(s.consonants) + s.vowel + s.ending for s in syllables)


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
        self._shelves = {name: (starts[i], starts[i + 1]) for i, name in enumerate(names)}
        self._number = {w.lower(): i for i, w in enumerate(self.words)}

    def number(self, word: str) -> Optional[int]:
        return self._number.get(word.lower())

    @lru_cache(maxsize=4096)
    def closest(self, sounds: str) -> Tuple[Tuple[int, float], ...]:
        """English words that could have been written this way, each with its distance."""
        shelves = [s for s in _nearby(skeleton(sounds)) if s in self._shelves]
        if not shelves:
            return ()
        rows = np.concatenate([np.arange(*self._shelves[s]) for s in shelves])
        rows = rows[np.abs(self._lengths[rows] - len(sounds)) <= 5]
        if not len(rows):
            return ()
        far = distances(sounds, self._codes[rows], self._lengths[rows])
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
        key = np.uint32(previous * len(self.words) + word)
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
    """Hindi or Marathi words: how often each is used, and how people type it."""

    def __init__(self, language: str):
        self.language = language
        self._words: Dict[str, Tuple[str, int]] = {}
        with gzip.open(DATA / f"{language}.tsv.gz", "rt", encoding="utf-8") as lines:
            self._total = int(next(lines))
            for line in lines:
                word, latin, seen = line.rstrip("\n").split("\t")
                self._words[word] = (latin, int(seen))
        everyday = (DATA / f"everyday-{language}.txt").read_text(encoding="utf-8")
        for entry in re.sub("#.*", "", everyday).split():
            word, _, latin = entry.partition("=")
            known, seen = self._words.get(word, ("", 0))
            self._words[word] = (latin or known, max(seen, int(self._total * EVERYDAY_SHARE)))

    def spelling(self, word: str) -> str:
        latin = self._words.get(word, ("", 0))[0] or spell(word, self.language)
        if self.language == "hi" and re.search("[क-ह]ह[क-ह]", word):
            # Written "कहना", but said and typed "kehna". "Sahyog" keeps its "a".
            latin = re.sub("(?<!s)ah(?=[bcdfgjklmnpqrstvz])", "eh", latin)
        return latin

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
JOINED = 3.0  # penalty for reading one word as two English ones
ALONE = 0.15  # weight of an English word's own frequency, against what it follows

# Marathi joins these to English words too: "मीटिंगला" is "meetingla".
_SUFFIXES = {
    "mr": "मध्ये मधून मधल्या मधला मधली साठी मुळे पासून पर्यंत वरून वरती वर कडे कडून ला ना ने नी चा ची चे चं "
    "च्या चां त ही शी".split(),
    "hi": [],
}  # fmt: skip
_LETTERS = {
    "A": "ए", "B": "बी", "C": "सी", "D": "डी", "E": "ई", "F": "एफ", "G": "जी", "H": "एच",
    "I": "आई|आय", "J": "जे", "K": "के", "L": "एल", "M": "एम", "N": "एन", "O": "ओ", "P": "पी",
    "Q": "क्यू", "R": "आर", "S": "एस", "T": "टी", "U": "यू|यु", "V": "वी|व्ही",
    "W": "डब्ल्यू|डब्लू", "X": "एक्स", "Y": "वाई|वाय", "Z": "ज़ेड|झेड|जेड",
}  # fmt: skip
_LETTER_OF = {name: letter for letter, names in _LETTERS.items() for name in names.split("|")}
_LETTER = re.compile("|".join(sorted(_LETTER_OF, key=len, reverse=True)))

_WORD = re.compile("[\u0900-\u0963\u0970-\u097f\u200c\u200d]+|[A-Za-z]+(?:'[A-Za-z]+)?")


class _Option(NamedTuple):
    text: str
    score: float
    word: Optional[int]  # its number in the English list
    foreign: bool


def initials(word: str) -> str:
    """ "जीपीएस" is "GPS": three or more letter names in a row."""
    letters = "".join(_LETTER_OF[name] for name in _LETTER.findall(word))
    return letters if len(letters) >= 3 and _LETTER.sub("", word) == "" else ""


def _options(word: str, language: str) -> List[_Option]:
    english_words, native_words = english(), native(language)
    if word.isascii():
        return [_Option(word, 0.0, english_words.number(word), True)]
    if initials(word):
        return [_Option(initials(word), 0.0, None, True)]
    found = [_Option(native_words.spelling(word), native_words.likely(word), None, False)]
    sounds = heard(word)
    matches = english_words.closest(sounds)
    if len(sounds) >= LONG and any(far <= 0.1 * len(sounds) for _, far in matches):
        # Too long to be a coincidence: an English word that Hindi or Marathi has borrowed.
        found[0] = found[0]._replace(score=found[0].score - BORROWED)
    elif found[0].score > math.log(EVERYDAY_SHARE) - 1:
        found[0] = found[0]._replace(score=found[0].score + EVERYDAY)
    for number, far in matches:
        found.append(_Option(english_words.words[number], -CLOSENESS * far, number, True))
    for suffix in _SUFFIXES[language]:
        stem = word[: -len(suffix)]
        if word.endswith(suffix) and len(heard(stem)) >= 3:
            for number, far in english_words.closest(heard(stem))[:2]:
                text = english_words.words[number] + native_words.spelling(suffix)
                score = english_words.likely(number, None) - CLOSENESS * far - SUFFIX
                found.append(_Option(text, score, None, True))
            break
    joined = None if native_words.seen(word) or len(sounds) < 8 else _two_words(word)
    if joined:
        found.append(joined)
    return found


def _two_words(word: str) -> Optional[_Option]:
    """The speech models sometimes join English words: "बिंजवॉचिंग" is "binge watching"."""
    words = english()
    best = None
    for i in range(2, len(word) - 1):
        if word[i] not in _CONSONANTS and word[i] not in _FULL_VOWELS or word[i - 1] == _HALANT:
            continue
        halves = heard(word[:i]), heard(word[i:])
        if min(map(len, halves)) < 4:
            continue
        # Short words match almost anything, so both halves have to sound right.
        first, second = (
            [(n, far) for n, far in words.closest(half) if far <= 0.1 * len(half)]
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


def in_latin(text: str, language: str) -> str:
    """`text` with every Hindi, Marathi and English word in Latin letters."""
    if not re.search("[\u0900-\u097f]", text):
        return text
    chosen = iter(choose(_WORD.findall(text), language))
    text = _WORD.sub(lambda _: next(chosen).text, text)
    return re.sub("[०-९]", lambda digit: str(int(digit[0])), text).replace("।", ".")


def mostly_english(text: str, language: str) -> bool:
    """
    Whether an English model would do better. It ruins any Hindi or Marathi in the speech,
    so a few English words, or a very short reply, are not enough.
    """
    words = _WORD.findall(clean(text))
    if len(words) < 4:
        return False
    return sum(option.foreign for option in choose(words, language)) >= 0.7 * len(words)


def tidy(text: str, language: Language) -> str:
    """What a model heard, as the person wants it written."""
    text = clean(text)
    return in_latin(text, language.code) if language.latin else text
