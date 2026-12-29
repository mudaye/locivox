"""
Tidying dictated text: filler words, spacing, and the person's own vocabulary.

Every rule here is one that cannot change the meaning. In particular, words
repeated in Hindi and Marathi are left alone, because "जल्दी जल्दी" is not a stutter.
"""

from __future__ import annotations

import difflib
import re
import unicodedata
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from src.vocabulary import VocabularyManager

FILLERS = frozenset(
    "um umm ummm uh uhh uhhh uhm erm hmm hmmm mhm उम्म उम्मम अम्म हम्म हम्मम "
    "અમ અમ્મ અહ ઉમ્મ હમ્મ ಅಹ್ ಉಮ್ಮ್ ಹಮ್ಮ್ ಹ್ಮ್ అహ్ ఉమ్మ్ హమ్మ్ హ్మ్ അഹ് ഹ്മ് ഹും മ്മ് ਹਮਮ ਉਮਮ ହ୍ମ୍ அஹ் அஹ ஆஹ் ம்ம் ஹ்ம்".split()
)
# Doubling these in English is always a stumble. "That that" and "had had" can be right.
STUTTERS = frozenset("the a an i to and of my we you it's i'm".split())

EDGE = ".,!?;:\"'()[]{}…।“”‘’"


def _bare(word: str) -> str:
    return word.strip(EDGE).lower()


# Devanagari, Gurmukhi, Gujarati, Odia, Tamil, Telugu, Kannada and Malayalam, whose letters
# Unicode lays out in the same order.
_SCRIPTS = (0x0900, 0x0A00, 0x0A80, 0x0B00, 0x0B80, 0x0C00, 0x0C80, 0x0D00)


def _repair_vowels(text: str) -> str:
    """Two vowels on one letter, as in "आाना", are never valid. Keep the first."""
    # From Odia on, some vowels can be stored in two parts. Those are valid.
    if re.search("[\u0b00-\u0d7f]", text):
        text = unicodedata.normalize("NFC", text)
    for start in _SCRIPTS:
        if not any(start <= ord(c) < start + 0x80 for c in text):
            continue
        a, long_a, au = (chr(start + i) for i in (0x05, 0x06, 0x14))
        # All but the two used for English vowels: Marathi writes them after a full vowel,
        # as in "अॅप".
        ranges = ((0x3E, 0x44), (0x46, 0x48), (0x4A, 0x4C))
        signs = "[" + "".join(f"{chr(start + i)}-{chr(start + j)}" for i, j in ranges) + "]"
        text = text.replace(a + chr(start + 0x3E), long_a)
        text = re.sub(f"([{a}-{au}]){signs}+", r"\1", text)
        if start == 0x0900:
            text = re.sub(f"({signs}){signs}+", r"\1", text)
        else:  # these models also double other marks
            late = signs[:-1] + chr(start + 0x45) + chr(start + 0x49) + "]"
            text = re.sub(f"({signs}){late}+", r"\1", text)
            dot, halant = chr(start + 0x02), chr(start + 0x4D)
            text = re.sub(f"{dot}[{dot}{late[1:]}+", dot, text)
            text = re.sub(f"{halant}+(?={late}|{halant})", "", text)
            text = re.sub(f"(.{halant})\\1+(?=(.))", lambda m: m[1] * (1 + (m[1][0] != m[2])), text)
        if start in (0x0B80, 0x0C80):  # full vowels never meet in these: "ஆஓட்டோ" is "ஆட்டோ"
            text = re.sub(f"([{a}-{au}])[{a}-{au}]+", r"\1", text)
    return text


def clean(text: str) -> str:
    text = _repair_vowels(text)
    # An ending that was split off: "ஸ்டேஷன் க்கு" is one word, and so is "ಆಫೀಸ್ ಗೆ".
    text = re.sub("(?<=[\u0bcd\u0ccd]) (?=(?:க்கு|ல|ಗೆ)(?:\\s|$))", "", text)
    words: List[str] = []
    capitalise = False
    for word in text.split():
        bare = _bare(word)
        if bare in FILLERS:
            # "Um, we should go" becomes "We should go". A full stop is kept.
            capitalise = capitalise or word[:1].isupper()
            ending = word[len(word.rstrip(".!?।")) :]
            if ending and words and words[-1][-1] not in ".!?।":
                words[-1] = words[-1].rstrip(",;:") + ending
            continue
        if words and bare in STUTTERS and word.lower() == words[-1].lower():
            continue
        if capitalise:
            word = word[:1].upper() + word[1:]
            capitalise = False
        words.append(word)
    return re.sub(r"\s+([,.!?;:।])(?=\s|$)", r"\1", " ".join(words))


_LETTERS = {letter: letter + "i" for letter in "bcdgptvz"}  # as spoken: "see", "vee"


def sound(text: str) -> str:
    """
    Roughly how something sounds, so that "Losi Box" and "low C-box" both match
    "Locivox". Sounds that Indian English often merges, such as v and w, are one.
    """
    words = [_word_sound(_LETTERS.get(w, w)) for w in re.findall(r"[a-z]+", text.lower())]
    return re.sub(r"(.)\1+", r"\1", "".join(words))


def _word_sound(word: str) -> str:
    for pattern, heard_as in (
        (r"ph", "f"),
        (r"([sckgtdbpj])h", r"\1"),
        (r"c(?=[eiy])", "s"),
        (r"ck|[cq]", "k"),
        (r"x", "ks"),
        (r"z", "s"),
        (r"(?<=[^aeiou])e$", ""),  # silent, as in "Bangalore"
        (r"ee|ea|ie|[ey]", "i"),
        (r"ow|ou|oo|u", "o"),
        (r"[vw]", "b"),
    ):
        word = re.sub(pattern, heard_as, word)
    return word


def is_name(text: str) -> bool:
    """
    Whether a correction is a name, to match by sound. Only one capitalised,
    distinctive word qualifies: teaching "ride" or "Right" must never touch the other.
    """
    return text.isascii() and text.isalpha() and text[0].isupper() and len(sound(text)) >= 6


def _consonants(text: str) -> str:
    return re.sub(r"[aeiou]", "", sound(text))


class Vocabulary:
    """
    Replacements the person has asked for, stored in Locivox's usual vocabulary
    format. Words are matched exactly, because a wrong guess in a dictated message
    is worse than a missed correction. Names, which are misheard differently each
    time, are also matched by sound. Those come from corrections and from the
    person's own list, which has one name on each line.
    """

    BUILT_IN = ("Locivox",)

    def __init__(self, file: Path, names_file: Optional[Path] = None):
        self.file = Path(file)
        self.names_file = names_file
        self.reload()

    def my_names(self) -> List[str]:
        if self.names_file is None or not self.names_file.exists():
            return []
        lines = self.names_file.read_text(encoding="utf-8").splitlines()
        return [" ".join(line.split()) for line in lines if line.strip()]

    def set_my_names(self, names: List[str]) -> None:
        self.names_file.parent.mkdir(parents=True, exist_ok=True)
        self.names_file.write_text("\n".join(names) + "\n", encoding="utf-8")
        self.reload()

    def reload(self) -> None:
        manager = VocabularyManager({"vocabulary": {"enabled": True}})
        if self.file.exists():
            manager.load_from_file(str(self.file))
        self._replacements: Dict[Tuple[str, ...], str] = {
            tuple(wrong.lower().split()): right for wrong, right in manager.replacements.items()
        }
        self._longest = max((len(k) for k in self._replacements), default=0)
        taught = [name for name in manager.replacements.values() if is_name(name)]
        self.names = [*self.BUILT_IN, *taught, *self.my_names()]
        # A full name has enough sound to be matched safely. "Meera" alone does not:
        # it is only a hint to the speech model.
        self._names = {sound(name): name for name in self.names if len(sound(name)) >= 6}
        # Vowels are what gets misheard most, so a long full name is also matched on its
        # consonants. Six of them never matched by chance in a million words of text.
        # Anything looser would turn one member of a family into another.
        self._full_names: Dict[str, str] = {}
        for name in self.names:
            key = _consonants(name)
            if " " in name and len(key) >= 6:
                # Two listed names that share their consonants need their vowels.
                self._full_names[key] = "" if key in self._full_names else name

    def _name(self, heard: str) -> Optional[str]:
        return self._names.get(sound(heard)) or self._full_names.get(_consonants(heard))

    def apply(self, text: str) -> str:
        # Compared word by word rather than with regex \b, which treats Devanagari
        # vowel signs as word breaks.
        words = text.split()
        out: List[str] = []
        i = 0
        while i < len(words):
            for size in range(min(max(self._longest, 4), len(words) - i), 0, -1):
                span = words[i : i + size]
                right = self._replacements.get(tuple(_bare(w) for w in span))
                if right is None and size <= 4:
                    right = self._name(" ".join(span))
                # Do not match across a sentence break.
                if right and all(w[-1] not in EDGE for w in span[:-1]):
                    before = span[0][: len(span[0]) - len(span[0].lstrip(EDGE))]
                    after = span[-1][len(span[-1].rstrip(EDGE)) :]
                    out.append(before + right + after)
                    i += size
                    break
            else:
                out.append(words[i])
                i += 1
        return " ".join(out)

    def add(self, wrong: str, right: str) -> None:
        wrong, right = " ".join(wrong.split()), " ".join(right.split())
        if not wrong or not right:
            raise ValueError("Both the wrong and the right words are needed")
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file, "a", encoding="utf-8") as f:
            f.write(f"\ncorrect: {right}\n- {wrong}\n")
        self.reload()


def corrections(before: str, after: str) -> List[Tuple[str, str]]:
    """The short word swaps between a dictation and its corrected version."""
    a, b = before.split(), after.split()
    matcher = difflib.SequenceMatcher(None, [_bare(w) for w in a], [_bare(w) for w in b], False)
    found = []
    for kind, a0, a1, b0, b1 in matcher.get_opcodes():
        if kind == "replace" and a1 - a0 <= 3 and b1 - b0 <= 3:
            wrong = " ".join(w.strip(EDGE) for w in a[a0:a1]).strip()
            right = " ".join(w.strip(EDGE) for w in b[b0:b1]).strip()
            if wrong and right:
                found.append((wrong, right))
    return found


def _plain_words(text: str) -> List[str]:
    text = unicodedata.normalize("NFC", text).lower()
    return "".join(" " if unicodedata.category(c)[0] in "PS" else c for c in text).split()


def word_errors(expected: str, heard: str) -> Tuple[int, int]:
    """(words wrong, words expected), ignoring case and punctuation."""
    want, got = _plain_words(expected), _plain_words(heard)
    row = list(range(len(got) + 1))
    for i, w in enumerate(want, 1):
        previous, row[0] = row[0], i
        for j, g in enumerate(got, 1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (w != g))
    return row[-1], len(want)
